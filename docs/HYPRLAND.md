# AIWS Hyprland session

Every OpenSUSE AIWS install gets an extra login session, **AIWS Hyprland**, next to
the desktop you picked in the installer. The display manager's session menu then
offers e.g. *Plasma (Wayland)* and *AIWS Hyprland*. Plasma (or GNOME, Xfce, ...)
stays the default; Hyprland is something you choose at the login screen.

The session is [Omarchy](https://github.com/omacom/omarchy)'s Hyprland desktop
(its Super-key bindings, look, window rules, waybar, mako, hyprlock and hypridle),
ported from Arch to stock Tumbleweed packages and wired into AIWS.

## How it is built

| Piece | Where |
|---|---|
| Package | `aiws-hyprland` (subpackage in `packaging/aiws.spec`), required by `patterns-aiws` |
| Login session | `/usr/share/wayland-sessions/aiws-hyprland.desktop` → `start-aiws-hyprland` |
| Defaults (updated by zypper) | `/usr/share/aiws/hypr/default/*.lua` (from `data/hypr/default`) |
| Your copy (never overwritten) | `~/.config/hypr/aiws/` (from `data/hypr/user`, copied on first login) |
| Session helpers | `aiws-hypr` (replaces Omarchy's `omarchy-*` scripts) |
| uwsm plugin | `/usr/share/uwsm/plugins/start_aiws_hyprland.sh` |
| Omarchy licence | `/usr/share/aiws/hypr/LICENSE.omarchy` |

**Lua, not hyprlang.** Tumbleweed ships Hyprland 0.57.2, which reads only a Lua config
(`hyprland.lua`; the binary no longer links hyprlang, and a hyprlang `.conf` fails to
load). Omarchy 4.x moved to Lua at the same time, so the Hyprland part follows
Omarchy's current Lua layout (`hl.bind`, `hl.window_rule`, `hl.config`). The
window-rule syntax is the 0.53+ form (`match = { class = ... }`). Omarchy 4 replaced
waybar, walker, mako, hyprlock and hypridle with its own Quickshell shell, so those
configs come from **Omarchy v3.8.4**, the last release that had them. hyprlock 0.9.7
and hypridle 0.1.8 still use hyprlang `.conf`.

**Your config vs. the plain Hyprland session.** `start-aiws-hyprland` points Hyprland
at `~/.config/hypr/aiws/hyprland.lua` (`HYPRLAND_CONFIG`). A `~/.config/hypr/hyprland.lua`
you use for the stock *Hyprland* session is left alone. Waybar, mako, fuzzel, hypridle
and hyprlock are started with `-c`/`--config` pointing into `~/.config/hypr/aiws/` too.

```
~/.config/hypr/aiws/
  hyprland.lua                       entry (loads AIWS defaults, then your overrides)
  monitors.lua input.lua bindings.lua looknfeel.lua autostart.lua   your overrides
  hypridle.conf hyprlock.conf waybar/ mako/ fuzzel/                  your copies
  theme.lua *-colors.* waybar/colors.css mako/colors fuzzel/colors.ini   aiws theme apply
  hotkeys.lua                        aiws desktop hotkeys (from your settings)
  desk.lua                           aiws desk (desktop.desk, desktop.desk_ratio)
  wallpaper.png                      link to the AIWS wallpaper
```

**Start-up.** `start-aiws-hyprland` copies missing files, generates the colour and
hotkey files, then runs `uwsm start ... -- start-aiws-hyprland --uwsm` (a systemd-managed
session, as on Omarchy) which execs `Hyprland`. Without uwsm, or with
`~/.config/hypr/aiws/no-uwsm` present, it runs Hyprland's `start-hyprland` watchdog
instead. Hyprland's start hook runs `aiws-hypr session-start`: activation environment
(`uwsm finalize` / `dbus-update-activation-environment`), hyprpolkitagent, waybar, mako,
hypridle, swaybg with the AIWS wallpaper, cliphist, and outside uwsm (which runs XDG
autostart itself) `aiws setup --once` and the AIWS Desk. Log:
`~/.local/state/aiws/hyprland-session.log`.

**Why Plasma stays the default.** The package adds a session file only. It does not
touch `DEFAULT_WM` in `/etc/sysconfig/windowmanager` (which openSUSE's autologin uses),
the `default-*session.desktop` alternatives, or SDDM's `DefaultSession`
(`plasmawayland.desktop` on Tumbleweed KDE). Once you pick AIWS Hyprland, SDDM and GDM
remember it as your last session.

## AIWS integration

| | |
|---|---|
| **Hotkeys** | From your AIWS settings (`desktop.hotkey_*`, Control Center > Desktop), written to `hotkeys.lua` on first login and whenever the hotkeys are changed, from any desktop. Defaults (`data/settings-default.json`): `Super+Ctrl+Shift+A` default agent (`aiws agent --window`), ``Super+` `` agent console (`aiws console`), `Super+Shift+T` monitor (`aiws monitor --window`), `Super+Shift+L` local models (`aiws models ui --window`), `Super+Ctrl+X` Control Center (`aiws control`), `Super+Shift+A` / `+O` / `+D` ask AI about a screen area / copy its text / dictation, `Super+Ctrl+Escape` the AI kill switch (`aiws hands stop`). If `hotkeys.lua` is missing, `default/bindings/aiws.lua` binds the same defaults. An AIWS hotkey replaces any Omarchy binding on the same chord (`Super+Shift+T` was Omarchy's btop). |
| **AIWS Desk** | Workspace 1 uses the Lua layout `lua:aiws-desk`: the Desktop Shell (`aiws-desktop-shell`) on the left at `desktop.desk_ratio` of the width (fallback 0.68), and the HUD panels `aiws-hud-cpu` / `-gpu` / `-mem` stacked 26/24/50 % on the right (the legacy `aiws-hud` takes the whole column). This is the arrangement the KWin script makes on Plasma. The windows open there silently and tiled, whatever order they start in. `Super+Ctrl+D` brings the desk back. |
| **Colours** | AIWS Geeko palette (`data/theme/aiws-geeko.json`). `aiws theme apply` (or `aiws theme apply hyprland` from any desktop) regenerates the colour files for Hyprland borders, waybar, mako, fuzzel and hyprlock, and links the AIWS wallpaper. |
| **Waybar** | Omarchy's bar with workspaces, clock, cpu, memory, network, audio, power profile and battery, plus the **AIWS module** (`aiws desktop waybar`, every 10 s). It shows the default agent, the models Ollama has loaded (`/api/ps`) and a green **PASSWORDLESS** badge when you are in group `aiws-nopass`. Click: Control Center; right click: agent console; middle click: monitor. |
| **Passwordless mode** | `aiws-hypr lock` checks `aiws-nopass` on every call. When passwordless: hypridle dims after 2.5 min and turns the screens off at 5.5 min but **never locks**; suspend does not lock; the lock key only turns the screens off; the system menu says *Screen off*. With passwords on: dim, hyprlock at 5 min, screens off, lock before suspend. |

### Main keys (Omarchy's scheme)

| Keys | Action |
|---|---|
| `Super+Space` / `Super+Alt+Space` | apps (fuzzel) / AIWS menu |
| `Super+Return` | terminal (kitty, in the current terminal's directory) |
| `Super+Shift+B` / `Super+Shift+F` / `Super+Shift+N` | browser / file manager / editor (your desktop's defaults) |
| `Super+W` | close window |
| `Super+1..0`, `Super+Shift+1..0` | switch workspace / move window there |
| `Super+arrows`, `Super+Shift+arrows` | focus / swap windows |
| `Super+T` / `Super+F` / `Super+O` | float / fullscreen / pop out (float + pin) |
| `Super+J` / `Super+G` | toggle split / group |
| `Super+L` / `Super+Alt+L` | this workspace's layout: tiling → floating → scrolling (and back) |
| `Super+S` / `Super+M` / `Super+Shift+M` | scratchpad / minimise / bring a minimised window back |
| `Super+C` / `Super+V` / `Super+X` / `Super+A` / `Super+Ctrl+V` | universal copy / paste / cut / select all (Ctrl+Shift+C/V in terminals) / clipboard history |
| `Print` / `Shift+Print` / `Super+Print` | region screenshot (swappy) / whole screen / colour picker |
| `Super+Escape` / `Super+Ctrl+L` | system menu / lock |
| `Super+K` | every binding with its description |
| `Super+Ctrl+A` / `+B` / `+N` | audio / Bluetooth / network settings |
| `Super+Ctrl+I` | idle dimming/locking on or off |
| `Super+,` / `+Shift` / `+Ctrl` / `+Alt` / `+Shift+Alt` / `+Ctrl+Alt` | act on the last notification / dismiss all / pick an action / dismiss last / bring back the last / silence |

The keys follow Omarchy 4.6. Its agents panel on `Super+Ctrl+X` is the AIWS Control
Center, and its Quake console on ``Super+` `` (bound by key position, `code:49`, so it is
the key above Tab on every layout) is the AIWS agent console. Where AIWS has its own
tools, they take Omarchy's chord: `Super+Shift+A` / `+O` / `+D` (Omarchy: ChatGPT web app,
Obsidian, lazydocker) are Ask AI, OCR and dictation, and `Super+Shift+T` is the AIWS
monitor instead of btop.

## Package availability (Tumbleweed OSS, checked 2026-12-07)

Checked with `zypper -n --no-refresh info <pkg>` / `zypper se`.

| Omarchy uses | Tumbleweed | Used by AIWS |
|---|---|---|
| hyprland | 0.57.2 | ✔ |
| hyprland-qtutils | 0.1.5 | superseded by **hyprland-guiutils** 0.2.1 (Hyprland 0.57 checks for guiutils) |
| waybar | 0.16.0 | ✔ |
| mako | 1.11.0 | ✔ |
| swaybg / hyprpaper | 1.2.2 / 0.8.5 | swaybg ✔ |
| hyprlock | 0.9.7 | ✔ |
| hypridle | 0.1.8 | ✔ |
| hyprpicker | 0.4.8 | ✔ |
| hyprsunset | 0.4.0 | not used |
| xdg-desktop-portal-hyprland | 1.4.1 | ✔ (+ xdg-desktop-portal-gtk 1.15.3) |
| walker (+ elephant) | **missing** | **fuzzel** 1.15.0 (also exists: wofi 1.5.3, rofi 2.1.2) |
| wl-clipboard | 2.3.0 | ✔ |
| cliphist | 0.7.0 | ✔ |
| wl-clip-persist | **missing** | not needed (cliphist keeps history) |
| grim / slurp | 1.5.0 / 1.6.0 | ✔ |
| satty | **missing** | **swappy** 1.8.0 (hyprshot 1.3.0 also exists) |
| brightnessctl | 0.5.1 | ✔ |
| playerctl | 2.4.1 | ✔ |
| pamixer / wpctl | 1.6 / wireplumber 0.5.19 | wpctl (wireplumber) ✔ |
| swayosd | **missing** | mako progress notifications (`aiws-hypr volume/brightness`) |
| swaync | **missing** | mako |
| polkit-gnome / hyprpolkitagent / polkit-kde-agent-6 | 0.105 / 0.2.0 / 6.8.3 | **hyprpolkitagent** ✔ |
| nautilus / dolphin | 51.2 / 26.08.3 | whichever the desktop brought (`dolphin or nautilus or thunar or pcmanfm-qt or nemo`) |
| kitty | 0.51.1 | ✔ |
| uwsm | 0.27.3 | ✔ |
| JetBrainsMono Nerd Font | **missing** as one package | jetbrains-mono-fonts 2.304 + **nerdfonts-symbolsonly-fonts** 3.5.0 |
| blueberry / iwgtk | **missing** | blueman 2.4.6 (Suggests), bluetui 0.8.3; NetworkManager-connection-editor 1.36.0 (Recommends) |
| wiremix / pavucontrol | 0.11.0 / 6.2 | pavucontrol (Recommends), wiremix as fallback |
| xdg-terminal-exec | 20260729 | not needed (kitty) |
| gpu-screen-recorder / wf-recorder | 20260818 / 0.6.0 | not used (no screen recording binding yet) |
| Omarchy's own: omarchy-shell (Quickshell), omacalc, omaview, voxtype, 1password, ... | n/a | dropped; AIWS tools and `aiws-hypr` instead |

`aiws-hyprland` Requires: hyprland hyprland-guiutils xdg-desktop-portal-hyprland
xdg-desktop-portal-gtk uwsm waybar mako libnotify-tools fuzzel hyprlock hypridle
hyprpicker hyprpolkitagent swaybg wl-clipboard cliphist grim slurp swappy brightnessctl
playerctl wireplumber kitty jetbrains-mono-fonts nerdfonts-symbolsonly-fonts xdg-utils
xdg-user-dirs glib2-tools and a file manager. `iso/remaster-dvd.sh` adds the same list to
`EXTRA_PKGS`, and `iso/resolve_deps.py` resolves it against the 2026-12 DVD + OSS
metadata to 48 more packages on the medium (106 in total), with no new unresolved deps.

## Validation

* **Hyprland config:** Tumbleweed's `hyprland-0.57.2-1.2` and its libraries were
  extracted (not installed) and `Hyprland --verify-config` was run on the seeded
  `~/.config/hypr/aiws/hyprland.lua` plus the generated `theme.lua`, `desk.lua` and
  `hotkeys.lua`. Result: `config ok`. Planted errors in a required module and in a user
  file were reported, so the check covers the whole `require` chain. Dispatcher
  arguments are only checked when they run, so those were checked against the 0.57.2
  sources.
* **Desk layout:** the `lua:aiws-desk` recalculate function was unit-tested in Lua 5.5
  with a mock context that mirrors `LuaLayoutContext.cpp`.
* **hypridle:** the 0.1.8 binary parses `hypridle.conf` without errors (it reports
  config errors before it needs Wayland).
* **hyprlock:** it needs a Wayland display before it reads its config, so the keys
  were checked against the 0.9.7 binary and its shipped sample config.
* **Other configs:** waybar JSON parses strictly. Shell scripts pass `bash -n`, Python
  `py_compile`, Lua `luac -p`. The session wrapper was tested end to end in a throwaway
  HOME with stub Hyprland/uwsm, covering seeding, no-overwrite, colour/hotkey generation
  and all three launch paths. `aiws-hypr lock` was tested in both passwordless and
  password modes.
* **RPMs:** built with `rpmbuild -bb` (see packaging/README.md).

## Omarchy's own pieces

* **Apps** (`aiws-omarchy-apps`): Files, Media Viewer, Plain, Omawrite, Signed, Hype, Omacalc,
  Omacut, Monologue, Omasnap, built for openSUSE (`packaging/omarchy-apps/specgen.py`, built in the
  VM by `vm/build-omarchy-apps.sh`, Qt's public API only so Qt updates never break them). On this
  desktop they are the defaults (`~/.config/hyprland-mimeapps.list`): Super+Shift+F Files,
  Super+Shift+Q Omacalc, Super+Shift+W Omawrite, Print Omasnap, Super+Ctrl+Print copies the text
  in a region. Plasma keeps Dolphin, Gwenview and Kate. They follow the AIWS theme live
  (`~/.local/state/omarchy/current/theme/colors.toml`).
* **Themes**: AIWS Geeko plus Omarchy's 24 (`aiws theme list|set|pick`, Super+Ctrl+Shift+Space or
  Super+Ctrl+T); title bars, bar, borders, notifications, lock screen and the apps follow.
* **Floating workspaces** (Super+L), see Known limitations for what differs from Omarchy's.
* **Screensaver**: Omarchy's, with "openSUSE AIWS", after 2.5 minutes idle (`aiws-hypr screensaver
  toggle` for plain dimming instead; your own text in `~/.config/aiws/screensaver.txt`).
* **Game Vibes** (menu entry): Omarchy's games and studio, where your default agent (Claude Code,
  Codex or OpenCode) makes a game.
* **Omarchy's shell** (`aiws-omarchy`, Control Center > Desktop or `aiws-hypr shell omarchy`):
  Omarchy 4.x's own bar, menu (Super+Space), dock (with minimized windows) and notifications, on
  Tumbleweed's Quickshell build (`noctalia-qs`, which openSUSE rebuilds with Qt). AIWS keeps the
  idle/lock part (never a password prompt in passwordless mode), and falls back to Waybar if the
  shell does not start. Its menu's install, boot, kernel and snapshot entries use openSUSE's tools
  (zypper, snapper, the boot menu) through AIWS's stand-ins (`data/omarchy-overrides`).

## Known limitations

* Not yet run on real hardware or in a VM session. Runtime behaviour (uwsm hand-over,
  portals, waybar module rendering) is checked by tests and reading the source, not by
  logging in.
* No on-screen display for volume or brightness (swayosd isn't packaged), so mako
  progress notifications stand in. No emoji picker, screen recording, night light or
  Omarchy's theme/background menus.
* Floating workspaces (Omarchy 4.6, `Super+L`): every window floats with a title bar
  (minimise, tile, maximise, close; drag the bar to move, double-click to maximise),
  new windows open centred and stepped. The bars are Tumbleweed's stock hyprbars, not
  Omarchy's fork: no app icons or drawn button shapes, no resizing from the top edge.
  There is no dock: minimised windows show as a `− N` counter next to the workspaces
  (click it, or `Super+Shift+M`). Layouts are saved per workspace in
  `~/.local/state/aiws/workspace-layouts/`; `aiws-hypr layout default floating` makes
  every workspace float. Workspace 1 keeps the desk layout while the desk is enabled.
* Ollama models in the waybar module come from `aiws desktop waybar`, a Python call every
  10 s.

## Credits

The Hyprland configuration, key bindings, window rules, waybar, mako, hyprlock and
hypridle configs are adapted from [Omarchy](https://github.com/omacom/omarchy) by
David Heinemeier Hansson and contributors, MIT License. Its copyright notice is kept
in `data/hypr/LICENSE.omarchy` (installed as `/usr/share/aiws/hypr/LICENSE.omarchy`
and in the `aiws-hyprland` package's licence directory).
