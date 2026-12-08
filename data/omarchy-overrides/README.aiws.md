# Omarchy pieces in AIWS (/usr/lib/aiws/omarchy)

`packaging/omarchy-tree.sh` unpacks them from the Omarchy release pinned in
`packaging/omarchy.lock` (MIT License, (c) David Heinemeier Hansson: `LICENSE.omarchy`),
unchanged, then lays this directory over them. Package: aiws-omarchy. Everything runs
through `aiws-omarchy`, which sets `OMARCHY_PATH` to this tree and puts its `bin/` first
on `PATH`.

What AIWS uses:

* `default/games/`, `default/agents/skills/omarchy-make-game/`: Game Vibes (the "Game
  Vibes" menu entry: `aiws-omarchy omarchy-games-vibes-launch`).
* `shell/`, `config/`, `default/`, `themes/`, `bin/`: Omarchy's shell (Quickshell: bar,
  menu, dock, notifications), on the AIWS Hyprland desktop when you switch it on.
  `default/hypr` is left out (AIWS has its own Hyprland config, ported from it).

AIWS's replacements (this directory's `bin/`), for commands that only work on Arch or
inside Omarchy: `omarchy-launch-webapp` (a Chromium-based browser's app window),
`omarchy-default-agent` (the AIWS default agent), `omarchy-agent-account-home`,
`omarchy-models` (the omarchy-local-ai package), `omarchy-models-warmup`.
Colours come from `~/.local/state/omarchy/current/theme/colors.toml`, which AIWS writes
from its own theme (`aiws theme`).
