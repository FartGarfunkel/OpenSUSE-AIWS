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

- Published on the afternoon of December 9: GitHub `main` (everything below), the signed
  package repository at release 161 (`iso/publish-repo.sh`, from `e77d5ae`), and the
  installer ISO `OpenSUSE-AIWS-2.0.0-Tumbleweed-20261205-x86_64.iso` (built on this PC
  with `iso/remaster-dvd.sh` from the DVD on the USB stick's AIWS-WORK partition; boot to
  YaST checked in QEMU; offline install dry runs for KDE and GNOME) as GitHub release
  `v2.0.0-161`, in parts (it replaces `v2.0.0-159` from earlier that day). The CRT effect on
  the ISO is 1.2.0, built on this PC (KWin 6.8.3); `aiws-retro-effect` rebuilds it when
  KWin differs, and `aiws update` when AIWS ships a newer effect version - so bump
  `Version:` in `packaging/kwin6-effect-aiws-retro.spec` (and CMakeLists) with every shader
  change. The USB stick (Kingston DataTraveler) holds the `v2.0.0-161` installer (read
  back byte-exact) and an AIWS-WORK partition with this project, the build cache, the DVD and
  the key (`iso/write-stick.sh ISO /dev/sdX --work`). The repository is at release 164 since
  (`a6211ba`: desktop windows without an agent's variables; write-stick caps the stick's
  dirty pages); a new ISO is only needed for changes that must be there at first boot. `omarchy-folio` in the repo is the build from before
  its portal fix (rebuild in the VM: `vm/build-omarchy-apps.sh folio`).
- Real hardware: Ryzen 5 7600, RX 6950 XT, 46 GiB, two monitors (3440x1440@240 + 1920x1080).
- The CRT effect is built on this PC in a rootless podman container `aiws-kwin-build`
  (Tumbleweed with kwin6-devel matching the host; never dev packages on the host), and
  tuned live without logging out: a dev build under another plugin name
  (`-DAIWS_RETRO_PLUGIN=aiws_retro_devN`), kwinrc `ShaderDir`, `DebugMask` (7: what the
  tube is given, for captures); `preview/paper_model.py` and `preview/picture_mask.py`
  render the model offline from such captures (docs/RETRO.md).
- Colour: the phosphor tube - one curve for every pixel (whites and greys the phosphor, a
  colour as much of its own as it has, in proportion to its chroma). Per-pixel or per-area
  "grey or colour?" decisions made green patches on faces and photos; a picture-finder
  that took pictures whole lost the phosphor in them. The owner wants phosphor whites
  everywhere and no patches: keep it a single curve.
- Control Center: Picture (brightness, contrast, gamma), every slider applies as it moves
  (only the tube re-reads its numbers), a Taskbar card (position, size, hiding, colours,
  stripe, desktops, launcher icons). Bar readouts and task buttons have tooltips (task
  buttons a live window preview); the launcher's favourites can be dragged into order.
- Desk: locked in place on desktop 1, re-placed when the taskbar moves; AIWS menu and
  `aiws desk place|reset|fresh`. Screensaver on every screen, held off while a video plays.
- zypp plugin: one agents update per burst, no PAM session; `aiws doctor` groups errors;
  Kvantum draws every piece itself (no blue fallbacks).

## Next

1. On the new desktop: check AIWS Retro and Plasma on real hardware (GPU effect speed,
   real NVIDIA/AMD drivers, multiple monitors, HDR), Steam and games, Discord, LibreOffice.
2. Fix what shows up, run the tests, rebuild the ISO, and publish (push + repo) once the
   owner says the build is good.
3. Re-test krita, inkscape, kdenlive, steam, zen and alpaca launches with longer waits
   (an earlier smoke test timed out on a slow VM).
4. Open on the desktop: the owner to confirm the bar's tooltips and the launcher's drag
   (AIWS Hands could not drive them: its ydotool pointer moves do not land on this
   two-monitor setup, and the launcher closes when Hands acts - worth fixing in Hands);
   `/boot/efi/loader/random-seed` is world-readable (mount options); `python313-linkify-it-py`
   is missing (the AI chat needs it); OpenCode 2 is offered (stay on 1.x or upgrade);
   tests leave temp folders in `/tmp`; the old single `aiws-screensaver` KWin rule can go.

## December 14, 2026: release 170 (local) and the Kosmos OS plan

- **Plan:** the OS becomes **Kosmos OS**, its own distribution on openSUSE (not a skin):
  `docs/KOSMOS-ROADMAP.md` (phases 0-7, working list, effort) and `docs/KOSMOS-REBRAND.md`
  (name, identity). **Parked** until the owner's Kosmos engine work allows it (plan usage);
  start with phase 0 (tested snapshots, test gates), then the phase 1 spike (Omarchy plugins
  inside plasmashell, no overlay).
- **Release 170, built and installed on this PC only (not published):** screensaver on every
  screen (KWin placing script) with its own settings card and `aiws screensaver`; the bar's
  plugin host in session.slice with 4x CPU/IO weight; AIWS Core GpuGuard (stops a program that
  hangs the GPU twice in 15 min). Commit bbe48ab.
- **zypper locks** on the aiws packages keep 170 from being downgraded to the public 169 by
  `aiws update`. Remove them when 170+ is published:
  `sudo zypper removelock 'aiws*' patterns-aiws pattern:aiws`.
- Cause of the Dec 13 black screens: the Kosmos engine hung the RX 6950 XT 18 times (agents
  relaunching it); the last GPU reset failed. Not Plasma.
- Known failing tests (before 170 too): test_aiws_shell (kitty session file), test_wave.

## December 17, 2026: release 180, every model in the Models list

- **Live model lists** (`models.library()`, `models.hf_catalog()`, cached a day in `~/.cache/aiws/`):
  every ollama.com/library tag (sizes from the size chips, or the real `:latest` size from its tags
  page; cloud-only models skipped) plus Hugging Face GGUFs (most downloaded / trending / liked, and
  the quantizers unsloth, bartowski, ISTA-DASLab, peasantsmith (Maya), ggml-org, lmstudio-community)
  with the real size of each quant, up to 6 quants per repo. About 2,400 rows, filed under the
  catalog's own headings by type (`_live_section`); "Show uncensored" hides the live uncensored ones.
  Off switches: `models.live_library`, `models.live_hf`.
- **Hugging Face notes:** HF rate-limits bursts (429): refresh reuses unchanged repos, 6 requests at a
  time, retries in 10 min after a partial refresh. Quants that share a last shard (DeepSeek-V4.1 ISTA:
  the ~111 GB Engram shard `-00006-of-00006`) get it added; incomplete uploads are not offered.
- **Direct downloads** (`models.is_direct`): split / foldered HF GGUFs and the 6 Strata packs
  (`STRATA_PACKS`, Strata's pinned revisions, SHA256SUMS checked) go into `models.gguf_dir` without
  Ollama, resumable, free space checked; Strata packs are then `strata models import`ed if Strata is
  installed. Control Center → Models has a **Model folder** picker (warns on NTFS/exFAT).
- **Models table:** every column drag-to-resize, widths remembered (QSettings `models/columns`),
  right-click header to fit / reset. Was ResizeToContents (slow with 2,400 rows).
- Releases 176-179 were local builds of this work; 180 is the published one.
- **Next:** reformat the SN770 (nvme1n1, NTFS: too slow for streaming through ntfs-3g) as ext4/XFS
  once its move to the 4 TB (`~/sn770-move.sh`, log `~/sn770-move.log`) is done and checked; then a
  "Run" for downloaded big MoE GGUFs (Tumbleweed `llamacpp`, experts streamed from the NVMe; later
  tandem.cpp / Project Maya), measured on the RX 6950 XT. Research: Inkling 2 Mini (Strata SQ-15) is
  the best model that fits the GPU; DeepSeek-V4.1-Flash-1017 / GLM-5.3-Flash are the best big ones.
- **Fixed: a full test run broke the real Retro desktop** (why the picture sliders "stopped working
  again"). aiws.paths reads the XDG folders at the first aiws import, and 15 of 22 test modules
  imported aiws without redirecting them, so in `unittest discover` test_retro deleted and rewrote
  `~/.local/state/aiws/retro/{active,profiles.json}` (marker "plasma": `_effect_live` stopped writing
  the effect keys) and the fontconfig / GTK files. Now `tests/aiws_test_env.py` (one temp XDG root,
  imported first by every module) keeps the suite off the real files (checked by fingerprinting
  them around a full run); the 4 test_retro "known failures" were this bug and pass now (5 left:
  kitty, wave). Repaired here: marker back to "retro", the test's fake `retro_user` override
  dropped (the live config had no overrides). The saved plain-Plasma profile is the test's (AIWS
  defaults: AIWSGlass, Noto Sans, Breeze): /home has no snapshots, the original is gone.
- **Found:** the Kosmos editor ignores SIGTERM (an agent's leftover `--editor` ran 20 h at 130 % CPU);
  AIWS Core's crash notifications (`notify-send -A`) wait forever when dismissed (4 were stuck);
  plasmashell averages ~44 % of a core.
