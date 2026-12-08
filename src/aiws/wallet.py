"""KDE Wallet without a password, for passwordless mode (never a wallet popup).

KDE stores app secrets (Wi-Fi keys, browser and VS Code logins, ...) in a wallet.
Normally the wallet is unlocked with the login password; a passwordless account
has none, so KDE pops up "create a new wallet" the first time an app asks.

`aiws wallet ensure` (aiws-wallet.service, every login, before Plasma starts)
creates the wallet once through the wallet daemon's own login path (ksecretd
--pam-login, the same path pam_kwallet uses): Blowfish, with an EMPTY password.
The daemon then always opens it silently (it tries the empty password first).

A wallet that already exists is never touched: if you gave yours a password, it
keeps it. Only in passwordless mode (settings security.wallet_no_password).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

from . import paths, settings, util

SALT_SIZE = KEY_SIZE = 56          # kwalletbackend.h: PBKDF2_SHA512_SALTSIZE / _KEYSIZE
ITERATIONS = 50000                 # PBKDF2_SHA512_ITERATIONS


def _kread(group: str, key: str, default: str) -> str:
    q = shutil.which("kreadconfig6")
    if not q:
        return default
    return subprocess.run([q, "--file", "kwalletrc", "--group", group, "--key", key, "--default", default],
                          capture_output=True, text=True).stdout.strip() or default


def _kwrite(group: str, key: str, value: str) -> None:
    w = shutil.which("kwriteconfig6")
    if w:
        subprocess.call([w, "--file", "kwalletrc", "--group", group, "--key", key, value])


def wallet_name() -> str:
    return _kread("Wallet", "Default Wallet", "kdewallet")


def wallet_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or paths.USER_HOME / ".local" / "share") / "kwalletd"


def _encoded(name: str) -> str:
    # kwalletbackend encodeWalletName: percent-encoding with ';' as the escape char
    from urllib.parse import quote
    return quote(name, safe="").replace("%", ";")


def wallet_file(name: str | None = None) -> Path:
    return wallet_dir() / f"{_encoded(name or wallet_name())}.kwl"


def empty_password_key(salt: bytes) -> bytes:
    """What kwallet derives from an empty password (pure; unit-tested)."""
    return hashlib.pbkdf2_hmac("sha512", b"", salt, ITERATIONS, KEY_SIZE)


def _daemon() -> str | None:
    return shutil.which("ksecretd") or shutil.which("kwalletd6")


def _stop_running() -> None:
    for name in ("ksecretd", "kwalletd6"):
        subprocess.call(["pkill", "-u", str(os.getuid()), "-x", name],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)


def create(name: str) -> bool:
    """Create `name` with an empty password through ksecretd --pam-login."""
    daemon = _daemon()
    if not daemon:
        return False
    d = wallet_dir()
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    salt = os.urandom(SALT_SIZE)
    saltf = d / f"{_encoded(name)}.salt"
    fd = os.open(saltf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(salt)
    key = empty_password_key(salt)

    _stop_running()                          # the login path only runs at daemon start
    rd = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    sock_path = rd / f"aiws-wallet-{os.getpid()}.sock"
    sock_path.unlink(missing_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    srv.listen(1)
    r, w = os.pipe()
    # PAM_KWALLET5_LOGIN: the daemon only reads the login hand-off when this is set
    # (pam_kwallet sets it); offscreen: no window is needed to create the wallet
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PAM_KWALLET5_LOGIN": str(sock_path)}
    proc = subprocess.Popen([daemon, "--pam-login", str(r), str(srv.fileno())], pass_fds=(r, srv.fileno()),
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(r)
    try:
        os.write(w, key)
    finally:
        os.close(w)
    try:
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.connect(str(sock_path))
        envlines = "".join(f"{k}={v}\n" for k, v in os.environ.items()
                           if k in ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "XDG_SESSION_ID", "HOME", "USER"))
        c.sendall(envlines.encode())
        c.close()
    finally:
        srv.close()
        sock_path.unlink(missing_ok=True)
    f = wallet_file(name)
    ok = False
    for _ in range(100):                     # the daemon writes the new wallet right away
        if f.exists() and f.stat().st_size >= 60:
            ok = True
            break
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if ok and q:                             # flush to disk, then let D-Bus start it normally later
        subprocess.call([q, "org.kde.kwalletd6", "/modules/kwalletd6", "org.kde.KWallet.closeAllWallets"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return ok and f.exists() and f.stat().st_size >= 60


def wanted() -> bool:
    from . import security
    return bool(settings.get("security.wallet_no_password", True)) and security.is_passwordless()


def ensure(quiet: bool = True) -> str:
    if not _daemon():
        return "no KDE wallet on this system"
    if not wanted():
        return "passwords are on: the wallet asks for its password as usual"
    name = wallet_name()
    if wallet_file(name).exists():
        return f"wallet '{name}' exists (left as it is)"
    for group, key, value in (("Wallet", "Enabled", "true"), ("Wallet", "First Use", "false"),
                              ("Wallet", "Use One Wallet", "true"), ("Wallet", "Close When Idle", "false"),
                              ("Wallet", "Close on Screensaver", "false"), ("Wallet", "Launch Manager", "false"),
                              ("org.freedesktop.secrets", "apiEnabled", "true")):
        _kwrite(group, key, value)
    if create(name):
        return f"wallet '{name}' created (Blowfish, no password): apps store secrets without asking"
    if not quiet:
        util.warn("could not create the wallet")
    return "could not create the wallet"


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else "status"
    if sub == "ensure":
        util.say(ensure(quiet=False))
        return 0
    name = wallet_name()
    f = wallet_file(name)
    print(f"wallet: {name} ({'exists' if f.exists() else 'not created yet'}), "
          f"passwordless wallet: {'on' if wanted() else 'off'}")
    return 0
