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

Local models are served by Ollama at `http://127.0.0.1:11434`, which is OpenAI-compatible
under `/v1`. Its service is `ollama.service` (system), and AIWS overrides it in
`/etc/systemd/system/ollama.service.d/50-aiws.conf`. Strata (the GPU engine) is the
upstream `strata` command. Don't rename or wrap it.

## Desktop-specific config

| Desktop | Where things live | Reload |
|---|---|---|
| KDE Plasma | `kwriteconfig6 --file <rc> --group <g> --key <k> <v>`; shortcuts in `~/.config/kglobalshortcutsrc` | log out/in for shortcuts; `qdbus6 org.kde.KWin /KWin reconfigure` for KWin |
| GNOME | `gsettings` / `dconf` | immediate |
| Hyprland | `~/.config/hypr/hyprland.conf`; AIWS binds in `~/.config/hypr/aiws.conf` | `hyprctl reload` |
| Sway (openSUSEway) | `~/.config/sway/config`, AIWS binds in `~/.config/sway/config.d/50-aiws.conf` | `swaymsg reload` |
| XFCE | `xfconf-query -c <channel>` | immediate |

## Troubleshooting checklist

- Logs: `journalctl -b -p warning`, `journalctl --user -b`, `coredumpctl list`.
- Failed update: read `~/.local/state/aiws/update.log` and the zypper output, and try
  `sudo zypper dup` interactively to resolve conflicts.
- Ollama: `systemctl status ollama`, `journalctl -u ollama -b`.
- Hardware: `aiws hw`, `inxi -Fz` (if installed), `lspci -k`, `sensors`.
