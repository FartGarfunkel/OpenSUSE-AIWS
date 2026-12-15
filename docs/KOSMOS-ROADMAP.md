# Kosmos OS roadmap: from AIWS layer to its own distribution

Draft, December 14, 2026. Goal, in the owner's words: a proper Linux distribution of its
own, based on openSUSE, not a skin. Native Plasma shell with no overlays, very
customizable, Omarchy plugins kept, the Control Center grown into the one Settings app.
Naming and art: `KOSMOS-REBRAND.md`.

Ground rules that stay:
- Passwordless by default. No sudo prompts ever; setting a password (`aiws security password
  set`) brings classic sudo back. "Permissions" in Kosmos are about **agents**, not people.
- A layer on Tumbleweed: no forks of KDE, the kernel or openSUSE packages.
- Updates never break the system; every release is tested in the VM first.
- Never freeze the host: no VM/ISO builds while the engine is using the GPU heavily.

## Where it stands (release 170)

- ~39,000 lines: the `aiws` command, Control Center (PySide6, ~5,000 lines), AIWS Core,
  Hands, Retro shell package + CRT effect, Plasma widgets, Omarchy integration, ISO tooling.
- Skin-like parts to replace: Omarchy's plugin strip drawn *over* the Plasma panel
  (separate Quickshell process), the screensaver as kitty windows placed by a KWin script,
  two settings apps (Control Center + KDE System Settings), raw Tumbleweed passed through.

## Phases and working list

Sizes are in **sessions**: one focused agent session like the December 14 one (a few hours,
several tasks, building and testing). Measured from the logs: that session cost 0.09 billion
tokens, about 0.5 % of a Claude Ultra week; count 0.5-1 % per session.

### Phase 0: release channel and test gates (2-3 sessions) - first
- [ ] **Kosmos snapshots:** point installed PCs at a pinned Tumbleweed snapshot
      (`download.opensuse.org/history/<date>/`) instead of the moving repo; `aiws update` moves
      to the next snapshot only after it passed the VM tests. One version number for the whole
      system (Kosmos 26.12).
- [ ] VM test run per release: two monitors, heavy CPU load (bar must answer), GPU guard,
      screensaver, Retro and Plasma login, screenshots kept per release.
- [ ] Fix the two failing tests (kitty session file, Wave) so a red test means something.
- [ ] Release notes generated from the commits.
- [ ] **No package locks anywhere.** Today the catalog apps installed from their GitHub releases
      (the Craft suite, Wave) are locked by `lock_local_apps` in `aiws-privileged`, because their
      names are on Tumbleweed's weakremover list and `zypper dup` deletes installed packages
      with such names that no repository carries. Locks also stop them updating normally.
      Fix: carry them in the Kosmos package repo like ai-usagebar and the Omarchy apps already
      are (upstream release pinned by version + sha256, verified, re-signed, published), with an
      automatic job that picks up new upstream releases, verifies them and publishes after the
      VM tests. Check each app's licence allows redistribution (Wave: Apache-2.0; the ArtCraft
      apps: to check); an app that may not be redistributed moves to Flatpak instead. Then
      remove `lock_local_apps`/`unlock_local_apps` and the existing locks with a migration.
      Rule from here on: everything updates through a repository; no locks, no temporary pins.

### Phase 1: one native Kosmos shell on Plasma (6-9 sessions)
- [ ] **Spike first (1 session):** can Omarchy plugins (QML written for Quickshell) run
      *inside* plasmashell? Try importing Quickshell's QML modules in a plasmoid, plus a
      small compatibility shim for what plugins use (processes, files, timers, the plugin
      API). Decision:
      - works → a native "Kosmos Plugins" plasmoid; `aiws-plugins.service` and the overlay go;
      - doesn't → a stable plugin API of our own that wraps Omarchy plugins (widget QML
        loaded by our plasmoid, the plugin's service part in a small helper) - still no overlay.
- [ ] Merge Modern and Retro into **one shell package with styles** (Modern, Retro, more later):
      same bar, launcher, task list, tray, desk; the style decides fonts, colours, CRT.
- [ ] Screensaver as a native full-screen layer (a Plasma/KWin component), not terminals.
- [ ] Notifications, OSDs and the lock screen styled per shell style.
- [ ] Everything movable/configurable from Plasma's own edit mode, no hidden places.

### Phase 2: Kosmos Settings (8-12 sessions) - biggest piece
- [ ] **Decide the technology (part of the first session):** recommended a new QML/Kirigami
      Settings app, because it can host KDE's own settings modules (display, sound, network,
      Bluetooth, power, users, keyboard...) *inside* it, so every setting is covered from day
      one; the Control Center's pages are ported into it one by one. (Staying on PySide6 means
      rebuilding each KDE page by hand.)
- [ ] Sections: Look (style, theme, wallpaper, fonts), Shell (bar, plugins, launcher, desk),
      Screensaver & power, AI (models, Wave, dictation, look), Agents (phase 3), Gaming,
      System (updates/snapshots, Core, security/password, backups), About.
- [ ] Search across every setting; `kosmos://` links so agents and notifications can open a page.
- [ ] KDE System Settings hidden from menus (still reachable under Advanced).

### Phase 3: agents as part of the OS (4-6 sessions)
- [ ] **Agent manager:** every running agent (Claude Code, OpenCode, ...), its project, what
      it is doing, CPU/RAM/GPU, pause/stop, its log. In Settings and on the bar.
- [ ] Each agent session in its own systemd slice: CPU/RAM caps and a lower priority than the
      desktop; optional "builds on the spare iGPU" for engine test runs.
- [ ] **Agent permissions** (not sudo): may control the desktop (Hands), may change the
      system, may use the GPU, which folders, how long unattended. Hands' log as a readable
      history.
- [ ] Automatic snapshot before an agent changes the system; GPU guard events shown per agent.

### Phase 4: identity (3-4 sessions)
- [ ] Logo set from the planet (16 px to splash, plus a phosphor line version).
- [ ] Plymouth boot splash, boot menu title, SDDM/lock, Plasma splash: one design from power-on
      to desktop.
- [ ] `/etc/os-release` VARIANT=Kosmos OS (ID stays opensuse-tumbleweed), About page.
- [ ] Wallpapers (space set), a sound family (boot, login, notifications).
- [ ] Welcome / first run: name, style, profile, AI, agents in five screens.

### Phase 5: deep customization (3-5 sessions)
- [ ] **Profiles:** Work, Retro, Gaming, Focus, Night - shell style + notifications + performance
      mode + agent limits switched together; a key and a bar item to switch.
- [ ] **One setup file** (`~/.config/kosmos/setup.toml`): export, import, back up, move your
      whole Kosmos to another PC; agents can edit it.
- [ ] Theme format covering boot, login, shell, apps, terminals in one package.

### Phase 6: the game-dev workstation (after the engine settles)
- [ ] Kosmos Hub: engine, projects, builds, crash reports, the agents on them.
- [ ] Engine-rendered live wallpaper / screensaver (a turning planet).

### Phase 7: publish as Kosmos OS (2-3 sessions)
- [ ] Package migration (`Provides/Obsoletes`), `kosmos` command with `aiws` kept as alias,
      new repo URL with the old one still served, renamed ISO and GitHub repository.
- [ ] Remove the local zypper locks on aiws packages (`sudo zypper removelock 'aiws*'
      patterns-aiws pattern:aiws`) once release 170+ is in the public repo.

## Total and pacing

About **30-45 sessions** for phases 0-5 and 7: roughly **15-40 % of one Ultra week in total**
(measured, December 14: the engine and game work used ~21.8 billion tokens, about 120 % of a
week, in 5 days). Plan usage is not the limit; testing and the owner's feedback are:
about **2-4 weeks** of calendar time. Order: 0 → 1 (spike first) → 2 → 3 → 4 → 5
→ 7, with 4 movable earlier if a visible change is wanted sooner.
