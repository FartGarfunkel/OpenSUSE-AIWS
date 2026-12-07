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

## Milestone 2: publish

- [ ] OBS project `home:FartGarfunkel:AIWS`: packages build and the repo is signed
- [ ] First ISO build on OBS, tested in QEMU for each desktop choice
- [ ] GitHub Actions: lint, unit tests, `iso/make-product.py` against the latest Agama
- [ ] Release notes and screenshots

## Milestone 3: the Omarchy features still missing

- [ ] Drop-down agent console that toggles per desktop (Yakuake on KDE, special workspace on
      Hyprland, scratchpad on Sway, a Ghostty quick terminal elsewhere)
- [ ] Agent usage meters (session/weekly limits per subscription), like Omarchy's agents panel
- [ ] Multiple accounts per agent (`aiws agent account add/use`)
- [ ] Crash capture → "diagnose with your agent" notification (coredumpctl watcher)
- [ ] Tray / panel widget per desktop (Plasma applet, GNOME extension, Waybar module)
- [ ] Voice dictation and text extraction (whisper.cpp / Tesseract from the TW repos)
- [ ] Share local models on a tailnet (Tailscale is in the TW repos)
- [ ] AIWS theme set (Plasma colour scheme, GTK, terminal, btop) that matches the Control Center
