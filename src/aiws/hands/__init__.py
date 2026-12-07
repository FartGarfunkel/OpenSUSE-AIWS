"""AIWS Hands: an MCP server that lets the user's AI agents see and use the desktop.

`aiws hands serve` is started over stdio by each agent (Claude Code, OpenCode,
Codex, Gemini, Grok, ...; see register.py). The tools live in server.py; the
modules behind them are small and independent:

  guard.py     settings gates, kill switch, audit log, "AI is in control" indicator
  screen.py    screenshots (Spectacle / grim) and OCR (tesseract)
  windows.py   window list and window actions (KWin script over D-Bus, hyprctl)
  ui.py        the AT-SPI accessibility tree: read it, click/set elements
  inputs.py    keyboard, mouse (ydotool) and clipboard (wl-clipboard)
  browser.py   real page access: Chrome DevTools Protocol and WebDriver BiDi
  system.py    commands (optionally as root), files, aiws passthrough
  register.py  writes the MCP entry into every installed agent's config

Only guard.py is imported by the rest of AIWS (status.py), so it must stay
stdlib-only and cheap.
"""
