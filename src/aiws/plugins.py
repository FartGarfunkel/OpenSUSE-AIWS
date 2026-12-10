"""Omarchy plugins on every AIWS desktop (aiws plugins, Control Center > Plugins).

An Omarchy plugin is a git repo of QML that runs inside Omarchy's shell (bar widgets such as
OmaStats or AI Usage, services, panels; https://plugins.omarchy.org lists them). AIWS ships
that shell (aiws-omarchy, /usr/lib/aiws/omarchy), so plugins work on every AIWS desktop:

- **Hyprland** with Omarchy's shell: as on Omarchy (~/.config/omarchy/shell.json).
- **AIWS Retro and Plasma**: the same shell runs next to Plasma, hosted (aiws-plugins.service,
  `aiws plugins host`; packaging/omarchy-hosted.py patches it for this): only the plugins,
  never Omarchy's menu, wallpaper, notifications, lock or dock - Plasma has its own. Each
  plugin widget gets an item on the Plasma bar (org.opensuse.aiws.plugin) that moves like
  any other in the panel's edit mode; the shell draws the widget over it
  (system/libexec/aiws-plugin-slot). Its config: ~/.config/omarchy/shell-plasma.json.

Plugins are installed once, for both, in ~/.config/omarchy/plugins/<id>/ (where Omarchy
keeps them), and turned on for both. They run as your user, unsandboxed: read one before
adding it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from . import paths, util

OMARCHY = Path(os.environ.get("AIWS_OMARCHY_PATH") or "/usr/lib/aiws/omarchy")
CONF = paths.USER_HOME / ".config" / "omarchy"
PLUGINS = CONF / "plugins"
PLASMA_JSON = CONF / "shell-plasma.json"
HYPR_JSON = CONF / "shell.json"
UNIT = "aiws-plugins.service"
APPLET = "org.opensuse.aiws.plugin"
SLOT_HELPER = "/usr/libexec/aiws/aiws-plugin-slot"
CATALOG_URL = "https://plugins.omarchy.org/catalog.json"
CATALOG_SITE = "https://plugins.omarchy.org/"
CACHE = paths.USER_HOME / ".cache" / "aiws" / "omarchy-catalog.json"
CATALOG_MAX_AGE = 12 * 3600

# Omarchy's own parts that Plasma has already: off in the shell hosted on Plasma
PLASMA_OFF = ["omarchy.background", "omarchy.battery", "omarchy.clipboard", "omarchy.dock",
              "omarchy.idle", "omarchy.image-picker", "omarchy.local-models", "omarchy.lock",
              "omarchy.menu", "omarchy.nightlight", "omarchy.notifications", "omarchy.osd",
              "omarchy.polkit", "omarchy.remote-session"]
SECTIONS = ["left", "centerBegin", "center", "centerEnd", "tray", "right"]
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
URL_RE = re.compile(r"^https://[A-Za-z0-9.-]+/[A-Za-z0-9._~/-]+?(\.git)?/?$")


# ---------------------------------------------------------------- files

def _read(p: Path, default):
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".aiws.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def runtime_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "aiws"


def manifest(d: Path) -> dict | None:
    m = _read(d / "manifest.json", {})
    return m if m.get("id") else None


def installed() -> dict[str, dict]:
    """{id: manifest} of the plugins in ~/.config/omarchy/plugins (with "_dir")."""
    out = {}
    if PLUGINS.is_dir():
        for d in sorted(PLUGINS.iterdir()):
            if d.name.startswith(".") or not d.is_dir():
                continue
            m = manifest(d)
            if m:
                out[str(m["id"])] = dict(m, _dir=str(d))
    return out


def is_widget(m: dict) -> bool:
    kinds = m.get("kinds") or []
    return "bar-widget" in kinds and "bar" not in kinds


def default_section(m: dict) -> str:
    s = str((m.get("barWidget") or {}).get("defaultSection") or "centerEnd")
    s = "centerEnd" if s == "center" else s
    return s if s in SECTIONS else "centerEnd"


def _entry_id(e) -> str:
    return str(e.get("id", "")) if isinstance(e, dict) else str(e or "")


# ---------------------------------------------------------------- the two configs

def _default_layout() -> dict:
    return {s: [] for s in SECTIONS if s != "tray"}


def plasma_config(position: str | None = None) -> dict:
    """The hosted shell's shell.json, normalized: only third-party plugin widgets, all in
    the left section (each is drawn where its Plasma bar item is), Plasma's parts off."""
    cfg = _read(PLASMA_JSON, {})
    cfg["version"] = 1
    bar = cfg["bar"] if isinstance(cfg.get("bar"), dict) else {}
    bar.pop("id", None)                        # the built-in bar: a full-bar plugin can't host
    bar["position"] = position or bar.get("position") or "top"
    bar["background"] = "none"
    layout = bar["layout"] if isinstance(bar.get("layout"), dict) else {}
    widgets = []
    for sec in ["left"] + [s for s in layout if s != "left"]:
        for e in layout.get(sec) or []:
            pid = _entry_id(e)
            if pid and not pid.startswith("omarchy.") and pid not in [_entry_id(w) for w in widgets]:
                widgets.append(e if isinstance(e, dict) else {"id": pid})
    bar["layout"] = dict(_default_layout(), left=widgets)
    cfg["bar"] = bar
    off = [p for p in cfg.get("disabledPlugins") or [] if isinstance(p, str)]
    cfg["disabledPlugins"] = sorted(set(off) | set(PLASMA_OFF))
    cfg["plugins"] = [e for e in cfg.get("plugins") or [] if _entry_id(e) and not _entry_id(e).startswith("omarchy.")]
    return cfg


def hypr_config() -> dict:
    """~/.config/omarchy/shell.json (Omarchy's shell on Hyprland): the user's, else Omarchy's
    defaults (which it is then made from - Omarchy reads a user file instead of them)."""
    cfg = _read(HYPR_JSON, {})
    if not cfg:
        cfg = _read(OMARCHY / "config" / "omarchy" / "shell.json", {}) or {"version": 1}
    cfg.setdefault("version", 1)
    return cfg


def enabled_ids(cfg: dict | None = None) -> list[str]:
    cfg = cfg if cfg is not None else plasma_config()
    ids = [_entry_id(e) for e in ((cfg.get("bar") or {}).get("layout") or {}).get("left") or []]
    ids += [_entry_id(e) for e in cfg.get("plugins") or []]
    return [i for i in ids if i]


def _set_enabled(cfg: dict, m: dict, on: bool, section: str) -> bool:
    pid = str(m["id"])
    bar = cfg.setdefault("bar", {})
    layout = bar.setdefault("layout", {})
    before = json.dumps(cfg, sort_keys=True)
    for sec in list(layout):
        if isinstance(layout[sec], list):
            layout[sec] = [e for e in layout[sec] if _entry_id(e) != pid]
    cfg["plugins"] = [e for e in cfg.get("plugins") or [] if _entry_id(e) != pid]
    if on:
        if is_widget(m):
            layout.setdefault(section, []).append({"id": pid})
        else:
            cfg["plugins"].append({"id": pid})
    return json.dumps(cfg, sort_keys=True) != before


# ---------------------------------------------------------------- the hosted shell

def _env(extra: dict | None = None) -> dict:
    env = util.desktop_env(extra)
    env["OMARCHY_PATH"] = str(OMARCHY)
    env["PATH"] = f"{OMARCHY / 'bin'}:{env.get('PATH', '/usr/bin:/bin')}"
    return env


def host_running() -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "--quiet", UNIT], check=False).returncode == 0


def ipc(*args: str, timeout: float = 5) -> str | None:
    """A call to the running hosted shell (omarchy-shell shell ...); None if it isn't up."""
    if not host_running():
        return None
    try:
        r = subprocess.run([str(OMARCHY / "bin" / "omarchy-shell"), "-q", *args], env=_env(),
                           capture_output=True, text=True, timeout=timeout, check=False)
        return r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None


def _systemctl(verb: str) -> None:
    subprocess.run(["systemctl", "--user", verb, "--no-block", UNIT],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def _kde_session() -> bool:
    from . import session
    return session.current() in session.KDE_BASED


def keep_unblurred() -> bool:
    """Better Blur (AIWS Glass) blurs every window but the classes it lists: the hosted
    shell's bar is a clear strip laid over the Plasma panel, and blurred it blurs the panel
    away. Lists Quickshell's windows (glass.py does on switch-on; this covers older setups).
    True if it had to."""
    group, key = "Effect-better-blur-dx", "WindowClasses"
    rd, wr = shutil.which("kreadconfig6"), shutil.which("kwriteconfig6")
    if not rd or not wr:
        return False
    def get(k: str) -> str:
        r = subprocess.run([rd, "--file", "kwinrc", "--group", group, "--key", k], capture_output=True,
                           text=True, check=False)
        return r.stdout.strip()
    if get("BlurNonMatching") != "true":
        return False
    classes = [c for c in get(key).replace("\\n", "\n").splitlines() if c.strip()]
    if "quickshell" in classes:
        return False
    subprocess.run([wr, "--file", "kwinrc", "--group", group, "--key", key, "\n".join(classes + ["quickshell"])],
                   check=False)
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q:
        subprocess.run([q, "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect", "better_blur_dx"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return True


def host() -> int:
    """aiws-plugins.service: Omarchy's shell next to Plasma, for the plugins only."""
    if not _kde_session():
        print("aiws plugins: not a Plasma session (on Hyprland, Omarchy's own shell hosts them)")
        return 0
    if not (OMARCHY / "shell" / "shell.qml").exists():
        print("aiws plugins: Omarchy's shell is not installed (sudo zypper in aiws-omarchy)", file=sys.stderr)
        return 1
    cfg = plasma_config()
    _write(PLASMA_JSON, cfg)
    if not enabled_ids(cfg):
        print("aiws plugins: no plugin turned on")
        return 0
    qs = shutil.which("qs") or shutil.which("quickshell")
    if not qs:
        print("aiws plugins: Quickshell is missing (sudo zypper in noctalia-qs)", file=sys.stderr)
        return 1
    keep_unblurred()
    rd = runtime_dir()
    rd.mkdir(parents=True, exist_ok=True)
    if not (rd / "omarchy-slots.json").exists():
        _write(rd / "omarchy-slots.json", {"screens": {}, "slots": {}, "seen": {}})
    env = _env({"AIWS_OMARCHY_HOST": "plasma", "AIWS_OMARCHY_SHELL_JSON": str(PLASMA_JSON)})
    os.chdir(paths.USER_HOME)
    os.execvpe(qs, [qs, "-n", "-p", str(OMARCHY / "shell")], env)
    return 1


def _refresh_host() -> None:
    """After a change: the running shell re-reads its plugins and config, or starts/stops."""
    if not _kde_session():
        return
    if not enabled_ids():
        _systemctl("stop")
    elif host_running():
        ipc("shell", "rescanPlugins")
        ipc("shell", "reloadConfig")
    else:
        _systemctl("start")


# ---------------------------------------------------------------- the Plasma bar items

def _plasma_eval(js: str) -> dict | None:
    q = shutil.which("qdbus6") or shutil.which("qdbus-qt6") or shutil.which("qdbus")
    if not q:
        return None
    try:
        r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js],
                           capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in reversed(r.stdout.strip().splitlines()):
        try:
            return json.loads(line)
        except ValueError:
            continue
    return None


ITEMS_JS = r"""
var APPLET = %(applet)s, PID = %(pid)s, LABEL = %(label)s, MODE = %(mode)s;
var out = {added: 0, removed: 0, placed: []};
var ps = panels();
function pidOf(w) { w.currentConfigGroup = ["General"]; return String(w.readConfig("pluginId", "")); }
ps.forEach(function (p) {
    p.widgets(APPLET).forEach(function (w) {
        var id = pidOf(w);
        if (MODE === "remove" && id === PID) { w.remove(); out.removed++; return; }
        out.placed.push(id);
    });
});
if (MODE === "add" && out.placed.indexOf(PID) < 0) {
    // the AIWS Retro bar, else a panel with a tray, else the first; before its readouts or tray
    var target = null;
    ps.forEach(function (p) { if (!target && p.widgets("org.opensuse.aiws.retro.status").length) target = p; });
    ps.forEach(function (p) { if (!target && p.widgets("org.kde.plasma.systemtray").length) target = p; });
    if (!target && ps.length) target = ps[0];
    if (target) {
        var w = target.addWidget(APPLET);
        if (w && w.type) {
            w.currentConfigGroup = ["General"];
            w.writeConfig("pluginId", PID);
            w.writeConfig("label", LABEL);
            w.reloadConfig();
            var end = target.widgets("org.opensuse.aiws.retro.status")[0] || target.widgets("org.kde.plasma.systemtray")[0];
            if (end && end.index >= 0) w.index = end.index;
            out.added++;
            out.placed.push(PID);
        }
    }
}
print(JSON.stringify(out));
"""


def _items(mode: str, pid: str = "", label: str = "") -> dict | None:
    return _plasma_eval(ITEMS_JS % {"applet": json.dumps(APPLET), "pid": json.dumps(pid),
                                    "label": json.dumps(label), "mode": json.dumps(mode)})


def placed() -> list[str] | None:
    """The plugins with an item on a Plasma bar (None: no Plasma running)."""
    r = _items("list")
    return None if r is None else list(r.get("placed") or [])


def put_on_bar(pid: str) -> bool:
    m = installed().get(pid)
    if not m or not is_widget(m) or not _kde_session():
        return False
    label = str((m.get("barWidget") or {}).get("displayName") or m.get("name") or pid)
    r = _items("add", pid, label)
    return bool(r and pid in (r.get("placed") or []))


def take_off_bar(pid: str) -> int:
    r = _items("remove", pid) if _kde_session() else None
    return int((r or {}).get("removed") or 0)


# ---------------------------------------------------------------- install, turn on, remove

class PluginError(Exception):
    pass


def _git(*args: str, cwd: Path | None = None, timeout: float = 300) -> subprocess.CompletedProcess:
    if not shutil.which("git"):
        raise PluginError("git is missing (sudo zypper in git-core)")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          timeout=timeout, check=False)


def validate(d: Path) -> dict:
    """The plugin's manifest, checked as Omarchy checks it (omarchy-plugin-validate)."""
    m = _read(d / "manifest.json", {})
    if not m:
        raise PluginError("no manifest.json at the top of the repository: not an Omarchy plugin")
    pid = str(m.get("id") or "")
    if not ID_RE.match(pid) or ".." in pid:
        raise PluginError(f"invalid plugin id {pid!r}")
    if pid.startswith("omarchy."):
        raise PluginError(f"{pid}: the omarchy.* ids are Omarchy's own")
    if m.get("schemaVersion") != 1:
        raise PluginError(f"{pid}: manifest schemaVersion {m.get('schemaVersion')!r} (Omarchy reads 1)")
    kinds = m.get("kinds")
    if not isinstance(kinds, list) or not kinds:
        raise PluginError(f"{pid}: the manifest names no kinds")
    for kind, rel in (m.get("entryPoints") or {}).items():
        f = (d / str(rel)).resolve()
        if not str(f).startswith(str(d.resolve()) + os.sep) or not f.is_file():
            raise PluginError(f"{pid}: entry point {kind} ({rel}) is missing")
    tool = OMARCHY / "bin" / "omarchy-plugin-validate"
    if tool.exists() and shutil.which("jq"):
        r = subprocess.run([str(tool), str(d)], env=_env(), capture_output=True, text=True, timeout=30, check=False)
        if r.returncode != 0:
            raise PluginError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip()
                              else f"{pid}: omarchy-plugin-validate failed")
    return m


def add(url: str, *, enable: bool = True) -> dict:
    """Clone an Omarchy plugin into ~/.config/omarchy/plugins/<id>/ (and turn it on)."""
    url = url.strip()
    if not URL_RE.match(url):
        raise PluginError(f"not an https git URL: {url}")
    PLUGINS.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".aiws-add-", dir=PLUGINS))
    try:
        r = _git("clone", "--quiet", "--", url, str(stage / "repo"))
        if r.returncode != 0:
            last = (r.stderr or "").strip().splitlines()
            raise PluginError("git clone failed: " + (last[-1][:300] if last else "?"))
        m = validate(stage / "repo")
        dest = PLUGINS / str(m["id"])
        if dest.exists():
            raise PluginError(f"{m['id']} is installed already (update it instead)")
        os.replace(stage / "repo", dest)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    m = dict(m, _dir=str(dest))
    if enable:
        turn_on(str(m["id"]))
    return m


def turn_on(pid: str, *, bar: bool = True) -> None:
    m = installed().get(pid)
    if not m:
        raise PluginError(f"{pid} is not installed")
    cfg = plasma_config()
    if _set_enabled(cfg, m, True, "left"):
        _write(PLASMA_JSON, cfg)
    hc = hypr_config()
    if _set_enabled(hc, m, True, default_section(m)):
        _write(HYPR_JSON, hc)
    if bar and is_widget(m):
        put_on_bar(pid)
    _refresh_host()


def turn_off(pid: str) -> None:
    m = installed().get(pid) or {"id": pid, "kinds": []}
    cfg = plasma_config()
    if _set_enabled(cfg, m, False, "left"):
        _write(PLASMA_JSON, cfg)
    if HYPR_JSON.exists():
        hc = hypr_config()
        if _set_enabled(hc, m, False, "left"):
            _write(HYPR_JSON, hc)
    take_off_bar(pid)
    _forget_slots(pid)
    _refresh_host()


def _forget_slots(pid: str) -> None:
    f = runtime_dir() / "omarchy-slots.json"
    data = _read(f, {})
    changed = False
    for scr in list((data.get("slots") or {})):
        if pid in data["slots"][scr]:
            del data["slots"][scr][pid]
            changed = True
    for key in [k for k in (data.get("seen") or {}) if k.endswith("/" + pid)]:
        del data["seen"][key]
        changed = True
    if changed:
        _write(f, data)


def remove(pid: str) -> None:
    d = PLUGINS / pid
    if not ID_RE.match(pid) or not (d / "manifest.json").exists():
        raise PluginError(f"{pid} is not installed")
    turn_off(pid)
    shutil.rmtree(d)
    _refresh_host()


def update(pid: str | None = None) -> dict[str, str]:
    """Fast-forward installed plugins to their repository's newest commit: {id: what happened}."""
    out = {}
    for i, m in installed().items():
        if pid and i != pid:
            continue
        d = Path(m["_dir"])
        if not (d / ".git").exists():
            out[i] = "not a git checkout"
            continue
        r = _git("fetch", "--quiet", "origin", "HEAD", cwd=d)
        if r.returncode != 0:
            out[i] = "fetch failed"
            continue
        head = _git("rev-parse", "HEAD", cwd=d).stdout.strip()
        new = _git("rev-parse", "FETCH_HEAD", cwd=d).stdout.strip()
        if head == new:
            out[i] = "up to date"
            continue
        r = _git("merge", "--ff-only", "--quiet", "FETCH_HEAD", cwd=d)
        if r.returncode != 0:
            out[i] = "local changes: not updated"
            continue
        try:
            validate(d)
            out[i] = "updated"
        except PluginError as e:
            _git("reset", "--hard", "--quiet", head, cwd=d)
            out[i] = f"kept the old version ({e})"
    if any(v == "updated" for v in out.values()):
        _refresh_host()
    return out


# ---------------------------------------------------------------- the marketplace

CATALOG_FIELDS = ("id", "name", "description", "author", "version", "category", "tags", "kind", "status",
                  "repo", "verificationStatus", "installAvailable", "installCommand", "installNote", "license",
                  "stars", "repositoryUpdatedAt", "previewThumbnail", "previewImage", "addedAt")


def catalog(refresh: bool = False, *, timeout: float = 60) -> list[dict]:
    """Omarchy's plugin marketplace (plugins.omarchy.org), cached for 12 hours (slimmed)."""
    fresh = CACHE.exists() and time.time() - CACHE.stat().st_mtime < CATALOG_MAX_AGE
    if refresh or not fresh:
        try:
            req = urllib.request.Request(CATALOG_URL, headers={"User-Agent": "aiws-plugins"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read(64 << 20))
            items = [{k: p.get(k) for k in CATALOG_FIELDS} for p in data.get("plugins") or []
                     if isinstance(p, dict) and p.get("id")]
            _write(CACHE, {"fetched": time.time(), "plugins": items})
        except (OSError, ValueError) as e:
            if not CACHE.exists():
                raise PluginError(f"could not read the plugin marketplace: {e}") from e
    return list(_read(CACHE, {}).get("plugins") or [])


def install_url(p: dict) -> str | None:
    """The git URL to add, from a marketplace entry's install command."""
    m = re.search(r"omarchy plugin add\s+(https://\S+)", str(p.get("installCommand") or ""))
    url = m.group(1) if m else (str(p.get("repo") or "") or None)
    return url if url and URL_RE.match(url) else None


def install_extra(p: dict) -> list[str]:
    """What else an entry's install command does (packages, scripts): set up by hand."""
    cmd = str(p.get("installCommand") or "")
    parts = [s.strip() for s in re.split(r"&&|;", cmd) if s.strip()]
    return [s for s in parts if not s.startswith("omarchy plugin add")]


def plasma_note(p: dict) -> str:
    """How an entry fares on Plasma (AIWS Retro, Plasma) - from what it is."""
    kind = str(p.get("kind") or "")
    tags = str(p.get("tags") or "").lower() + " " + str(p.get("description") or "").lower()
    if kind in ("Bar", "Suite"):
        return "Hyprland only: it replaces Omarchy's whole bar"
    if "hyprland" in tags or "workspace" in tags:
        return "made for Hyprland: parts may not work on Plasma"
    if kind in ("Overlay", "Panel"):
        return "opened by its own keys on Hyprland; on Plasma from Control Center > Plugins (Open)"
    return ""


# ---------------------------------------------------------------- status and CLI

def status() -> dict:
    inst = installed()
    on = set(enabled_ids())
    bar = placed()
    return {
        "installed": {i: {"name": m.get("name") or i, "version": m.get("version") or "",
                          "kinds": m.get("kinds") or [], "on": i in on,
                          "on_bar": None if bar is None else i in bar, "dir": m["_dir"]}
                      for i, m in inst.items()},
        "host": host_running(),
        "session_kde": _kde_session(),
    }


USAGE = """aiws plugins - Omarchy plugins on every AIWS desktop (Control Center > Plugins)

  aiws plugins                       what is installed, and on
  aiws plugins search [WORDS]        the marketplace (plugins.omarchy.org), by stars
  aiws plugins add URL|ID [--yes]    install from a git URL or a marketplace id, and turn on
  aiws plugins on|off ID             turn on / off (on Plasma: its item on the bar too;
                                     on ID --no-bar: not the item)
  aiws plugins bar ID                put an item for it on the Plasma bar again
  aiws plugins open ID               open a plugin's panel or overlay (on Plasma)
  aiws plugins update [ID]           update from their repositories
  aiws plugins remove ID             turn off and delete
  aiws plugins host                  (aiws-plugins.service) Omarchy's shell next to Plasma

Plugins run as your user, unsandboxed: read one before adding it."""


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else "list"
    args = argv[1:]
    try:
        if sub in ("list", "status"):
            st = status()
            if not st["installed"]:
                print("No Omarchy plugins installed. Find some: aiws plugins search")
            for i, s in st["installed"].items():
                flags = ["on" if s["on"] else "off"]
                if s["on_bar"] is not None and "bar-widget" in s["kinds"]:
                    flags.append("on the bar" if s["on_bar"] else "no bar item (aiws plugins bar " + i + ")")
                print(f"  {s['name']:<24} {i:<34} {s['version']:<10} {', '.join(flags)}")
            if st["session_kde"]:
                print(f"Omarchy's shell for them: {'running' if st['host'] else 'not running'} ({UNIT})")
            return 0
        if sub == "host":
            return host()
        if sub == "search":
            words = [w.lower() for w in args]
            items = [p for p in catalog() if all(w in (str(p.get("name")) + " " + str(p.get("id")) + " "
                                                       + str(p.get("description")) + " " + str(p.get("tags"))).lower()
                                                 for w in words)]
            items.sort(key=lambda p: -int(p.get("stars") or 0))
            for p in items[:30]:
                mark = "✓" if p.get("verificationStatus") == "verified" else " "
                print(f"{mark} {int(p.get('stars') or 0):>5}★  {str(p.get('name'))[:26]:<26} {p.get('id')}")
            print(f"{len(items)} found (✓ verified by the marketplace). Add one: aiws plugins add ID")
            return 0
        if sub == "add" and args:
            target = args[0]
            url = target
            if not target.startswith("https://"):
                p = next((p for p in catalog() if p.get("id") == target), None)
                url = install_url(p) if p else None
                if not url:
                    print(f"aiws plugins: {target} is not in the marketplace (give its git URL)", file=sys.stderr)
                    return 1
                for step in install_extra(p):
                    print(f"note: its install also runs `{step}` - set that up by hand")
            if "--yes" not in args:
                print(f"{url}\nA plugin runs inside Omarchy's shell as your user, unsandboxed. Read it first.")
                if input("Add it? [y/N] ").strip().lower() not in ("y", "yes"):
                    return 1
            m = add(url)
            print(f"added {m.get('name') or m['id']} ({m['id']}) and turned it on")
            return 0
        if sub in ("on", "off", "bar", "remove", "open") and args:
            pid = args[0]
            if sub == "on":
                turn_on(pid, bar="--no-bar" not in args)     # --no-bar: from a bar item itself
            elif sub == "off":
                turn_off(pid)
            elif sub == "bar":
                if not put_on_bar(pid):
                    print(f"aiws plugins: no bar item for {pid} (not a bar widget, or no Plasma bar)", file=sys.stderr)
                    return 1
            elif sub == "open":
                if ipc("shell", "toggle", pid, "{}") is None:
                    print("aiws plugins: Omarchy's shell for the plugins is not running", file=sys.stderr)
                    return 1
            else:
                remove(pid)
            print(f"{pid}: {sub}")
            return 0
        if sub == "update":
            for i, what in update(args[0] if args else None).items():
                print(f"  {i}: {what}")
            return 0
    except PluginError as e:
        print(f"aiws plugins: {e}", file=sys.stderr)
        return 1
    print(USAGE)
    return 0 if sub in ("-h", "--help", "help") else 2
