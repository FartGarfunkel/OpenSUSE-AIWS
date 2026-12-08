---
name: aiws
description: How to inspect, change, fix or extend an OpenSUSE AIWS machine (openSUSE Tumbleweed with the AIWS AI layer). Use whenever the user asks to change system settings, install or update software, fix the desktop, set hotkeys, manage local AI models or agents, or troubleshoot this computer.
---

# OpenSUSE AIWS

The OS is **openSUSE Tumbleweed** (rolling release) with the **AIWS** layer on top. The
user picked their desktop at install time: check `echo $XDG_CURRENT_DESKTOP` or run
`aiws desktop`. Never assume KDE.

## Ground rules

1. **Snapshot first.** Root is btrfs with snapper. Before changing anything under /etc,
   bootloader, kernel or packages, run `sudo snapper create -d "agent: <what>"`. zypper
   already snapshots before and after each transaction. Roll back with
   `sudo snapper rollback <n>` and a reboot, or pick an older snapshot in the boot menu.
2. **Packages:** `zypper se <term>`, `sudo zypper in <pkg>`, `sudo zypper rm <pkg>`.
   Upgrade the whole system with `aiws update` (it runs `zypper dup`; never use `zypper up`
   on Tumbleweed). Extra repos: prefer official OBS repos or `opi <name>`, and say so
   when you add one. Flatpak is available for desktop apps.
3. **sudo:** in passwordless mode (`aiws security status`), `sudo` never prompts. Don't
   try to work around a prompt if one appears: tell the user.
4. Per-user config goes in `~/.config`. System config goes in `/etc` (vendor defaults
   live in `/usr/etc` and must not be edited).

## The aiws command

| Task | Command |
|---|---|
| Overview of machine, agents, models | `aiws status` |
| Update everything (Tumbleweed, Flatpak, agents, Strata, models) | `aiws update` |
| Coding agents | `aiws agent list / install <id> / default <id> / update` |
| Default apps (Vivaldi, VS Code, Claude Desktop, Zed, Blender, stores, ...) | `aiws apps list / status / install <id> / remove <id> / update` (log: `/var/log/aiws-apps.log`) |
| Shared rules for all agents | `~/.agents/AGENTS.md` (`aiws agent instructions --edit`) |
| Local models | `aiws models list / pull <tag> / rm <tag> / run <tag> / ps / stop` |
| Model that fits this PC best | `aiws models best` |
| Open an agent on a local model | `aiws agent local [model] [opencode|claude|codex]` |
| Passwordless mode | `aiws security password off` (passwordless) / `on` (classic) |
| Settings | `aiws settings list / get <key> / set <key> <value>` (file: `~/.config/aiws/settings.json`) |
| Re-register desktop hotkeys | `aiws desktop hotkeys` |
| GUI settings | `aiws control` (Control Center) |
| Monitor | `aiws monitor` |
| Health report / diagnose a problem or one crash | `aiws doctor` / `aiws doctor --agent` / `aiws doctor --crash <pid>` |
| AIWS Core (memory guard, self-healing, auto-rollback) | `aiws core status / events` (state: `/var/lib/aiws/core/`) |
| AI Performance mode (full speed for local AI, and back) | `aiws perf on / off / status` |
| Desk (Desktop Shell + monitors, the desktop of virtual desktop 1) | `aiws desk start / stop / reset / on / off` |
| Look: Glass (frosted Breeze Dark, on by default), wallpaper, theme | `aiws theme glass on / off`, `aiws theme apply [targets]` |
| Colour theme (AIWS Geeko + Omarchy's 24, both desktops, terminals, Omarchy's apps, Wave) | `aiws theme list / set <name> / pick` |
| Plasma: Omarchy style (tiling, top bar, hidden taskbar), the desktops row | `aiws desktop style omarchy / opensuse`, `aiws desktop topbar on / off`, `aiws desktop desktops boxes / dots / numbers / pager` |
| AIWS Hyprland: workspace layout, minimized windows, bar/dock, screensaver | `aiws-hypr layout [next / tiling / floating / scrolling / default <mode>]`, `aiws-hypr minimized`, `aiws-hypr shell omarchy / waybar`, `aiws-hypr screensaver [toggle]` |
| Omarchy's pieces (its shell, Game Vibes, scripts) with their environment | `aiws-omarchy <command>` (tree: `/usr/lib/aiws/omarchy`) |
| Omarchy's apps (Files, Media Viewer, Plain, Omawrite, Signed, Hype, Omacalc, Omacut, Monologue, Omasnap) | packages `omarchy-*`; on Hyprland they are the defaults (`~/.config/hyprland-mimeapps.list`), Plasma keeps its own |
| Omarchy keys on Plasma | `aiws keys` (list), `aiws keys apply` |
| Ask AI about a screen area / copy its text (OCR) | `aiws look` (Meta+Shift+A) / `aiws look --ocr` (Meta+Shift+O) |
| Summarize / explain files (Dolphin: right-click > Ask AI) | `aiws files summarize|explain|agent <file>...` |
| Dictation, offline (whisper.cpp) | `aiws dictate` (Meta+Shift+D: press, speak, press again) |
| Quick AI answers in the terminal | `aiws ai "question"`, `aiws ai --file f "summarize"`, `aiws ai fix` |
| AI desktop control (Hands, MCP) | `aiws hands status / stop / resume / setup / log` (kill switch Meta+Ctrl+Escape) |
| Agent token usage | `aiws agent usage` |
| Home backups (off by default) | `aiws backup on <folder> / off / now / status / list / restore` |
| Passwordless KDE wallet | `aiws wallet status / ensure` |
| Set a password (accounts installed without one) | `aiws security password set` |
| Welcome tour | `aiws welcome` |

Root-level work goes through one audited helper, `/usr/libexec/aiws/aiws-privileged`
(run with `sudo -n` in passwordless mode). Never edit `/etc/sudoers.d/50-aiws-nopass` or
`/etc/polkit-1/rules.d/40-aiws-nopass.rules` by hand; `aiws security` manages them.
System services: `aiws-core` (Core), `aiws-better-blur` (keeps the Glass blur effect
matched to KWin after updates; log `/var/log/aiws-better-blur.log`), `aiws-firstboot`,
`aiws-apps-firstboot`. User services: `aiws-core-notify` (notifications + desk keep-alive),
`aiws-wallet`, `aiws-backup.timer`, `aiws-agents-update.timer`, `aiws-update-check.timer`.

Local models are served by Ollama at `http://127.0.0.1:11434`, which is OpenAI-compatible
under `/v1`. Its service is `ollama.service` (system), and AIWS overrides it in
`/etc/systemd/system/ollama.service.d/50-aiws.conf`. Strata (the GPU engine) is the
upstream `strata` command. Don't rename or wrap it.

## Desktop-specific config

| Desktop | Where things live | Reload |
|---|---|---|
| KDE Plasma | `kwriteconfig6 --file <rc> --group <g> --key <k> <v>`; shortcuts in `~/.config/kglobalshortcutsrc` | log out/in for shortcuts; `qdbus6 org.kde.KWin /KWin reconfigure` for KWin |
| GNOME | `gsettings` / `dconf` | immediate |
| AIWS Hyprland | `~/.config/hypr/hyprland.lua` (Lua) loads `/usr/share/aiws/hypr/default/*.lua`; yours: `~/.config/hypr/aiws/*.lua`; Omarchy's shell: `~/.config/omarchy/shell.json` | `hyprctl reload` (`hyprctl configerrors`) |
| Hyprland (plain session) | `~/.config/hypr/hyprland.conf`; AIWS binds in `~/.config/hypr/aiws.conf` | `hyprctl reload` |
| Sway (openSUSEway) | `~/.config/sway/config`, AIWS binds in `~/.config/sway/config.d/50-aiws.conf` | `swaymsg reload` |
| XFCE | `xfconf-query -c <channel>` | immediate |

## Troubleshooting checklist

- Logs: `journalctl -b -p warning`, `journalctl --user -b`, `coredumpctl list`.
- Failed update: read `~/.local/state/aiws/update.log` and the zypper output, and try
  `sudo zypper dup` interactively to resolve conflicts.
- Ollama: `systemctl status ollama`, `journalctl -u ollama -b`.
- Hardware: `aiws hw`, `inxi -Fz` (if installed), `lspci -k`, `sensors`.
