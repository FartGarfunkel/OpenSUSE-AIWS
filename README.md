# OpenSUSE AIWS

**openSUSE Tumbleweed with a built-in AI workstation.** It installs from a bootable USB
with the normal Tumbleweed installer (Agama), and you pick any desktop: KDE Plasma,
GNOME, Hyprland, Sway, XFCE or LXQt. Every choice gets the same AI layer, built natively
into that desktop.

The AI features come from [Omarchy](https://github.com/omacom/omarchy) (MIT) and are
rebuilt for openSUSE: no Arch, no pacman, and no lock-in to one desktop.

## What you get

| Feature | How |
|---|---|
| **Every major coding agent, one command away** | `aiws agent install claude` (or codex, opencode, grok, gemini, copilot, qwen, crush, amp, pi, kilo, kimi, auggie, cursor-agent, freebuff) |
| **Default agent on a hotkey** | `Meta+Ctrl+Shift+A` opens it in a terminal. In a shell, `a` = default agent, `c` = OpenCode, `cx` = Claude Code, `cy` = Codex, `cg` = Gemini |
| **One set of rules for all agents** | `~/.agents/AGENTS.md` is linked into every agent's global-rules file. The `aiws` skill teaches agents how this OS works (zypper, snapper, desktop configs) |
| **Unattended agents** | Agents launch in their no-prompt mode (switchable in Control Center) |
| **Local models matched to your PC** | `aiws models list` shows 80+ verified models with ● fits / ◐ slow / ● too big for *your* RAM, CPU and GPU. `aiws models ui` is a full download manager |
| **Ollama + GGUF + Strata** | Ollama from the Tumbleweed repo serves GGUF on CPU, CUDA and ROCm. Strata packs are offered when the GPU can run them. Search and pull any Hugging Face GGUF |
| **Agents on local models** | `aiws agent local` opens OpenCode, Claude Code or Codex on a local model |
| **AI that can use your desktop** | AIWS Hands, an MCP server registered with every agent: screenshots, OCR, windows, any app's accessibility tree, keyboard/mouse, your real browser (Zen, Vivaldi…), commands and root. A visible "AI is using your desktop" notice, a `Meta+Ctrl+Esc` kill switch and an audit log are always on. See [docs/HANDS.md](docs/HANDS.md) |
| **AI-aware monitor** | `aiws monitor` (`Meta+Shift+T`): CPU, GPU, RAM, disk, network, temps and processes, plus loaded models and running agents, with smooth history graphs |
| **Control Center** | `aiws control` (`Meta+Ctrl+X`): every setting in one place (agents, models, live graphs, updates, account mode, hotkeys) |
| **AIWS Workstation desk** | Virtual desktop 1 *is* the workstation: a Desktop Shell (shell, STRATA local-inference and AIWS CORE panels) and CPU / GPU / MEM monitors built into the desktop, always beneath your apps, never in the taskbar, back by itself if closed; `aiws desk reset` or the AIWS panel if anything looks off. Desktops 2-4 are a normal desktop (KDE Plasma) |
| **Glass (on by default)** | Your Breeze Dark look in frosted glass: see-through windows with the desktop blurred behind them, glass title bars, menus and taskbar; terminals, the desk and the agent TUIs (Claude Code, OpenCode, Grok) show it too, with crisp text; fullscreen games and video and media apps stay solid. Update-safe: the blur effect is rebuilt automatically when Tumbleweed updates KWin. `aiws theme glass on/off` |
| **Ask AI about anything on screen** | `Meta+Shift+A`: select an area, read its text, ask about it (local vision model or your agent). `Meta+Shift+O`: copy the text from an area. Dolphin: right-click > Ask AI > Summarize / Explain / Open in my agent |
| **Dictation, offline** | `Meta+Shift+D`: press, speak, press again, and the words are typed where the cursor is (whisper.cpp, nothing leaves the PC) |
| **AIWS Core: self-healing** | Memory guard, safe service restarts, disk clean-up, automatic snapper rollback after two failed boots, and a "Diagnose with AI" button on every crash. **AI Performance mode** (taskbar speedometer, `aiws perf on/off`) puts everything at full speed for local AI and back |
| **Agent usage** | Tokens (and cost where known) per agent, today and in the last 5 hours, in the AIWS panel and `aiws agent usage`, read from the agents' own local logs |
| **Backups (off by default)** | `aiws backup on /path`: daily, incremental home-folder backups (restic) to another disk; Control Center > Health |
| **Updates ride along with zypper** | Any `zypper dup` / YaST / Discover transaction also updates the agents, Strata and (optionally) models (once per burst of installs, at most every 6 hours). `aiws update` does everything at once. A daily timer catches agent releases between Tumbleweed snapshots |
| **No passwords (default, switchable)** | Passwordless mode: install without a password, no login, lock-screen, sudo, admin-dialog or KDE Wallet prompts, and `zypper`/`systemctl`/`snapper` work without typing `sudo`. Switch it off any time in Control Center (it helps you set a password first): sudo then asks for **your own** password, never root's |
| **Default apps, one managed set** | Vivaldi (default browser), Zen, Zed, VS Code, Claude Desktop (beta), Grok Bot and Grok Build, Blender, Godot, Krita, GIMP, Inkscape, Kdenlive, OBS, Audacity, Wave Terminal, ArtCraft Launcher, Alpaca, Blockbench, Discover, Myrlyn, YaST Software, Flathub, Gear Lever, Podman, Distrobox. Open-source apps come on the ISO; vendor apps install from the vendor's signed repo on first boot. `aiws apps list`. See [docs/APPS.md](docs/APPS.md) |
| **Safe by default** | Btrfs + snapper snapshots before every package change. Boot an older snapshot from the boot menu if anything breaks |
| **AIWS Hyprland session** | Whatever desktop you install, the login screen also offers **AIWS Hyprland**: Omarchy's Hyprland desktop (Super-key bindings, waybar, mako, hyprlock) on Tumbleweed packages, with the AIWS hotkeys, the Desk on workspace 1, Geeko colours and an agent/models/passwordless waybar module. Your desktop stays the default. See [docs/HYPRLAND.md](docs/HYPRLAND.md) |
| **AIWS Retro** | A second desktop next to openSUSE Plasma: an 80s/90s phosphor workstation (green, amber or any colour) with its own bar, launcher, window frames, login, lock and boot screens and a CRT. Every app and every icon matches it, including apps installed later; colours on screen from pure phosphor to soft e-paper colour. Switch in the Control Center or with `aiws retro on`. See [docs/RETRO.md](docs/RETRO.md) |
| **Omarchy plugins, on every desktop** | Omarchy's plugin marketplace (plugins.omarchy.org) in the Control Center: OmaStats, AI Usage (your Claude plan's weekly and 5-hour limits on the bar), Solfa and thousands more. On AIWS Retro and Plasma each plugin widget is an item on your bar you can move anywhere; on Hyprland they live in Omarchy's bar. See [docs/PLUGINS.md](docs/PLUGINS.md) |
| **Omarchy, the rest of it** | Omarchy 4.x's own apps, built for openSUSE: **Files** (Folio), Media Viewer, Plain, Omawrite, Signed, Hype, Omacalc, Omacut, Monologue, Omasnap, plus Fantasi and Flowtunes with Omarchy's local-model engine. Omarchy's **24 colour themes** (`aiws theme pick`, Super+Ctrl+Shift+Space) for both desktops and those apps. On AIWS Hyprland: **floating workspaces** (Super+L: windows with minimize/maximize/close title bars, dragged with the mouse), Omarchy's **screensaver**, **Game Vibes**, and optionally **Omarchy's own shell** (its bar, menu, dock and notifications; Control Center > Desktop). Plasma keeps its own default apps |
| **Desktops in one compact row** | The Plasma taskbar shows the four desktops as small boxes, dots or numbers (Omarchy-style) instead of the big pager; right-click > Configure, or the Control Center |
| **Several monitors** | Plasma: the taskbar and the desk stay on your main monitor (the one with the panel; `kwriteconfig6 --file kwinrc --group Script-aiws-desk --key output DP-1` picks another), the other screens are free space with your wallpaper, and desktops 2-4 show icons on every screen. AIWS Hyprland: a bar on every monitor, the desk on workspace 1 |
| **AIWS Shell: kitty + fish with Wave's best ideas** | fish is the default shell. **Alt+A** asks AI about the line or fixes the last failed command, **Alt+Shift+A** turns English into a command. In kitty: **Ctrl+Shift+A** AI chat split, **Ctrl+Shift+Y** view any path on screen, **Ctrl+Shift+E / O / D** split side by side / under / close, **Ctrl+Shift+W** workspaces, **Ctrl+Shift+S** SSH connections. `aiws ai`, `aiws view`, `aiws ws`, `aiws ssh`. See [docs/SHELL.md](docs/SHELL.md) |
| **Wave Terminal, wired in** | Inside Wave, AIWS's shell features use `wsh`: the last command's output for Alt+A and the AI chat, `aiws view`/`aiws edit` open Wave's own preview and editor blocks. Wave AI gets a mode for each local Ollama model, and Wave's terminals take the AIWS colours (`aiws` theme) unless you picked another. In Wave, Alt+Shift+A is Wave AI's own key |

## Install

**New machine:** download the installer from the
[latest release](https://github.com/FartGarfunkel/OpenSUSE-AIWS/releases/latest) (split into parts
for GitHub's file limit), put it on a USB stick, boot it, pick your desktop and install:

```bash
cat OpenSUSE-AIWS-*.iso.part-* > OpenSUSE-AIWS.iso
sha256sum -c OpenSUSE-AIWS-*.iso.sha256 --ignore-missing   # or compare by hand
sudo dd if=OpenSUSE-AIWS.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

On first boot the user is passwordless with automatic login (policy: `/etc/aiws/firstboot.conf`).
Installed systems stay current with `sudo zypper dup` (or `aiws update`): AIWS updates come from
its signed repository, https://fartgarfunkel.github.io/OpenSUSE-AIWS/repo/tumbleweed/.

**Existing Tumbleweed:**

```bash
git clone https://github.com/FartGarfunkel/OpenSUSE-AIWS.git
cd OpenSUSE-AIWS
sudo ./install.sh                  # the last password you'll type
# sudo ./install.sh --keep-passwords   to keep classic password prompts
```

## Everyday commands

```bash
aiws                     # status: hardware, account, agents, models
aiws update              # Tumbleweed + Flatpak + agents + Strata (+ models)
aiws agent list          # all agents, installed versions, ★ default
aiws agent default claude
aiws apps list           # default apps: installed, selected, source
aiws apps install lmstudio
aiws plugins search usage  # Omarchy plugins: search | add ID | on | off | update
aiws plugins add akitaonrails.ai-usagebar
aiws models list         # catalog with fit for this PC
aiws models pull qwen3:4b
aiws models search qwen3 coder gguf    # Hugging Face
aiws monitor             # system + AI monitor
aiws control             # Control Center
aiws security password on|off
aiws ai "why did that fail?"   # or: aiws ai fix · aiws ai cmd "find big files"
aiws view README.md       # also images, PDFs, folders, URLs (kitty split)
aiws ws save work         # kitty workspaces: save | open | list
aiws ssh                  # pick a host, opens in a kitty tab
```

## How it fits together

```
openSUSE Tumbleweed (unchanged: kernel, desktop, zypper, snapper)
└── aiws (RPM, noarch)
    ├── /usr/bin/aiws ─────────── Python CLI (src/aiws)
    ├── aiws-tui ──────────────── Textual monitor + model manager
    ├── aiws-control-center ───── PySide6 settings app
    ├── aiws-hyprland ─────────── "AIWS Hyprland" login session (Omarchy's Hyprland, ported)
    ├── aiws-omarchy ──────────── Omarchy's shell, Game Vibes, its scripts (pinned release, AIWS stand-ins)
    ├── aiws-omarchy-apps ─────── Omarchy's apps (omarchy-* RPMs built from omacom/*, packaging/omarchy-apps)
    ├── /usr/libexec/aiws/aiws-privileged ── the ONLY root code, a whitelist of actions
    ├── /usr/lib/zypp/plugins/commit/aiws ── zypper/YaST/Discover hook → agent updates
    ├── systemd user timers ───── daily agent updates, update notifications
    └── patterns-aiws ─────────── pattern pulled in by the installer for every desktop
```

* `data/catalog/agents.json` lists agents and how each installs, updates and links rules.
* `data/catalog/models.json` lists models (every Ollama tag verified against the registry, real sizes).
* `packaging/` has the RPM spec, OBS service and Agama product file. See [packaging/README.md](packaging/README.md).
* `iso/` turns upstream Agama's live ISO into the AIWS installer. See [iso/README.md](iso/README.md).

## Credits

AI agent features inspired by [Omarchy](https://github.com/omacom/omarchy) by DHH and
contributors (MIT). The AIWS Hyprland session's configs (Hyprland key bindings, look and
window rules, waybar, mako, hyprlock, hypridle) are adapted from Omarchy, MIT License,
Copyright (c) David Heinemeier Hansson; the notice is kept in
[data/hypr/LICENSE.omarchy](data/hypr/LICENSE.omarchy). Omarchy's shell, Game Vibes and
colour themes, and its apps (github.com/omacom: Folio, Omaview, Plain, Omawrite, Signed, Hype,
Omacalc, Omacut, Monologue, Omasnap, Fantasi, Flowtunes, omarchy-local-ai, and the screensaver by
Tobi Lütke) are shipped as their authors published them, MIT License, with AIWS's stand-ins
for Arch-only commands kept apart in data/omarchy-overrides. Built on [openSUSE Tumbleweed](https://get.opensuse.org/tumbleweed/)
and its [Agama](https://github.com/agama-project/agama) installer. Local inference by
[Ollama](https://ollama.com) and [Strata](https://github.com/Niko1221/Strata).

MIT licensed.
