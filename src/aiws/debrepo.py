"""Claude Desktop from Anthropic's apt repository, read the way apt reads it.

Anthropic ships the Linux desktop app (beta) only as a .deb in an APT
repository. openSUSE has no apt, so this module does apt's verification by
hand, strictly:

  1. Release is signed: InRelease (clearsigned) or Release + Release.gpg.
     gpg checks the signature in a throw-away GNUPGHOME and the signing key
     must be the pinned fingerprint below. Valid-Until is enforced.
  2. Packages must match the SHA256 + size that the signed Release lists.
  3. The newest claude-desktop entry (Debian version order) is picked; the
     .deb must match the SHA256 + size from Packages.
  4. data.tar.* is unpacked unmodified (tarfile filter="data": no device
     files, no setuid bits, nothing outside the target) into
     /opt/claude-desktop, then exposed through /usr/local (bin link,
     .desktop with fixed paths, icons, MIME types). A manifest lists every
     file created outside /opt so removal is exact.
  5. The deb's Depends/Recommends are mapped to openSUSE package names.

Standard library only and no aiws imports on purpose: aiws-privileged runs
this file as root (`python3 -I debrepo.py install <staging dir>`) and
re-verifies the whole chain itself, so root never trusts what the user
side staged.
"""
from __future__ import annotations

import calendar
import email.utils
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Callable, Iterable

REPO = "https://downloads.claude.ai/claude-desktop/apt/stable"
SUITE = "stable"
COMPONENT = "main"
ARCH = "amd64"
KEY_URL = "https://downloads.claude.ai/claude-desktop/key.asc"
# "Anthropic Claude Code Release Signing <security@anthropic.com>", as published in
# https://docs.anthropic.com/en/docs/claude-code/desktop-linux
FINGERPRINT = "31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE"
PACKAGE = "claude-desktop"
PACKAGES_PATH = f"{COMPONENT}/binary-{ARCH}/Packages"

PREFIX = Path("/opt/claude-desktop")
LOCAL = Path("/usr/local")
MANIFEST = Path("/var/lib/aiws/apps/claude-desktop.json")
CACHE = Path("/var/cache/aiws/apps")
MODULES_LOAD = Path("/etc/modules-load.d/aiws-claude-cowork.conf")

MAX_INDEX = 20 * 1024 * 1024        # Release / Packages are tens of KB
MAX_DEB = 2 * 1024 * 1024 * 1024    # sanity cap for the .deb

# Debian package -> openSUSE Tumbleweed package. Checked with
# `zypper info` against Tumbleweed OSS. Unknown names are reported, never guessed.
DEB_TO_SUSE = {
    "libgtk-3-0": "libgtk-3-0",
    "libnotify4": "libnotify4",
    "libnss3": "mozilla-nss",
    "xdg-utils": "xdg-utils",
    "libatspi2.0-0": "libatspi0",
    "libdrm2": "libdrm2",
    "libgbm1": "libgbm1",
    "libxcb-dri3-0": "libxcb-dri3-0",
    "libsecret-1-0": "libsecret-1-0",
    "kde-cli-tools": "kde-cli-tools6",
    "trash-cli": "trash-cli",
    "libglib2.0-bin": "glib2-tools",
    "gvfs": "gvfs",
    "libc6": "glibc",
    "libxtst6": "libXtst6",
    "libuuid1": "libuuid1",
    "libpipewire-0.3-0": "libpipewire-0_3-0",
    "xdg-desktop-portal": "xdg-desktop-portal",
    "xdg-desktop-portal-gtk": "xdg-desktop-portal-gtk",
    "xdg-desktop-portal-gnome": "xdg-desktop-portal-gnome",
    "xdg-desktop-portal-kde": "xdg-desktop-portal-kde6",
    "libasound2t64": "libasound2",
    "libasound2": "libasound2",
    "pulseaudio": "pulseaudio",
    "libayatana-appindicator3-1": "libayatana-appindicator3-1",
    "libappindicator3-1": "libappindicator3-1",
    "ca-certificates": "ca-certificates",
    "gnome-keyring": "gnome-keyring",
    "plasma-workspace": "plasma6-workspace",
    "bubblewrap": "bubblewrap",
    "socat": "socat",
    "openssh-client": "openssh-clients",
    # Cowork runs its tasks in a QEMU/KVM virtual machine
    "qemu-system-x86": "qemu-x86",
    "ovmf": "qemu-ovmf-x86_64",
    "virtiofsd": "virtiofsd",
    "lsb-release": "lsb-release",
}
# Never pulled in by mapping, even if a future deb names them.
NEVER_INSTALL = {"kde-runtime"}


class VerifyError(Exception):
    """Anything that makes the download untrustworthy. Never caught to continue."""


# ---- Debian control format -----------------------------------------------------

def parse_deb822(text: str) -> list[dict[str, str]]:
    """Paragraphs of `Key: value` fields; continuation lines start with space/tab."""
    paras: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    key = None
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not line.strip():
            if cur:
                paras.append(cur)
            cur, key = {}, None
            continue
        if line[0] in " \t":
            if key is None:
                raise VerifyError("continuation line without a field")
            cur[key] += "\n" + line[1:]
            continue
        if line.startswith("#"):
            continue
        k, sep, v = line.partition(":")
        if not sep or not k or " " in k:
            raise VerifyError(f"malformed field line: {line[:60]!r}")
        key = k
        cur[key] = v.strip()
    if cur:
        paras.append(cur)
    return paras


def parse_release(text: str) -> dict:
    paras = parse_deb822(text)
    if not paras:
        raise VerifyError("empty Release file")
    rel = dict(paras[0])
    sums: dict[str, tuple[str, int]] = {}
    for line in rel.get("SHA256", "").splitlines():
        parts = line.split()
        if len(parts) != 3:
            continue
        digest, size, path = parts
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise VerifyError(f"bad SHA256 in Release for {path}")
        sums[path] = (digest, int(size))
    rel["_sha256"] = sums
    return rel


def check_release(rel: dict, *, now: float | None = None, suite: str = SUITE) -> None:
    """apt's checks on the signed Release: right suite, not expired, has SHA256."""
    now = time.time() if now is None else now
    if suite not in (rel.get("Suite"), rel.get("Codename")):
        raise VerifyError(f"Release is for suite {rel.get('Suite')!r}, expected {suite!r}")
    vu = rel.get("Valid-Until")
    if vu:
        t = email.utils.parsedate_tz(vu)
        if not t:
            raise VerifyError(f"unreadable Valid-Until: {vu}")
        if calendar.timegm(t[:9]) - (t[9] or 0) < now:
            raise VerifyError(f"Release expired (Valid-Until {vu}): possible replay of old metadata")
    if not rel.get("_sha256"):
        raise VerifyError("Release lists no SHA256 sums")


def check_index(rel: dict, path: str, data: bytes) -> None:
    want = rel["_sha256"].get(path)
    if not want:
        raise VerifyError(f"{path} is not listed in the signed Release")
    digest, size = want
    if len(data) != size:
        raise VerifyError(f"{path}: size {len(data)} != {size} from Release")
    if hashlib.sha256(data).hexdigest() != digest:
        raise VerifyError(f"{path}: SHA256 does not match the signed Release")


# ---- Debian version order (deb-version(7)) -------------------------------------

def _order(c: str) -> int:
    if c == "~":
        return -1
    if c.isdigit():
        return 0
    if c.isalpha():
        return ord(c)
    return ord(c) + 256


def _verrevcmp(a: str, b: str) -> int:
    i = j = 0
    while i < len(a) or j < len(b):
        first_diff = 0
        while (i < len(a) and not a[i].isdigit()) or (j < len(b) and not b[j].isdigit()):
            ac = _order(a[i]) if i < len(a) and not a[i].isdigit() else 0
            bc = _order(b[j]) if j < len(b) and not b[j].isdigit() else 0
            if ac != bc:
                return ac - bc
            i += 1
            j += 1
        while i < len(a) and a[i] == "0":
            i += 1
        while j < len(b) and b[j] == "0":
            j += 1
        while i < len(a) and a[i].isdigit() and j < len(b) and b[j].isdigit():
            if not first_diff:
                first_diff = ord(a[i]) - ord(b[j])
            i += 1
            j += 1
        if i < len(a) and a[i].isdigit():
            return 1
        if j < len(b) and b[j].isdigit():
            return -1
        if first_diff:
            return first_diff
    return 0


def _split_version(v: str) -> tuple[int, str, str]:
    v = v.strip()
    epoch = 0
    if ":" in v:
        e, v = v.split(":", 1)
        epoch = int(e) if e.isdigit() else 0
    up, _, rev = v.rpartition("-") if "-" in v else (v, "", "")
    return epoch, up, rev


def deb_version_cmp(a: str, b: str) -> int:
    """<0, 0, >0 like dpkg --compare-versions."""
    ea, ua, ra = _split_version(a)
    eb, ub, rb = _split_version(b)
    if ea != eb:
        return ea - eb
    c = _verrevcmp(ua, ub)
    if c:
        return c
    return _verrevcmp(ra, rb)


def newest(entries: Iterable[dict], package: str = PACKAGE, arch: str = ARCH) -> dict:
    best = None
    for e in entries:
        if e.get("Package") != package or e.get("Architecture") not in (arch, "all"):
            continue
        if best is None or deb_version_cmp(e.get("Version", ""), best.get("Version", "")) > 0:
            best = e
    if best is None:
        raise VerifyError(f"no {package} for {arch} in Packages")
    for f in ("Filename", "SHA256", "Size", "Version"):
        if not best.get(f):
            raise VerifyError(f"Packages entry for {package} lacks {f}")
    if not re.fullmatch(r"[0-9a-f]{64}", best["SHA256"]):
        raise VerifyError("malformed SHA256 in Packages")
    fn = best["Filename"]
    if fn.startswith("/") or ".." in fn.split("/") or not re.fullmatch(r"[A-Za-z0-9._+~/-]+\.deb", fn):
        raise VerifyError(f"suspicious Filename in Packages: {fn}")
    return best


# ---- gpg ------------------------------------------------------------------------

def check_gpg_status(status: str, fingerprint: str = FINGERPRINT) -> None:
    """Accept only a VALIDSIG made by (a subkey of) the pinned primary key."""
    fp = fingerprint.upper()
    bad = [ln for ln in status.splitlines()
           if ln.split()[1:2] and ln.split()[1] in ("BADSIG", "ERRSIG", "EXPKEYSIG", "REVKEYSIG", "EXPSIG", "NO_PUBKEY")]
    if bad:
        raise VerifyError("signature check failed: " + bad[0])
    for ln in status.splitlines():
        p = ln.split()
        if len(p) >= 3 and p[0] == "[GNUPG:]" and p[1] == "VALIDSIG":
            primary = p[11].upper() if len(p) >= 12 else p[2].upper()
            if primary == fp or p[2].upper() == fp:
                return
            raise VerifyError(f"signed by {primary}, not the pinned key {fp}")
    raise VerifyError("no valid signature found")


def gpg_verify(data: bytes | Path, key: bytes, *, signature: bytes | None = None,
               fingerprint: str = FINGERPRINT) -> bytes:
    """Verify detached (signature=...) or clearsigned data with only `key`.

    Returns exactly the bytes that were signed (for InRelease: gpg's own
    output, so we never parse text gpg did not verify). `data` may be a
    file path for big detached-signed files (then b"" is returned).
    """
    gpg = shutil.which("gpg") or shutil.which("gpg2")
    if not gpg:
        raise VerifyError("gpg is not installed (zypper in gpg2)")
    with tempfile.TemporaryDirectory(prefix="aiws-gpg.") as home:
        os.chmod(home, 0o700)
        base = [gpg, "--homedir", home, "--batch", "--no-tty", "--no-auto-key-retrieve",
                "--no-default-keyring", "--keyring", os.path.join(home, "pin.kbx"), "--trust-model", "always"]
        kf = os.path.join(home, "key.asc")
        Path(kf).write_bytes(key)
        r = subprocess.run(base + ["--import", kf], capture_output=True)
        if r.returncode != 0:
            raise VerifyError("the signing key could not be read")
        r = subprocess.run(base + ["--with-colons", "--list-keys", fingerprint], capture_output=True, text=True)
        if f"fpr:::::::::{fingerprint.upper()}:" not in r.stdout:
            raise VerifyError(f"the downloaded key is not {fingerprint}")
        if isinstance(data, Path):
            if signature is None:
                raise VerifyError("a file path needs a detached signature")
            df = str(data)
        else:
            df = os.path.join(home, "data")
            Path(df).write_bytes(data)
        if signature is not None:
            sf = os.path.join(home, "data.sig")
            Path(sf).write_bytes(signature)
            r = subprocess.run(base + ["--status-fd", "1", "--verify", sf, df], capture_output=True, text=True)
            check_gpg_status(r.stdout, fingerprint)
            if r.returncode != 0:
                raise VerifyError("gpg --verify failed")
            return b"" if isinstance(data, Path) else data
        out = os.path.join(home, "plain")
        r = subprocess.run(base + ["--status-fd", "1", "--output", out, "--decrypt", df],
                           capture_output=True, text=True)
        check_gpg_status(r.stdout, fingerprint)
        if r.returncode != 0:
            raise VerifyError("gpg could not verify InRelease")
        return Path(out).read_bytes()


# ---- .deb (ar archive) ----------------------------------------------------------

def ar_members(f) -> dict[str, tuple[int, int]]:
    """name -> (offset, size) for a Unix ar archive (the .deb container)."""
    f.seek(0)
    if f.read(8) != b"!<arch>\n":
        raise VerifyError("not a .deb (ar) archive")
    out: dict[str, tuple[int, int]] = {}
    pos = 8
    while True:
        f.seek(pos)
        hdr = f.read(60)
        if not hdr:
            break
        if len(hdr) != 60 or hdr[58:60] != b"`\n":
            raise VerifyError("corrupt ar member header")
        name = hdr[:16].decode("ascii", "replace").strip().rstrip("/")
        try:
            size = int(hdr[48:58].decode("ascii").strip())
        except ValueError as e:
            raise VerifyError("corrupt ar member size") from e
        out[name] = (pos + 60, size)
        pos += 60 + size + (size & 1)
    return out


class _Slice(io.RawIOBase):
    """A read-only window on one ar member."""

    def __init__(self, f, offset: int, size: int):
        self.f, self.start, self.size, self.pos = f, offset, size, 0

    def readable(self) -> bool:
        return True

    def readinto(self, b) -> int:
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        self.f.seek(self.start + self.pos)
        data = self.f.read(n)
        b[:len(data)] = data
        self.pos += len(data)
        return len(data)


class _Tar:
    """Open a control.tar.* / data.tar.* member as a streaming tarfile."""

    def __init__(self, deb: Path, prefix: str):
        self.deb, self.prefix = deb, prefix
        self.fh = self.proc = self.tar = None

    def __enter__(self) -> tarfile.TarFile:
        try:
            return self._open()
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def _open(self) -> tarfile.TarFile:
        self.fh = open(self.deb, "rb")
        members = ar_members(self.fh)
        name = next((n for n in members if n == self.prefix or n.startswith(self.prefix + ".")), None)
        if not name:
            raise VerifyError(f"{self.prefix}.* missing in {self.deb.name}")
        off, size = members[name]
        raw = io.BufferedReader(_Slice(self.fh, off, size), 1 << 20)
        if name.endswith(".zst"):
            try:
                self.tar = tarfile.open(fileobj=raw, mode="r|zst")  # Python 3.14+
                return self.tar
            except (tarfile.CompressionError, ValueError):
                pass
            if not shutil.which("zstd"):
                raise VerifyError("this .deb uses zstd; install zstd")
            self.proc = subprocess.Popen(["zstd", "-dc"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            import threading

            def pump():
                try:
                    while chunk := raw.read(1 << 20):
                        self.proc.stdin.write(chunk)
                finally:
                    self.proc.stdin.close()
            threading.Thread(target=pump, daemon=True).start()
            self.tar = tarfile.open(fileobj=self.proc.stdout, mode="r|")
            return self.tar
        if not re.fullmatch(r"(control|data)\.tar(\.(gz|xz|bz2))?", name):
            raise VerifyError(f"unsupported member {name}")
        self.tar = tarfile.open(fileobj=raw, mode="r|*")
        return self.tar

    def __exit__(self, *exc):
        if self.tar:
            self.tar.close()
        if self.proc:
            self.proc.wait()
        if self.fh:
            self.fh.close()


def deb_control(deb: Path) -> dict[str, str]:
    with _Tar(deb, "control.tar") as t:
        for m in t:
            if m.isfile() and m.name.lstrip("./") == "control":
                f = t.extractfile(m)
                paras = parse_deb822(f.read(1 << 20).decode("utf-8", "replace"))
                if paras:
                    return paras[0]
    raise VerifyError("no control file in the .deb")


def _link_filter(dest: Path, prefix_root: str = "/usr/"):
    """tarfile's "data" filter, plus: absolute symlinks into /usr (Debian
    policy allows them) are made relative so they keep pointing inside the
    unpacked tree. Other unsafe links are skipped, anything else aborts."""
    dest = Path(dest).resolve()

    def flt(member: tarfile.TarInfo, path: str):
        if member.issym() and member.linkname.startswith(prefix_root):
            here = (dest / member.name).parent
            member = member.replace(linkname=os.path.relpath(dest / member.linkname.lstrip("/"), here), deep=False)
        try:
            return tarfile.data_filter(member, path)
        except tarfile.FilterError as e:
            if member.issym() or member.islnk():
                print(f"skipped unsafe link {member.name} -> {member.linkname} ({e})", file=sys.stderr)
                return None
            raise VerifyError(f"unsafe entry in data.tar: {member.name} ({e})") from e
    return flt


def extract_data(deb: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with _Tar(deb, "data.tar") as t:
        t.extractall(dest, filter=_link_filter(dest))


# ---- dependencies -----------------------------------------------------------------

def parse_relations(field: str) -> list[list[str]]:
    """'a (>= 1) | b, c [amd64]' -> [['a', 'b'], ['c']] (names only)."""
    groups = []
    for grp in field.replace("\n", " ").split(","):
        alts = []
        for alt in grp.split("|"):
            name = re.sub(r"\(.*?\)|\[.*?\]|<.*?>", "", alt).strip().split(":")[0]
            if name:
                alts.append(name)
        if alts:
            groups.append(alts)
    return groups


def map_relations(field: str, installed: Callable[[str], bool] = lambda n: False) -> tuple[list[str], list[str]]:
    """Map a Depends/Recommends field to openSUSE names.

    Per alternative group: an openSUSE package that is already installed wins
    (so Plasma keeps KWallet instead of gaining gnome-keyring), otherwise the
    first mappable alternative. Returns (packages, unmapped groups)."""
    pkgs: list[str] = []
    unknown: list[str] = []
    for alts in parse_relations(field):
        mapped = [DEB_TO_SUSE[a] for a in alts if a in DEB_TO_SUSE and a not in NEVER_INSTALL]
        if not mapped:
            unknown.append(" | ".join(alts))
            continue
        pick = next((m for m in mapped if installed(m)), mapped[0])
        if pick not in pkgs:
            pkgs.append(pick)
    return pkgs, unknown


# ---- desktop integration ------------------------------------------------------------

def rewrite_desktop(text: str, prefix: Path = PREFIX, bins: Iterable[str] = ("claude-desktop",)) -> str:
    """Point Exec/TryExec/Icon at the unpacked tree and the /usr/local/bin links."""
    bins = set(bins)

    def fix_path(m: re.Match) -> str:
        p = m.group(0)
        if p.startswith("/usr/bin/") and p[len("/usr/bin/"):] in bins:
            return str(LOCAL / "bin" / p[len("/usr/bin/"):])
        return str(prefix) + p

    out = []
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep and k.split("[")[0] in ("Exec", "TryExec", "Icon"):
            v = re.sub(r"(?<![\w/])/usr/[^\s\"';]+", fix_path, v)
            line = f"{k}={v}"
        out.append(line)
    return "\n".join(out) + "\n"


# ---- staging (user side or root) ---------------------------------------------------

def _urlopen_bytes(url: str, limit: int) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "aiws-apps/1"})
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - fixed https URLs
        data = r.read(limit + 1)
    if len(data) > limit:
        raise VerifyError(f"{url} is larger than expected")
    return data


def fetch_index(stage: Path, fetch: Callable[[str, int], bytes] = _urlopen_bytes) -> None:
    """Download the signed metadata (small files) into the staging dir."""
    base = f"{REPO}/dists/{SUITE}"
    (stage / "key.asc").write_bytes(fetch(KEY_URL, 1 << 20))
    try:
        (stage / "InRelease").write_bytes(fetch(f"{base}/InRelease", MAX_INDEX))
    except Exception:  # noqa: BLE001 - Anthropic currently publishes Release + Release.gpg only
        (stage / "Release").write_bytes(fetch(f"{base}/Release", MAX_INDEX))
        (stage / "Release.gpg").write_bytes(fetch(f"{base}/Release.gpg", 1 << 20))
    (stage / "Packages").write_bytes(fetch(f"{base}/{PACKAGES_PATH}", MAX_INDEX))


def verify_index(stage: Path, *, now: float | None = None, fingerprint: str = FINGERPRINT) -> dict:
    """Signed Release -> Packages -> newest claude-desktop entry."""
    key = (stage / "key.asc").read_bytes()
    if (stage / "InRelease").exists():
        signed = gpg_verify((stage / "InRelease").read_bytes(), key, fingerprint=fingerprint)
    else:
        signed = gpg_verify((stage / "Release").read_bytes(), key,
                            signature=(stage / "Release.gpg").read_bytes(), fingerprint=fingerprint)
    rel = parse_release(signed.decode("utf-8", "replace"))
    check_release(rel, now=now)
    pk = (stage / "Packages").read_bytes()
    check_index(rel, PACKAGES_PATH, pk)
    return newest(parse_deb822(pk.decode("utf-8", "replace")))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def check_deb(deb: Path, entry: dict) -> None:
    if deb.is_symlink() or not deb.is_file():
        raise VerifyError(f"{deb} is not a regular file")
    if deb.stat().st_size != int(entry["Size"]):
        raise VerifyError(f"{deb.name}: size differs from Packages")
    if sha256_file(deb) != entry["SHA256"]:
        raise VerifyError(f"{deb.name}: SHA256 does not match Packages")
    ctl = deb_control(deb)
    for k in ("Package", "Version", "Architecture"):
        if ctl.get(k) != entry.get(k):
            raise VerifyError(f"control {k}={ctl.get(k)!r} but Packages says {entry.get(k)!r}")


def download_deb(stage: Path, entry: dict, progress: Callable[[int, int], None] | None = None) -> Path:
    import urllib.request
    url = f"{REPO}/{entry['Filename']}"
    size = int(entry["Size"])
    if size > MAX_DEB:
        raise VerifyError("the .deb is implausibly large")
    deb = stage / "claude-desktop.deb"
    h = hashlib.sha256()
    got = 0
    req = urllib.request.Request(url, headers={"User-Agent": "aiws-apps/1"})
    with urllib.request.urlopen(req, timeout=60) as r, open(deb, "wb") as f:  # noqa: S310
        while chunk := r.read(1 << 20):
            got += len(chunk)
            if got > size:
                raise VerifyError("download is larger than Packages says")
            h.update(chunk)
            f.write(chunk)
            if progress:
                progress(got, size)
    if got != size or h.hexdigest() != entry["SHA256"]:
        deb.unlink(missing_ok=True)
        raise VerifyError("the downloaded .deb does not match the signed index")
    return deb


def installed_version() -> str:
    try:
        return json.loads(MANIFEST.read_text()).get("version", "")
    except (OSError, ValueError):
        return ""


# ---- root side ---------------------------------------------------------------------

def _rpm_installed(name: str) -> bool:
    return subprocess.call(["rpm", "-q", "--quiet", name]) == 0


def _copy_regular(src: Path, dst: Path) -> None:
    import stat
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as e:
        raise VerifyError(f"{src}: {e.strerror}") from e
    with os.fdopen(fd, "rb") as fi:
        if not stat.S_ISREG(os.fstat(fi.fileno()).st_mode):
            raise VerifyError(f"{src} is not a regular file")
        with open(dst, "wb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20)


def _integrate(prefix: Path, local: Path = LOCAL) -> tuple[list[str], list[str]]:
    """Expose bin, .desktop, icons and MIME data under /usr/local. Returns (created files, desktop ids)."""
    made: list[str] = []
    desktops: list[str] = []
    usr = prefix / "usr"

    def link(target: Path, at: Path) -> None:
        at.parent.mkdir(parents=True, exist_ok=True)
        if at.is_symlink() or at.exists():
            if at.is_symlink() and str(os.readlink(at)).startswith(str(prefix)):
                at.unlink()
            else:
                print(f"kept existing {at} (not ours)", file=sys.stderr)
                return
        at.symlink_to(target)
        made.append(str(at))

    bins = []
    for name in ("claude-desktop", "ccd"):
        cand = usr / "bin" / name
        if name == "ccd" and not cand.exists():
            cand = usr / "lib" / "claude-desktop" / "resources" / "bin" / "ccd"
        if cand.exists():
            link(cand, local / "bin" / name)
            bins.append(name)
    if "claude-desktop" not in bins:
        main = usr / "lib" / "claude-desktop" / "claude-desktop"
        if main.exists():
            link(main, local / "bin" / "claude-desktop")
            bins.append("claude-desktop")
    apps = usr / "share" / "applications"
    for d in sorted(apps.glob("*.desktop")) if apps.is_dir() else []:
        out = local / "share" / "applications" / d.name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rewrite_desktop(d.read_text(errors="replace"), prefix, bins))
        os.chmod(out, 0o644)
        made.append(str(out))
        desktops.append(d.name)
    for sub in ("icons", "pixmaps"):
        src = usr / "share" / sub
        if src.is_dir():
            for f in sorted(src.rglob("*")):
                if f.is_file():
                    link(f, local / "share" / sub / f.relative_to(src))
    mime = usr / "lib" / "claude-desktop" / "resources" / "linux-mime"
    for x in sorted(mime.glob("*.xml")) if mime.is_dir() else []:
        link(x, local / "share" / "mime" / "packages" / x.name)
    return made, desktops


def _refresh_caches(local: Path = LOCAL) -> None:
    for cmd in (["update-desktop-database", "-q", str(local / "share" / "applications")],
                ["gtk-update-icon-cache", "-q", "-t", "-f", str(local / "share" / "icons" / "hicolor")],
                ["update-mime-database", str(local / "share" / "mime")]):
        if shutil.which(cmd[0]):
            subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _zypper(pkgs: list[str], *, required: bool) -> None:
    pkgs = [p for p in pkgs if not _rpm_installed(p)]
    if not pkgs:
        return
    print("installing dependencies: " + " ".join(pkgs), flush=True)
    rc = subprocess.call(["zypper", "-n", "--quiet", "install", "--no-recommends", *pkgs])
    if rc in (102, 106):      # done; a reboot is suggested / an unreachable repository was skipped
        rc = 0
    if rc != 0 and required:
        raise VerifyError(f"zypper could not install the dependencies ({rc})")


def _remove_listed(files: Iterable[str], prefix: Path, local: Path) -> None:
    for f in files:
        p = Path(f)
        allowed = str(p).startswith(str(local) + "/") or p == MODULES_LOAD
        if not allowed:
            continue
        if p.is_symlink() or p.is_file():
            p.unlink()


def install_root(stage: Path, *, prefix: Path = PREFIX, local: Path = LOCAL, manifest: Path = MANIFEST,
                 deps: bool = True, now: float | None = None, fingerprint: str = FINGERPRINT) -> dict:
    """Re-verify a staging dir as root and install from it."""
    if os.geteuid() != 0 and prefix == PREFIX:
        raise VerifyError("must run as root")
    stage = Path(stage)
    if stage.is_symlink() or not stage.is_dir():
        raise VerifyError(f"{stage} is not a directory")
    names = ["key.asc", "Packages", "claude-desktop.deb"]
    names += ["InRelease"] if (stage / "InRelease").exists() else ["Release", "Release.gpg"]
    work = Path(tempfile.mkdtemp(prefix=".root-claude.", dir=stage.parent))
    try:
        os.chmod(work, 0o700)
        for n in names:     # root-owned copies: nothing can change them after the checks
            _copy_regular(stage / n, work / n)
        entry = verify_index(work, now=now, fingerprint=fingerprint)
        deb = work / "claude-desktop.deb"
        check_deb(deb, entry)
        ctl = deb_control(deb)
        need, unknown_d = map_relations(ctl.get("Depends", ""), _rpm_installed if deps else (lambda n: False))
        rec, unknown_r = map_relations(ctl.get("Recommends", ""), _rpm_installed if deps else (lambda n: False))
        for u in unknown_d + unknown_r:
            print(f"note: no openSUSE mapping for '{u}'", file=sys.stderr)
        if deps:
            _zypper(need, required=True)
            _zypper(rec, required=False)
        new = prefix.with_name(prefix.name + ".new")
        old = prefix.with_name(prefix.name + ".old")
        for d in (new, old):
            if d.exists():
                shutil.rmtree(d)
        extract_data(deb, new)
        os.chmod(new, 0o755)
        prev = {}
        if manifest.exists():
            try:
                prev = json.loads(manifest.read_text())
            except ValueError:
                prev = {}
            _remove_listed(prev.get("files", []), prefix, local)
        if prefix.exists():
            prefix.rename(old)
        new.rename(prefix)
        if old.exists():
            shutil.rmtree(old)
        files, desktops = _integrate(prefix, local)
        if deps:   # Cowork needs vhost_vsock (docs: "Cowork requires the vhost_vsock kernel module")
            MODULES_LOAD.parent.mkdir(parents=True, exist_ok=True)
            MODULES_LOAD.write_text("# AIWS: Claude Desktop Cowork VMs\nvhost_vsock\n")
            files.append(str(MODULES_LOAD))
            subprocess.call(["modprobe", "vhost_vsock"], stderr=subprocess.DEVNULL)
        rec_out = {"package": PACKAGE, "version": entry["Version"], "sha256": entry["SHA256"],
                   "prefix": str(prefix), "files": files, "desktop": desktops,
                   "depends": need, "recommends": rec, "unmapped": unknown_d + unknown_r,
                   "installed": int(time.time())}
        manifest.parent.mkdir(parents=True, exist_ok=True)
        tmp = manifest.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec_out, indent=1) + "\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, manifest)
        _refresh_caches(local)
        return rec_out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def remove_root(*, prefix: Path = PREFIX, local: Path = LOCAL, manifest: Path = MANIFEST) -> bool:
    try:
        rec = json.loads(manifest.read_text())
    except (OSError, ValueError):
        rec = {}
    _remove_listed(rec.get("files", []), prefix, local)
    if prefix.exists():
        shutil.rmtree(prefix)
    manifest.unlink(missing_ok=True)
    _refresh_caches(local)
    return bool(rec)


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "install":
        try:
            rec = install_root(Path(argv[1]))
        except VerifyError as e:
            print(f"claude-desktop: {e}", file=sys.stderr)
            return 2
        print(json.dumps({"installed": rec["version"], "desktop": rec["desktop"]}))
        return 0
    if argv == ["remove"]:
        print("removed" if remove_root() else "nothing to remove")
        return 0
    if len(argv) == 2 and argv[0] == "verify":  # no root needed: check a staging dir
        try:
            e = verify_index(Path(argv[1]))
        except VerifyError as e2:
            print(f"claude-desktop: {e2}", file=sys.stderr)
            return 2
        print(json.dumps({k: e[k] for k in ("Version", "Filename", "Size", "SHA256")}))
        return 0
    print("usage: debrepo.py install <staging dir> | remove | verify <dir>", file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
