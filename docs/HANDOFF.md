# Handoff: where OpenSUSE AIWS stands (December 9, 2026)

Read this first if you are an AI assistant (Claude or another agent) picking up the work
on the owner's new AIWS desktop. It says what AIWS is, what was decided and why, how to
build and test, and what is next. The full conversation that led here may sit next to
this file as an export; this document is the short version.

## What AIWS is

**OpenSUSE AIWS** (AI Workstation) is openSUSE Tumbleweed with KDE Plasma, made into an
offline-installable daily driver for AI work and gaming: local models (Ollama), agent CLIs
(Claude Code, OpenCode, Grok, Copilot, ...), the AIWS Control Center (`aiws control`), the
desk (a pinned shell + live monitors on desktop 1), AIWS Core (system health, snapshots,
rollback), KDE Connect (phone), gaming (Steam, Proton), an Omarchy-style Hyprland session
next to Plasma, and **AIWS Retro**, a second desktop: an 80s/90s phosphor workstation.

The owner's standing requirements:
- The official Tumbleweed DVD and its YaST installer, installable fully offline from USB;
  KDE Plasma is the default; nothing ever prompts during install or use.
- Updates never break the system; `aiws update` keeps everything current.
- Never freeze the host: no ISO builds while the VM runs, no development packages on
  the host, everything heavy niced/capped; say what is happening, no long silent waits.
- Publishing (GitHub push + signed RPM repo on GitHub Pages) is approved after a build
  is tested; always report exactly what was published.
- Ask before anything destructive or outward-facing that wasn't explicitly requested.

## AIWS Retro (the most recent work)

`docs/RETRO.md` is the user guide. Design decisions, in the owner's words where it matters:
- A desktop of its own (like Plasma Mobile is), not a filter: session `aiws-retro.desktop`
  → `startaiws-retro` → Plasma with the shell package `org.opensuse.aiws.retro`.
  Switching Plasma ↔ Retro logs out and back in.
- Look: one phosphor tint (green default, amber, white, any RGB), dark panels with
  highlighted bars, the IBM VGA font for chrome, IBM Plex Mono for text, square 1 px
  frames, the 80s colour stripe (lock screen, login, Control Center titles, the bar).
- **The Control Center's retro look is the reference** the owner wants system-wide
  (dark phosphor cards, VGA headings with glow and the stripe). No beige.
- **Every app and every icon must match**, including anything installed later:
  - the CRT KWin effect (`packaging/kwin-aiws-retro`, package `kwin6-effect-aiws-retro`)
    draws each app's *interface* in the phosphor and its *pictures* (photos, video, web
    images, artwork) in the "Colours on screen" mode (default: blend of phosphor and
    muted 80s colour, with a strength slider). Pictures are found per frame by colour
    texture (a 1/8-size mask: `shaders/mask.frag`, clean-up in `morph.frag`, a time
    hold in `hold.frag`). In browsers every coloured element on a page is content.
    Light backgrounds in apps turn dark (e-paper). The bar is always pure phosphor.
    AIWS's own windows, terminals, games and anything fullscreen keep the colour mode.
  - icons: hand-drawn line icons for well-known apps (`retro_art.APP_ICONS`/`APP_MATCH`),
    clean outline drawings for every other app (`retro_icons.py`), redrawn when apps are
    installed (`aiws-retro-icons.path`); apps whose tray icon is a picture get a stand-in
    tray entry with their drawn icon (`retro_tray.py`, `aiws-retro-tray.service`).
  - browsers: uBlock Origin, Adblock Plus and Dark Reader in every browser on both desktops
    (`system/browser-policies`); Firefox-family menus styled by a userChrome block.
- The lock screen and login (WELCOME BACK!) screens are approved as they are now.
- Desk panes have no `_ □ X` (a KWin rule; `aiws-desk-logout.service` closes them at
  logout so logging out is never held up).
- Screensaver: matrix rain over the blurred screen after 3 minutes (`screensaver.py`,
  hypridle), covering everything including the bar.
- Open polish ideas: the owner may want brightest whites toned down on white web pages
  without Dark Reader; keep checking real apps (Steam, Discord, LibreOffice, games).

## Repository map

- `src/aiws/` the `aiws` command and its modules (`cli.py` entry; `retro*.py`, `theme.py`,
  `glass.py`, `desk.py`, `screensaver.py`, `gui/control_center.py`, ...)
- `data/` Plasma widgets (`data/plasma/plasmoids`), the retro shell/login/splash
  (`data/retro`), KWin scripts, Hyprland config, branding
- `system/` systemd units, presets, polkit, the privileged helper, browser policies
- `packaging/aiws.spec` the RPMs (aiws, aiws-retro, aiws-gaming, patterns, ...);
  `packaging/kwin6-effect-aiws-retro.spec` the CRT effect (built against the KWin it runs
  with; `aiws-retro-effect` rebuilds it after KWin updates)
- `iso/` `remaster-dvd.sh` (the installer ISO from the official DVD), `write-stick.sh`
  (USB, with `--work` the AIWS-WORK partition), `publish-repo.sh` (the signed repo)
- `vm/` `try-iso.sh` (boot an ISO or the dev disk in QEMU, screen in the browser), ssh
  key, images; `tests/` (`bash` loop over `tests/test_*.py`, all must pass)

## How the work was done

- Dev VM: `AIWS_VM_DISK=vm/images/aiws-fresh5.qcow2 vm/try-iso.sh <iso>` (boots the
  installed disk), ssh `-p 2223 gamer@127.0.0.1` with `vm/ssh/id_ed25519`. The VM user
  `gamer` is passwordless through the group `aiws-nopass` (never remove it: it breaks
  sudo). Files were copied into the VM's `/usr/lib/aiws/src` etc. by a small deploy
  script, and session commands were run with the plasmashell environment.
- The CRT effect is built inside the VM (`~/rb`, rpmbuild, `--define "aiws_release N"`),
  then the RPM is kept in `~/.cache/aiws-build/extra-rpms/` for the ISO. A new effect
  build only loads at the next login (KWin keeps a loaded plugin).
- Screenshots: QEMU monitor `screendump` via `vm/run-iso/monitor.sock`.
- Input into the VM's greeters: `ydotool` with `YDOTOOL_SOCKET=/run/aiws-hands/gamer/ydotool.sock`.
- Never use broad `pkill -f` patterns (a `c++` pattern once killed the whole VM session).

## State at handoff

- Published on December 9, 2026: GitHub `main` at `4dd24f0` (all of AIWS Retro), and the
  signed package repository at https://fartgarfunkel.github.io/OpenSUSE-AIWS/repo/tumbleweed/
  with release 141 (`aiws`, `aiws-retro`, ... 2.0.0-141). The CRT effect is not in the
  repo on purpose: each PC builds its own copy to match its KWin (`aiws-retro-effect`).
- The USB stick holds the installer ISO from `4dd24f0` (verified byte for byte) and the
  AIWS-WORK partition; installing from it and logging in with the stick plugged in
  restores this checkout, the build cache, the Tumbleweed DVD and the build signing key
  (`aiws work restore`). Run `git pull` there to pick up anything pushed after the stick.
- Signing key: `~/.local/share/aiws-build/gnupg` (key `3AB85C74D07653BA`); GitHub CLI
  account `FartGarfunkel`.
- The owner's laptop (the old dev machine) got its pending `zypper dup` on December 9.

## On the owner's desktop (December 9, later)

- Real hardware: Ryzen 5 7600, RX 6950 XT, 46 GiB, two monitors (3440x1440@240 + 1920x1080).
- The CRT effect is built on this PC in a rootless podman container `aiws-kwin-build`
  (Tumbleweed with kwin6-devel matching the host; never dev packages on the host), and
  tuned live without logging out: a dev build under another plugin name
  (`-DAIWS_RETRO_PLUGIN=aiws_retro_devN`), kwinrc `ShaderDir`, `DebugMask` (docs/RETRO.md).
- CRT 1.1.0: pictures drawn whole (region fill up to the page), every app's dark background
  in the Control Center's tint, colour modes reworked (blend keeps hues; muted is paper:
  e-paper / NXTPAPER), always-phosphor apps without pictures. OpenCode gets an `aiws-retro`
  theme in Retro. Terminals: Ctrl+Shift+E/O split, Ctrl+Shift+D closes (kitty), view moved
  to Ctrl+Shift+Y. Agents' bin folders on PATH from the first shell.

## Next

1. On the new desktop: check AIWS Retro and Plasma on real hardware (GPU effect speed,
   real NVIDIA/AMD drivers, multiple monitors, HDR), Steam and games, Discord, LibreOffice.
2. Fix what shows up, run the tests, rebuild the ISO, and publish (push + repo) once the
   owner says the build is good.
3. Re-test krita, inkscape, kdenlive, steam, zen and alpaca launches with longer waits
   (an earlier smoke test timed out on a slow VM).
