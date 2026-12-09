"""Default applications: one managed set, whatever the source.

data/catalog/apps.json lists every app and where it comes from:

  zypper          Tumbleweed OSS. On the ISO (patterns-aiws), so the installer
                  puts them on disk offline. Updated by zypper dup.
  vendor-repo     The vendor's own signed RPM repo (Vivaldi, VS Code, Grok).
                  aiws-privileged repo-add <id> adds it from a fixed table with
                  a pinned key fingerprint; then zypper installs. zypper dup
                  updates them like any other package.
  claude-desktop  Anthropic's .deb repo, verified the way apt would
                  (src/aiws/debrepo.py) and unpacked into /opt/claude-desktop.
                  `aiws apps update` re-installs when Packages has a newer version.
  github-rpm      Latest GitHub release RPM, sha256-checked (SHA256SUMS.txt or the
                  API's asset digest, plus a detached signature when the project
                  pins a key), installed with zypper. `aiws apps update` re-checks.
  flatpak         Flathub, system scope. `aiws update` runs flatpak update.
  appimage        Per user through Gear Lever (optional apps only).

Proprietary apps are never copied onto the ISO: aiws-apps-firstboot.service
installs the selected ones from their vendors on the first boot with network,
and only marks itself done when everything succeeded (otherwise it retries on
the next boot and from `aiws update`).
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import debrepo, paths, settings, util

CATEGORIES = ("browser", "editor", "ai", "gamedev", "graphics", "media", "stores", "dev")
SOURCES = ("zypper", "vendor-repo", "claude-desktop", "github-rpm", "flatpak", "appimage")
# The ids aiws-privileged's repo_row() knows (tests keep the two in sync).
REPO_IDS = ("vivaldi", "vscode", "grok-bot", "grok-build")

CACHE = debrepo.CACHE                       # 1777 via tmpfiles.d/aiws.conf: download drop box
SYS_STATE = Path("/var/lib/aiws/apps")
FIRSTBOOT_DONE = SYS_STATE / "firstboot-done"
SYS_LOG = Path("/var/log/aiws-apps.log")
UA = "aiws-apps/1 (+https://github.com/FartGarfunkel/OpenSUSE-AIWS)"
MAX_RPM = 2 * 1024 * 1024 * 1024

PKG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
FLATPAK_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+){2,}$")
GH_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
FPR_RE = re.compile(r"^[0-9A-F]{40}$")


@dataclass
class App:
    id: str
    name: str
    category: str
    source: str
    default: bool = False
    proprietary: bool = False
    packages: list[str] = field(default_factory=list)
    repo: str = ""
    flatpak: str = ""
    github: dict = field(default_factory=dict)
    url: str = ""
    desktop: list[str] = field(default_factory=list)
    options: dict = field(default_factory=dict)
    suite: list[dict] = field(default_factory=list)
    scope: str = "system"
    note: str = ""
    description: str = ""
    homepage: str = ""
    license: str = ""
    verified: str = ""


# ---- catalog --------------------------------------------------------------------

def load_raw(path: Path | None = None) -> dict:
    with open(path or paths.CATALOG / "apps.json", encoding="utf-8") as f:
        return json.load(f)


def validate(raw: dict) -> list[str]:
    """Every problem in the catalog, as readable strings (empty = valid)."""
    errs: list[str] = []
    seen: set[str] = set()
    fields = App.__dataclass_fields__
    for a in raw.get("apps", []):
        i = a.get("id", "?")
        e = lambda m: errs.append(f"{i}: {m}")  # noqa: E731
        if not ID_RE.match(str(i)):
            e("bad id")
        if i in seen:
            e("duplicate id")
        seen.add(i)
        for k in ("id", "name", "category", "source", "default"):
            if k not in a:
                e(f"missing {k}")
        for k in a:
            if k not in fields:
                e(f"unknown field {k}")
        if a.get("category") not in CATEGORIES:
            e(f"category {a.get('category')!r} not in {CATEGORIES}")
        src = a.get("source")
        if src not in SOURCES:
            e(f"source {src!r} not in {SOURCES}")
        if not isinstance(a.get("default"), bool) or not isinstance(a.get("proprietary", False), bool):
            e("default/proprietary must be true or false")
        pk = a.get("packages", [])
        if src in ("zypper", "vendor-repo", "github-rpm"):
            if not pk:
                e("needs packages")
        if any(not PKG_RE.match(p) for p in pk):
            e("bad package name")
        if src == "zypper" and a.get("proprietary"):
            e("proprietary apps never come from zypper/the ISO")
        if src == "vendor-repo" and a.get("repo") not in REPO_IDS:
            e(f"repo {a.get('repo')!r} is not in aiws-privileged's table {REPO_IDS}")
        if src == "flatpak" and not FLATPAK_RE.match(a.get("flatpak", "")):
            e("needs a flatpak app id")
        if src == "claude-desktop" and i != "claude-desktop":
            e("source claude-desktop is only for the claude-desktop app")
        if src == "appimage":
            if a.get("scope") != "user":
                e("AppImages are per user (scope: user)")
            if not str(a.get("url", "")).startswith("https://"):
                e("needs an https url")
        if a.get("scope", "system") not in ("system", "user"):
            e("scope must be system or user")
        if src == "github-rpm":
            g = a.get("github", {})
            if not GH_REPO_RE.match(g.get("repo", "")):
                e("github.repo must be owner/name")
            if g.get("resolve") not in ("redirect", "api"):
                e("github.resolve must be redirect or api")
            try:
                if "version" not in re.compile(g.get("asset", "")).groupindex:
                    e("github.asset needs a (?P<version>...) group")
            except re.error as x:
                e(f"github.asset: {x}")
            if g.get("resolve") == "redirect" and not g.get("sums"):
                e("redirect resolution needs a sums file")
            if g.get("signature") and not (g.get("key_asset") and FPR_RE.match(g.get("fingerprint", ""))):
                e("a signature needs key_asset and a 40-hex fingerprint")
            for s in a.get("suite", []):
                if not PKG_RE.match(s.get("package", "")) or not GH_REPO_RE.match(s.get("repo", "")):
                    e(f"bad suite entry {s}")
        for k in ("homepage", "url"):
            if a.get(k) and not str(a[k]).startswith("https://"):
                e(f"{k} must be https")
    return errs


def catalog() -> list[App]:
    raw = load_raw()
    fields = App.__dataclass_fields__
    return [App(**{k: v for k, v in a.items() if k in fields}) for a in raw["apps"]]


def get(app_id: str) -> App:
    for a in catalog():
        if a.id == app_id:
            return a
    util.die(f"unknown app '{app_id}'. Try: aiws apps list")


def default_ids() -> list[str]:
    return [a.id for a in catalog() if a.default]


def selected_ids() -> list[str]:
    sel = settings.get("apps.selected")
    if not isinstance(sel, list):
        return default_ids()
    known = {a.id for a in catalog()}
    return [i for i in sel if i in known]


def option(app_id: str, key: str, default=None):
    v = settings.get(f"apps.options.{app_id}.{key}")
    if v is None:
        return get(app_id).options.get(key, default)
    return v


# ---- pure helpers (unit-tested) ---------------------------------------------------

def rpmvercmp(a: str, b: str) -> int:
    """rpm's version comparison (rpmvercmp.c): -1, 0, 1."""
    if a == b:
        return 0
    sa = re.findall(r"~|\^|[0-9]+|[A-Za-z]+", a)
    sb = re.findall(r"~|\^|[0-9]+|[A-Za-z]+", b)
    while sa or sb:
        x = sa.pop(0) if sa else None
        y = sb.pop(0) if sb else None
        if x == "~" or y == "~":
            if x != y:
                return -1 if x == "~" else 1
            continue
        if x == "^" or y == "^":   # above the end of the string, below any further segment
            if x == y:
                continue
            if x == "^":
                return 1 if y is None else -1
            return -1 if x is None else 1
        if x is None:
            return -1
        if y is None:
            return 1
        xd, yd = x.isdigit(), y.isdigit()
        if xd != yd:
            return 1 if xd else -1
        if xd:
            xi, yi = int(x), int(y)
            if xi != yi:
                return 1 if xi > yi else -1
        elif x != y:
            return 1 if x > y else -1
    return 0


def parse_sums(text: str) -> dict[str, str]:
    """sha256sum output -> {filename: hex}."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(\S+)\s*$", line)
        if m:
            out[m.group(2)] = m.group(1).lower()
    return out


def pick_asset(names, pattern: str) -> tuple[str, str] | None:
    rx = re.compile(pattern)
    for n in names:
        m = rx.match(n)
        if m:
            return n, m.group("version")
    return None


def tag_from_location(location: str) -> str:
    m = re.search(r"/releases/tag/([^/?#]+)$", location.strip())
    if not m:
        raise ValueError(f"not a release tag URL: {location}")
    tag = urllib.request.unquote(m.group(1))
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", tag):
        raise ValueError(f"suspicious tag {tag!r}")
    return tag


def api_pick(release: dict, pattern: str) -> dict | None:
    """From a GitHub API release: the matching asset with its sha256 digest."""
    if release.get("draft") or release.get("prerelease"):
        return None
    hit = pick_asset([x.get("name", "") for x in release.get("assets", [])], pattern)
    if not hit:
        return None
    name, version = hit
    asset = next(x for x in release["assets"] if x.get("name") == name)
    dg = str(asset.get("digest") or "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", dg):
        return None
    url = asset.get("browser_download_url", "")
    if not url.startswith("https://github.com/"):
        return None
    return {"name": name, "version": version, "url": url, "sha256": dg.split(":", 1)[1],
            "size": int(asset.get("size") or 0)}


def favorites_plan(available: set[str], terminal: str = "konsole") -> list[str]:
    """Kickoff favourites in order, keeping only .desktop files that exist."""
    groups = [
        ["preferred://browser"],
        ["org.kde.discover.desktop"],
        ["myrlyn-sudo.desktop", "myrlyn-user.desktop"],
        ["dev.zed.Zed.desktop", "zed.desktop"],
        ["code.desktop"],
        ["claude-desktop.desktop", "com.anthropic.Claude.desktop", "claude.desktop"],
        ["kitty.desktop", "org.kde.konsole.desktop"] if terminal == "kitty"
        else ["org.kde.konsole.desktop", "kitty.desktop"],
        ["org.kde.dolphin.desktop"],
        ["aiws-messages.desktop"],            # your phone's texts and RCS chats
        ["steam.desktop"],                    # aiws-gaming
        ["aiws-game-mode.desktop"],           # Steam Game Mode, as on SteamOS
    ]
    out = []
    for g in groups:
        pick = next((x for x in g if x.startswith("preferred://") or x in available), None)
        if pick:
            out.append(pick)
    return out


# ---- logging, lock, network -------------------------------------------------------

def _log(msg: str) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n"
    target = SYS_LOG if os.geteuid() == 0 else paths.STATE / "apps.log"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def _say(msg: str) -> None:
    util.say(msg)
    _log(msg)


def _warn(msg: str) -> None:
    util.warn(msg)
    _log("WARN " + msg)


@contextlib.contextmanager
def _lock(wait: bool = True):
    """One app transaction at a time, across root (first boot) and users."""
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        fd = os.open(CACHE / ".lock", os.O_RDONLY | os.O_CREAT, 0o644)
    except OSError:
        yield True     # no cache dir (dev tree without tmpfiles): no cross-process lock
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if not wait:
                yield False
                return
            # never a silent hang: say what it waits for (first boot installs apps for a while)
            busy = "the first-boot app installs" if FIRSTBOOT_DONE.parent.exists() and not FIRSTBOOT_DONE.exists() \
                else "another app install or update"
            util.say(f"waiting for {busy} to finish…")
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield True
    finally:
        os.close(fd)


def online(timeout: float = 4.0) -> bool:
    import socket
    for host in ("download.opensuse.org", "github.com"):
        try:
            socket.create_connection((host, 443), timeout=timeout).close()
            return True
        except OSError:
            continue
    return False


def _get(url: str, limit: int = 4 << 20, accept: str = "") -> bytes:
    h = {"User-Agent": UA}
    if accept:
        h["Accept"] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:  # noqa: S310
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{url}: response too large")
    return data


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _location(url: str) -> str:
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with opener.open(req, timeout=30) as r:
            return r.headers.get("Location", "")
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            return e.headers.get("Location", "")
        raise


def _download(url: str, dest: Path, *, limit: int = MAX_RPM) -> str:
    """Stream to dest, return its sha256."""
    import hashlib
    h = hashlib.sha256()
    got, last = 0, 0.0
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:  # noqa: S310
        total = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(1 << 20):
            got += len(chunk)
            if got > limit:
                raise ValueError("download larger than allowed")
            h.update(chunk)
            f.write(chunk)
            if sys.stdout.isatty() and time.time() - last > 0.5:
                last = time.time()
                pct = f" {got * 100 // total}%" if total else ""
                print(f"\r  {util.human_bytes(got)}{pct}   ", end="", flush=True)
    if sys.stdout.isatty():
        print()
    return h.hexdigest()


# ---- state --------------------------------------------------------------------------

def _rpm_versions(pkgs: list[str]) -> dict[str, str]:
    if not pkgs or not shutil.which("rpm"):
        return {}
    out = util.capture(["rpm", "-q", "--qf", "%{NAME} %{VERSION}\n", *pkgs], timeout=30)
    vers = {}
    for line in out.splitlines():
        p = line.split()
        if len(p) == 2 and p[0] in pkgs:
            vers[p[0]] = p[1]
    return vers


_flatpaks: dict[str, str] | None = None


def _flatpak_list() -> dict[str, str]:
    global _flatpaks
    if _flatpaks is None:
        _flatpaks = {}
        if shutil.which("flatpak"):
            out = util.capture(["flatpak", "list", "--system", "--app", "--columns=application,version"], timeout=30)
            for line in out.splitlines():
                p = line.split("\t")
                if p and p[0]:
                    _flatpaks[p[0].strip()] = (p[1].strip() if len(p) > 1 else "")
    return _flatpaks


def _user_marker(app: App) -> Path:
    return paths.STATE / "apps" / f"{app.id}.json"


def state(app: App) -> tuple[bool, str]:
    """(installed, version)."""
    if app.source in ("zypper", "vendor-repo", "github-rpm"):
        v = _rpm_versions(app.packages)
        return (len(v) == len(app.packages), v.get(app.packages[0], ""))
    if app.source == "flatpak":
        fl = _flatpak_list()
        return (app.flatpak in fl, fl.get(app.flatpak, ""))
    if app.source == "claude-desktop":
        v = debrepo.installed_version()
        return (bool(v), v)
    if app.source == "appimage":
        try:
            rec = json.loads(_user_marker(app).read_text())
            return (Path(rec.get("path", "")).exists(), rec.get("version", ""))
        except (OSError, ValueError):
            return (False, "")
    return (False, "")


def status(ids: list[str] | None = None) -> dict:
    sel = set(selected_ids())
    out = []
    for a in catalog():
        if ids and a.id not in ids:
            continue
        inst, ver = state(a)
        out.append({"id": a.id, "name": a.name, "category": a.category, "source": a.source,
                    "default": a.default, "selected": a.id in sel, "installed": inst, "version": ver,
                    "proprietary": a.proprietary, "scope": a.scope, "note": a.note})
    return {"first_boot": {"enabled": bool(settings.get("apps.first_boot", True)),
                           "done": FIRSTBOOT_DONE.exists(), "log": str(SYS_LOG)},
            "apps": out}


# ---- root steps (all through aiws-privileged) ----------------------------------------

def _root(*args: str) -> int:
    return util.privileged(*args, check=False)


def can_root_quietly() -> bool:
    return os.geteuid() == 0 or util.can_sudo_silently()


# ---- installers ------------------------------------------------------------------------

def _install_rpms(app: App) -> int:
    missing = [p for p in app.packages if p not in _rpm_versions(app.packages)]
    if not missing:
        return 0
    if app.source == "vendor-repo":
        _say(f"{app.name}: adding the vendor repository ({app.repo})")
        rc = _root("repo-add", app.repo)
        if rc:
            return rc
    return _root("pkg-install", *missing)


def _install_flatpak(app: App) -> int:
    if not shutil.which("flatpak"):
        rc = _root("pkg-install", "flatpak", "flatpak-remote-flathub")
        if rc:
            return rc
    return _root("flatpak-install", app.flatpak)


def _install_local_rpm(path: Path, sha256: str, key: Path | None = None) -> int:
    """key: the app's release key (already checked against the catalog pin); the
    root helper re-checks it and uses it when the RPM itself is signed by it."""
    if key is not None and key.is_file() and not key.is_symlink():
        return _root("pkg-install-local", str(path), sha256, str(key))
    return _root("pkg-install-local", str(path), sha256)


def _vendor_key(app_id: str) -> Path:
    return CACHE / f"{app_id}.key.asc"


def resolve_github(spec: dict) -> dict:
    """Latest release asset: {name, version, url, sha256[, sig_url, key_url]}."""
    repo = spec["repo"]
    if spec["resolve"] == "api":
        rel = json.loads(_get(f"https://api.github.com/repos/{repo}/releases/latest",
                              accept="application/vnd.github+json"))
        hit = api_pick(rel, spec["asset"])
        if not hit:
            raise ValueError(f"{repo}: no matching asset with a sha256 digest in the latest release")
        return hit
    # Like ArtCraft Launcher itself: /releases/latest redirects to the tag (no API quota)
    tag = tag_from_location(_location(f"https://github.com/{repo}/releases/latest"))
    base = f"https://github.com/{repo}/releases/download/{tag}"
    sums = parse_sums(_get(f"{base}/{spec['sums']}").decode("utf-8", "replace"))
    hit = pick_asset(sorted(sums), spec["asset"])
    if not hit:
        raise ValueError(f"{repo} {tag}: no asset matching {spec['asset']}")
    name, version = hit
    out = {"name": name, "version": version, "url": f"{base}/{name}", "sha256": sums[name], "tag": tag}
    if spec.get("signature"):
        out["sig_url"] = f"{base}/{name}{spec['signature']}"
        out["key_url"] = f"{base}/{spec['key_asset']}"
        if spec["key_asset"] not in sums or f"{name}{spec['signature']}" not in sums:
            raise ValueError(f"{repo} {tag}: signature or key missing from {spec['sums']}")
        out["sig_sha256"] = sums[f"{name}{spec['signature']}"]
        out["key_sha256"] = sums[spec["key_asset"]]
    return out


def _fetch_verified_rpm(app_name: str, hit: dict, spec: dict, key_out: Path | None = None) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / hit["name"]
    if dest.exists() and not dest.is_symlink():
        dest.unlink()
    _say(f"{app_name}: downloading {hit['name']}")
    got = _download(hit["url"], dest)
    if got != hit["sha256"]:
        dest.unlink(missing_ok=True)
        raise debrepo.VerifyError(f"{hit['name']}: sha256 {got} does not match {hit['sha256']}")
    if hit.get("sig_url"):
        import hashlib
        sig, key = _get(hit["sig_url"], 1 << 20), _get(hit["key_url"], 1 << 20)
        if hashlib.sha256(sig).hexdigest() != hit["sig_sha256"] or hashlib.sha256(key).hexdigest() != hit["key_sha256"]:
            dest.unlink(missing_ok=True)
            raise debrepo.VerifyError("signature/key files do not match the release's sums")
        try:
            debrepo.gpg_verify(dest, key, signature=sig, fingerprint=spec["fingerprint"])
        except debrepo.VerifyError:
            dest.unlink(missing_ok=True)
            raise
        _say(f"{app_name}: signature OK (key {spec['fingerprint'][-16:]})")
        if key_out is not None:   # keep the verified key for the RPM's own signature check
            if key_out.is_symlink():
                key_out.unlink()
            key_out.write_bytes(key)
    return dest


def _install_github(app: App, *, only_if_newer: bool = False) -> int:
    spec = app.github
    try:
        hit = resolve_github(spec)
    except (OSError, ValueError, urllib.error.URLError) as e:
        _warn(f"{app.name}: could not resolve the latest release ({e})")
        return 1
    have = _rpm_versions(app.packages).get(app.packages[0], "")
    if have and rpmvercmp(have, hit["version"]) >= 0:
        if not only_if_newer:
            _say(f"{app.name} {have} is current")
        return 0
    if only_if_newer and not have:
        return 0
    try:
        f = _fetch_verified_rpm(app.name, hit, spec, _vendor_key(app.id) if spec.get("fingerprint") else None)
    except (OSError, ValueError, urllib.error.URLError, debrepo.VerifyError) as e:
        _warn(f"{app.name}: {e}")
        return 1
    try:
        rc = _install_local_rpm(f, hit["sha256"], _vendor_key(app.id))
    finally:
        f.unlink(missing_ok=True)
    if rc == 0:
        _say(f"{app.name} {hit['version']} installed")
    return rc


def _install_craft_suite(app: App, *, update: bool = False) -> int:
    """The official Craft apps: install the missing ones, and (update=True) bring
    installed ones up to date. Same checks as the launcher itself: the release's
    signed SHA256SUMS, the detached signature and the RPM signature, all by the
    pinned ArtCraft release key."""
    have = _rpm_versions([s.get("rpm", s["package"]) for s in app.suite])
    sig = {k: app.github[k] for k in ("signature", "key_asset", "fingerprint") if k in app.github}
    failed = done = 0
    for s in app.suite:
        spec = {"repo": s["repo"], "resolve": "redirect", "sums": "SHA256SUMS.txt", **sig,
                "asset": rf"^{re.escape(s['package'])}-(?P<version>[0-9][^-]*)-linux-x86_64\.rpm$"}
        cur = have.get(s.get("rpm", s["package"]), "")
        if cur and not update:
            continue
        try:
            hit = resolve_github(spec)
        except (OSError, ValueError, urllib.error.URLError) as e:
            _say(f"  skip {s['package']} (no linux-x86_64 RPM on the latest release: {e})")
            continue
        if cur and rpmvercmp(cur, hit["version"]) >= 0:
            continue
        try:
            f = _fetch_verified_rpm(s["package"], hit, spec, _vendor_key(app.id))
            try:
                rc = _install_local_rpm(f, hit["sha256"], _vendor_key(app.id))   # same vendor key
            finally:
                f.unlink(missing_ok=True)
        except (OSError, ValueError, urllib.error.URLError, debrepo.VerifyError) as e:
            _warn(f"{s['package']}: {e}")
            rc = 1
        if rc == 0:
            done += 1
            _say(f"  {s['package']} {hit['version']} {'updated' if cur else 'installed'}")
        failed += bool(rc)
    if failed:
        _warn(f"Craft suite: {failed} app(s) failed; AIWS retries with `aiws update`, "
              "and ArtCraft Launcher can install them from the tray")
    elif done:
        _say(f"Craft suite: {done} app(s) {'updated' if update else 'installed'}")
    return 0   # the launcher is the suite's installer; never block on the suite


def claude_check() -> tuple[str, dict, Path]:
    """Stage + verify Anthropic's index. Returns (installed version, newest entry, stage dir)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="claude-desktop.", dir=CACHE))
    try:
        debrepo.fetch_index(stage)
        entry = debrepo.verify_index(stage)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return debrepo.installed_version(), entry, stage


def _install_claude(*, only_if_newer: bool = False) -> int:
    try:
        have, entry, stage = claude_check()
    except (OSError, ValueError, urllib.error.URLError, debrepo.VerifyError) as e:
        _warn(f"Claude Desktop: could not verify Anthropic's repository ({e})")
        return 1
    try:
        if have and debrepo.deb_version_cmp(have, entry["Version"]) >= 0:
            if not only_if_newer:
                _say(f"Claude Desktop {have} is current")
            return 0
        if only_if_newer and not have:
            return 0
        _say(f"Claude Desktop {entry['Version']} (beta, unofficial on openSUSE): downloading "
             f"{util.human_bytes(int(entry['Size']))} from Anthropic's apt repository")

        def prog(got, total, _last=[0.0]):  # noqa: B006 - tiny throttle state
            if sys.stdout.isatty() and time.time() - _last[0] > 0.5:
                _last[0] = time.time()
                print(f"\r  {util.human_bytes(got)} / {util.human_bytes(total)}   ", end="", flush=True)
        try:
            debrepo.download_deb(stage, entry, prog)
        finally:
            if sys.stdout.isatty():
                print()
        # root copies the staged files and re-verifies the whole chain itself
        rc = _root("claude-desktop-install", str(stage))   # the helper adds the caller to kvm (Cowork)
        if rc == 0:
            _say(f"Claude Desktop {entry['Version']} installed (/opt/claude-desktop). "
                 "Cowork needs KVM: log out and back in once so the kvm group applies.")
        return rc
    except (OSError, urllib.error.URLError, debrepo.VerifyError) as e:
        _warn(f"Claude Desktop: {e}")
        return 1
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def _install_appimage(app: App) -> int:
    if os.geteuid() == 0:
        _warn(f"{app.name} is a per-user app; run `aiws apps install {app.id}` as your user")
        return 1
    if not shutil.which("gearlever"):
        rc = _root("pkg-install", "gearlever")
        if rc:
            return rc
    loc = _location(app.url)
    if not loc.startswith("https://"):
        _warn(f"{app.name}: {app.url} did not redirect to an https download")
        return 1
    name = loc.rsplit("/", 1)[-1]
    if not re.fullmatch(r"[A-Za-z0-9._+-]+\.AppImage", name):
        _warn(f"{app.name}: unexpected file {name}")
        return 1
    dl = paths.USER_HOME / ".cache" / "aiws" / "apps"
    dl.mkdir(parents=True, exist_ok=True)
    f = dl / name
    _say(f"{app.name}: downloading {name} (no checksum is published; HTTPS only)")
    _download(loc, f, limit=4 << 30)
    f.chmod(0o755)
    shelf = paths.USER_HOME / "AppImages"          # Gear Lever's default folder
    before = set(shelf.glob("*")) if shelf.is_dir() else set()
    r = subprocess.run(["gearlever", "--integrate", str(f)], input="y\n", text=True)
    if r.returncode != 0:
        return r.returncode
    after = set(shelf.glob("*")) if shelf.is_dir() else set()
    new = sorted(after - before)
    integrated = new[0] if new else f
    if integrated != f:
        f.unlink(missing_ok=True)
    m = re.search(r"(\d+(?:\.\d+)+(?:-\d+)?)", name)
    marker = _user_marker(app)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"path": str(integrated), "version": m.group(1) if m else "", "file": name}))
    return 0


def install_one(app: App) -> int:
    inst, ver = state(app)
    if app.source == "github-rpm":
        rc = _install_github(app)
        if rc == 0 and app.suite and option(app.id, "craft_suite", False):
            _install_craft_suite(app)
        return rc
    if app.source == "claude-desktop":
        return _install_claude()
    if inst:
        _say(f"{app.name} is installed{f' ({ver})' if ver else ''}")
        return 0
    _say(f"Installing {app.name}{' (proprietary, from the vendor)' if app.proprietary else ''}")
    if app.source in ("zypper", "vendor-repo"):
        return _install_rpms(app)
    if app.source == "flatpak":
        return _install_flatpak(app)
    if app.source == "appimage":
        return _install_appimage(app)
    return 1


def install(ids: list[str], *, select: bool = True) -> int:
    apps_ = [get(i) for i in ids]
    failed = []
    with _lock() as ok:
        if not ok:
            util.die("another app installation is running")
        for a in apps_:
            if install_one(a) != 0:
                failed.append(a.name)
    if select:
        sel = selected_ids()
        settings.set("apps.selected", sel + [a.id for a in apps_ if a.id not in sel])
    if os.geteuid() != 0:
        user_login(quiet=True)
    if failed:
        _warn("failed: " + ", ".join(failed))
    return 1 if failed else 0


def remove(ids: list[str]) -> int:
    rc_all = 0
    for a in [get(i) for i in ids]:
        inst, _ = state(a)
        if not inst:
            util.say(f"{a.name} is not installed")
        elif a.source == "zypper" and a.category == "stores":
            # patterns-aiws Requires the stores: zypper would remove the whole pattern too
            util.warn(f"{a.name} is required by the AIWS pattern; keep it, or remove patterns-aiws first")
            rc_all |= 1
            continue
        elif a.source == "zypper":
            rc_all |= _root("pkg-remove", *a.packages)
        elif a.source in ("vendor-repo", "github-rpm"):
            rc = _root("pkg-remove", *a.packages)
            if rc == 0 and a.source == "vendor-repo":
                rc = _root("repo-remove", a.repo)
            rc_all |= rc
        elif a.source == "flatpak":
            rc_all |= _root("flatpak-remove", a.flatpak)
        elif a.source == "claude-desktop":
            rc_all |= _root("claude-desktop-remove")
        elif a.source == "appimage":
            try:
                rec = json.loads(_user_marker(a).read_text())
                rc_all |= subprocess.call(["gearlever", "--remove", rec["path"]])
                _user_marker(a).unlink(missing_ok=True)
            except (OSError, ValueError, KeyError):
                rc_all |= 1
        if a.id in selected_ids():
            settings.set("apps.selected", [i for i in selected_ids() if i != a.id])
    return 1 if rc_all else 0


def _pending(scope_system_only: bool) -> list[App]:
    sel = set(selected_ids())
    out = []
    for a in catalog():
        if a.id not in sel or (scope_system_only and a.scope != "system"):
            continue
        if not state(a)[0]:
            out.append(a)
    return out


def update(ids: list[str] | None = None, *, triggered: bool = False) -> int:
    """Check the sources zypper doesn't cover; install selected apps still missing."""
    if not online():
        _say("apps: offline, skipping update checks")
        return 0
    if triggered and not can_root_quietly():
        _say("apps: update checks need admin rights; run `aiws update` to do them")
        return 0
    failed = []
    with _lock(wait=not triggered) as ok:
        if not ok:
            return 0
        for a in catalog():
            if ids and a.id not in ids:
                continue
            inst, _ = state(a)
            if not inst:
                continue
            if a.source == "github-rpm":
                if _install_github(a, only_if_newer=True):
                    failed.append(a.name)
                if a.suite and option(a.id, "craft_suite", False):
                    _install_craft_suite(a, update=True)
            elif a.source == "claude-desktop":
                if _install_claude(only_if_newer=True):
                    failed.append(a.name)
        # first boot still has work (offline then, or a vendor was down): finish it here
        if not ids and settings.get("apps.first_boot", True) and not FIRSTBOOT_DONE.exists():
            for a in _pending(scope_system_only=True):
                if install_one(a):
                    failed.append(a.name)
    if failed:
        _warn("apps failed: " + ", ".join(failed))
    return 1 if failed else 0


# ---- first boot (root, aiws-apps-firstboot.service) --------------------------------------

def _notify(msg: str, level: str = "info") -> None:
    """Tell the logged-in user through AIWS Core's event feed (aiws core watch)."""
    try:
        from . import core
        core.event("apps", msg, level, notify=True)
    except Exception:  # noqa: BLE001 - never fail on notifications
        pass


def firstboot(wait_online: int = 900) -> int:
    if os.geteuid() != 0:
        util.die("aiws apps firstboot runs as root (aiws-apps-firstboot.service)")
    if FIRSTBOOT_DONE.exists():
        return 0
    if not settings.get("apps.first_boot", True):
        _log("first boot app installs are off (apps.first_boot=false)")
        return 0
    _log("first boot: start")
    deadline = time.time() + wait_online
    while not online():
        if time.time() > deadline:
            _log("first boot: still offline; will retry on the next boot or `aiws update`")
            _notify("No network yet: your default apps install on the next boot, or run `aiws apps update`.", "warn")
            return 0
        time.sleep(15)
    todo = _pending(scope_system_only=True)
    _log("first boot: to install: " + (", ".join(a.id for a in todo) or "nothing"))
    failed = []
    with _lock() as _:
        for a in todo:
            try:
                rc = install_one(a)
            except Exception as e:  # noqa: BLE001 - one app must not stop the rest
                _log(f"{a.id}: {e!r}")
                rc = 1
            if rc:
                failed.append(a.name)
    if failed:
        msg = (f"{len(failed)} app(s) could not be installed yet: {', '.join(failed)}. "
               f"AIWS retries on the next boot and with `aiws update`. Log: {SYS_LOG}")
        _log("first boot: " + msg)
        _notify(msg, "warn")
        return 0
    SYS_STATE.mkdir(parents=True, exist_ok=True)
    FIRSTBOOT_DONE.touch()
    _log("first boot: done")
    if todo:
        _notify(f"Your apps are ready: {', '.join(a.name for a in todo)}.")
    return 0


# ---- per-user integration (every login, from `aiws setup`) -------------------------------

ARTCRAFT_ID = "ai.storyteller.artcraft-launcher"
ARTCRAFT_SETTINGS = "(auto_update:true,notify:true,check_every:Hour,close_to_tray:true)"


def seed_artcraft_ron(text: str | None) -> str | None:
    """ArtCraft Launcher's eframe app.ron: turn auto_update on (upstream default off),
    so the tray copy installs Craft updates instead of only notifying. None = unchanged."""
    if not text or not text.strip():
        return '{\n    "settings": "%s",\n}\n' % ARTCRAFT_SETTINGS
    if "auto_update:true" in text:
        return None
    if "auto_update:false" in text:
        return text.replace("auto_update:false", "auto_update:true")
    new, n = re.subn(r'("settings":\s*")\(', r"\1(auto_update:true,", text, count=1)
    return new if n else None


def _seed_artcraft() -> list[str]:
    if not Path("/usr/bin/artcraft-launcher").exists():
        return []
    notes = []
    auto = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "autostart" / f"{ARTCRAFT_ID}.desktop"
    if not auto.exists():
        auto.parent.mkdir(parents=True, exist_ok=True)
        auto.write_text(
            "[Desktop Entry]\nType=Application\nName=ArtCraft Launcher\n"
            "Comment=Install and update the Craft App Suite\n"
            'Exec="/usr/bin/artcraft-launcher" --hidden\n'
            f"Icon={ARTCRAFT_ID}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
            "X-KDE-autostart-after=panel\nX-KDE-startup-notify=false\nX-AIWS=true\n")
        notes.append("ArtCraft Launcher starts in the tray at login")
    share = Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share"))
    for ron in (share / ARTCRAFT_ID / "app.ron", share / "egui" / ARTCRAFT_ID / "app.ron"):
        cur = ron.read_text() if ron.exists() else None
        new = seed_artcraft_ron(cur)
        if new is not None:
            ron.parent.mkdir(parents=True, exist_ok=True)
            ron.write_text(new)
    return notes


def _seed_wave() -> list[str]:
    """Wave's own updater off (once): `aiws apps update` is its update path."""
    if not Path("/usr/bin/waveterm").exists() and not Path("/opt/Wave/waveterm").exists():
        return []
    if not option("wave", "disable_self_update", True):
        return []
    mark = paths.STATE / "apps" / "wave-autoupdate-seeded"
    if mark.exists():
        return []
    f = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "waveterm" / "settings.json"
    try:
        cur = json.loads(f.read_text()) if f.exists() else {}
    except ValueError:
        return []   # never rewrite a settings file we cannot parse
    if "autoupdate:enabled" not in cur:
        cur["autoupdate:enabled"] = False
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(cur, indent=2) + "\n")
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.touch()
    return ["Wave Terminal updates through `aiws apps update` (its own updater is off)"]


APP_DIRS = ("/usr/local/share/applications", "/usr/share/applications",
            "/var/lib/flatpak/exports/share/applications")


def _available_desktops() -> set[str]:
    dirs = [*APP_DIRS, str(paths.USER_HOME / ".local" / "share" / "applications")]
    out: set[str] = set()
    for d in dirs:
        try:
            out |= {p for p in os.listdir(d) if p.endswith(".desktop")}
        except OSError:
            continue
    return out


def _default_browser() -> list[str]:
    mark = paths.STATE / "apps" / "browser-set"
    if mark.exists() or not settings.get("apps.default_browser", True):
        return []
    if "vivaldi-stable.desktop" not in _available_desktops() or not shutil.which("xdg-settings"):
        return []
    subprocess.call(["xdg-settings", "set", "default-web-browser", "vivaldi-stable.desktop"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.touch()   # once: a browser you pick later stays yours
    return ["Vivaldi is the default web browser"]


def _kickoff() -> list[str]:
    from . import desktop, plasma
    if desktop.current() != "kde" or not settings.get("apps.kickoff_favorites", True):
        return []
    term = "kitty" if settings.get("desktop.terminal", "auto") == "kitty" else "konsole"
    plan = favorites_plan(_available_desktops(), term)
    st = paths.STATE / "apps" / "kickoff-favorites.json"
    try:
        done = json.loads(st.read_text())
    except (OSError, ValueError):
        done = None
    first = done is None
    new = plan if first else [x for x in plan if x not in done]
    if not new:
        return []
    notes = plasma.add_favorites(plan if first else new, replace=first)
    if not any(n.startswith("error") for n in notes):
        st.parent.mkdir(parents=True, exist_ok=True)
        st.write_text(json.dumps(sorted(set((done or []) + plan))))
    return notes


def user_login(*, graphical: bool | None = None, quiet: bool = False) -> list[str]:
    """Idempotent per-user bits; never raises."""
    if os.geteuid() == 0:
        return []
    if graphical is None:
        graphical = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
    notes: list[str] = []
    steps = [_seed_artcraft, _seed_wave] + ([_default_browser, _kickoff] if graphical else [])
    for fn in steps:
        try:
            notes += fn()
        except Exception as e:  # noqa: BLE001 - login must never break on this
            notes.append(f"error: {fn.__name__}: {e}")
    if not quiet:
        for n in notes:
            util.say(f"apps: {n}")
    return notes


# ---- CLI -------------------------------------------------------------------------------

def cli(argv: list[str], *, as_json: bool = False) -> int:
    G, D, B, R, Y = util.GREEN, util.DIM, util.BOLD, util.RESET, util.YELLOW
    sub, args = (argv[0], argv[1:]) if argv else ("list", [])
    if sub in ("list", "ls", "status", "st"):
        st = status(args or None)
        if as_json:
            print(json.dumps(st, indent=1))
            return 0
        if sub in ("status", "st"):
            fb = st["first_boot"]
            print(f"{B}First boot installs{R}  "
                  f"{'done' if fb['done'] else ('pending (retries next boot / aiws update)' if fb['enabled'] else 'off')}"
                  f"  {D}log: {fb['log']}{R}")
            rows = [x for x in st["apps"] if x["selected"] or x["installed"]]
        else:
            rows = st["apps"]
        cat = None
        for x in sorted(rows, key=lambda r: (CATEGORIES.index(r["category"]), r["name"].lower())):
            if x["category"] != cat:
                cat = x["category"]
                print(f"\n{util.TEAL}{B}{cat}{R}")
            mark = f"{G}✔{R}" if x["installed"] else (f"{Y}…{R}" if x["selected"] else " ")
            sel = f"{G}★{R}" if x["selected"] else " "
            ver = f"{G}{x['version'][:16]}{R}" if x["installed"] else f"{D}{'not installed'}{R}"
            flags = " ".join(f for f, on in (("proprietary", x["proprietary"]), ("per-user", x["scope"] == "user")) if on)
            print(f"  {mark}{sel} {x['id']:15} {x['name'][:30]:31} {x['source']:15} {ver:28} {D}{flags}"
                  f"{(' · ' + x['note']) if x['note'] and sub in ('status', 'st') else ''}{R}")
        print(f"\n{D}★ selected · ✔ installed · … selected, not installed yet{R}")
        print(f"{D}aiws apps install <id> · aiws apps remove <id> · aiws apps update{R}")
        return 0
    if sub in ("install", "add"):
        if not args:
            util.die("which app? aiws apps list")
        return install(args)
    if sub in ("remove", "rm"):
        if not args:
            util.die("which app? aiws apps list")
        return remove(args)
    if sub in ("update", "up"):
        return update(args or None)
    if sub == "firstboot":
        return firstboot()
    if sub == "login":
        user_login()
        return 0
    if sub == "validate":
        errs = validate(load_raw())
        for e in errs:
            print(e)
        return 1 if errs else 0
    util.die("aiws apps list|status|install ID..|remove ID..|update [ID..] [--json]")
