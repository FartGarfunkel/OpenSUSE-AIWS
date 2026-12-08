# Roadmap

## Milestone 1: the AIWS layer on Tumbleweed (this release, 2.0.0)

- [x] `aiws` CLI: status, agents, models, update, security, settings, desktop, setup
- [x] Agent catalog (15 agents, npm names checked against the registry), install/update/remove,
      default agent, unattended mode, short shell aliases
- [x] Shared `~/.agents/AGENTS.md` linked into every agent (existing rules merged, not lost)
- [x] `aiws` agent skill, so agents know how to run this OS
- [x] Model catalog: 80+ Ollama tags checked against registry.ollama.ai, real sizes, fit for
      RAM/CPU/GPU, uncensored section (toggle), Strata packs, Hugging Face GGUF search
- [x] Ollama from the Tumbleweed repo, set up on first use, local-only by default
- [x] zypp commit plugin: zypper/YaST/Discover transactions update agents, Strata and models
- [x] Daily agent-update timer and update notifications
- [x] Passwordless mode, switchable per user (sudo, polkit, autologin, lock screen, no-`sudo` shell)
- [x] Password mode asks for the user's own password (never root's)
- [x] Desktop adapters: KDE, GNOME, Hyprland, Sway, XFCE hotkeys and launchers
- [x] Monitor TUI, model manager TUI, Control Center GUI
- [x] RPM spec + pattern + Agama product, ISO description from upstream Agama

## Milestone 2: the desktop and the Omarchy features (done in this release)

- [x] AIWS Workstation desk on virtual desktop 1 (keep-alive, reset), Omarchy keys on Plasma,
      drop-down console (Yakuake), auto-tiling as an option, AIWS Hyprland session
- [x] Plasma panel widget (agents panel) + AI Performance toggle; Waybar module on Hyprland
- [x] Agent usage meters from the agents' local logs (today, 5 h, 7 days)
- [x] Crash capture -> "Diagnose with AI" notification (AIWS Core watches systemd-coredump)
- [x] Dictation (whisper.cpp, offline) and text extraction / "Ask AI about this" (Tesseract)
- [x] Glass (frosted Breeze Dark, default), theme for terminals, btop, VS Code, Zed, GTK via Plasma
- [x] AIWS Core: memory guard, self-healing, automatic rollback, AI Performance mode
- [x] Passwordless by default incl. KDE Wallet and the installer (no password needed)
- [x] Control Center pages for AI Hands, Apps, Health; Dolphin "Ask AI"; welcome tour (opt-in);
      home backups (opt-in)

## Milestone 3: publish

- [ ] Signed AIWS package repository so installed systems update AIWS itself (`aiws update`)
- [ ] OBS project `home:FartGarfunkel:AIWS`: automatic rebuilds against each Tumbleweed snapshot
- [ ] GitHub Actions: lint, unit tests
- [ ] Release notes and screenshots

## Later

- [ ] Multiple accounts per agent (`aiws agent account add/use`); plan limits in the usage meters
- [ ] Share local models on a tailnet (Tailscale is in the TW repos)
- [ ] Agent sandboxing profiles (bubblewrap / distrobox) for unattended agents
- [ ] Local semantic search over your files (Ollama embeddings) in KRunner
