"""Omarchy's own apps on AIWS (packaging/omarchy-apps: Files, Media Viewer, Plain, ...).

On the AIWS Hyprland desktop they are the defaults, as on Omarchy: folders open in Files
(Folio), pictures and videos in Media Viewer (Omaview), Markdown in Omawrite. That goes in
~/.config/hyprland-mimeapps.list, which only a Hyprland session reads (the XDG rule for
desktop-specific defaults), so Plasma keeps Dolphin, Gwenview and the rest. The file is
AIWS's while it starts with MARK; one you write yourself is left alone.
Their colours follow the AIWS theme (theme.apply_omarchy_apps).
"""
from __future__ import annotations

import os
from pathlib import Path

from . import paths

MARK = "# AIWS: Omarchy's apps are the defaults on the Hyprland desktop (from data/hypr/hyprland-mimeapps.list)"
# a git checkout: data/hypr; installed: aiws-hyprland puts the Hyprland files in /usr/share/aiws/hypr
TEMPLATES = (paths.DATA / "hypr" / "hyprland-mimeapps.list", Path("/usr/share/aiws/hypr/hyprland-mimeapps.list"))


def template() -> Path | None:
    return next((t for t in TEMPLATES if t.is_file()), None)
APP_DIRS = ("/usr/share/applications", "/usr/local/share/applications")


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or paths.USER_HOME / ".config")


def installed(desktop_id: str, dirs: tuple[str, ...] = APP_DIRS) -> bool:
    return any(Path(d, desktop_id).is_file() for d in dirs)


def hyprland_defaults(dirs: tuple[str, ...] = APP_DIRS) -> list[str]:
    """Write (or refresh) ~/.config/hyprland-mimeapps.list for the Omarchy apps that are
    installed. Idempotent, cheap: runs at every login."""
    target = _config_home() / "hyprland-mimeapps.list"
    try:
        current = target.read_text(encoding="utf-8")
    except OSError:
        current = None
    if current is not None and not current.startswith(MARK):
        return []                                   # the user's own
    tpl = template()
    if tpl is None:
        return []                                   # no AIWS Hyprland desktop here
    entries = []
    for line in tpl.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            app = line.split("=", 1)[1].strip()
            if installed(app, dirs):
                entries.append(line.strip())
    if not entries:
        if current is not None:
            target.unlink(missing_ok=True)          # the apps are gone: back to the usual defaults
            return ["Hyprland default apps: back to the desktop's own"]
        return []
    body = MARK + "\n[Default Applications]\n" + "\n".join(entries) + "\n"
    if body == current:
        return []
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body, encoding="utf-8")
    apps = sorted({e.split("=", 1)[1].removesuffix(".desktop") for e in entries})
    return [f"Hyprland default apps: {', '.join(apps)}"]
