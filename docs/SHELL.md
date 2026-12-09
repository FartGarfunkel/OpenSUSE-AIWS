# AIWS Shell: kitty + fish with Wave Terminal's best ideas

[Wave Terminal](https://docs.waveterm.dev) (Apache-2.0) puts AI, file previews, workspaces and
connections inside its own terminal. AIWS keeps **kitty** as the terminal and **fish** as the
shell and builds the same ideas into them, so they work in every kitty window and every fish
prompt. Wave itself can still be installed as a separate app.

| Wave | AIWS Shell | How |
|---|---|---|
| Wave AI panel (Cmd+Shift+A) | **Ctrl+Shift+A** in kitty: chat split on the right | `aiws ai chat` (Textual). Streams, keeps the chat (`~/.local/share/aiws/ai/chat.json`, Ctrl+K new), model picker (local Ollama models and agents), Ctrl+Y copies the last code block, `/copy N` any block. Seeded with the last command output of the window you came from |
| `wsh ai` | `aiws ai "question"` | Streams an answer. `--with-screen`, `--last-output`, `--file PATH`, stdin (`git diff \| aiws ai "review"`) |
| AI on a failed command | **Alt+A** (fish/bash) | Line empty: explains the last command (exit status + kitty's captured output) and puts the fix on the line. Line not empty: explains it. `aiws ai fix` does the same |
| — | **Alt+Shift+A** | English on the line becomes a command on the line. Nothing runs until you press Enter |
| `wsh view` / `wsh edit` | `aiws view PATH\|URL`, `aiws edit FILE`, **Ctrl+Shift+Y** (pick a path on screen) | New kitty split: images (`kitten icat`), Markdown and code (rich), folders (tree, Enter opens), PDFs (`pdftotext`), URLs in the browser (`--term`: w3m) |
| Workspaces | `aiws ws save\|open\|list\|rm`, **Ctrl+Shift+W** | kitty session files in `~/.local/share/aiws/workspaces/`, exact splits, cwds and programs. `open` switches to the workspace if it is already open (kitty `goto_session`). Autosaved every 5 minutes and when a shell exits (`autosave`) |
| Connections | `aiws ssh`, **Ctrl+Shift+S** | fzf (or Textual) picker over `~/.ssh/config` and recent hosts; opens `kitten ssh` in a new tab |
| Durable sessions | `aiws ssh --durable HOST` | Remote shell in tmux session `aiws`, re-attached on reconnect |
| Shell integration | fish is the default login shell | Completions for `aiws`, right prompt with the default agent and ● while a local model is loaded, abbreviations `a c cx cy cg up top-ai ai` |

## Settings (`aiws settings set KEY VALUE`)

| Key | Default | |
|---|---|---|
| `ai.backend` | `auto` | `local` (Ollama), `agent` (the default agent's print mode: `claude -p`, `opencode run`, `codex exec`, ...), `auto` = local when a model is installed |
| `ai.model` | `""` | Ollama model; empty = best model for this PC if installed, else any installed chat model |
| `ai.agent` | `""` | agent for `agent` mode; empty = the default agent |
| `shell.ws_autosave` | `true` | workspace autosave |
| `shell.ws_restore_commands` | `true` | re-run what a shell was running when restoring (never `rm`, `sudo`, `zypper`, pipelines, ...) |
| `shell.ssh_durable` | `false` | `--durable` for every `aiws ssh` |
| `shell.kitty_keys` | `true` | the kitty keys and remote control in the AIWS kitty file |

fish users can also set `aiws_prompt 0`, `aiws_keys 0`, `aiws_autosave 0` or `aiws_autosave_minutes N`
in `~/.config/fish/config.fish`. `aiws shell fish|bash` changes your login shell; `aiws shell` shows
what is set up.

## kitty remote control

`aiws theme apply terminals` writes the kitty file with `allow_remote_control socket-only` and
`listen_on unix:${XDG_RUNTIME_DIR}/kitty-{kitty_pid}`: only that socket is accepted (programs
can't drive kitty with escape codes, not even over SSH), and the socket sits in your private
runtime directory, which other local users can't open. An abstract `unix:@kitty-…` socket
would be reachable by every local user. Open a new kitty window after applying.

The AIWS keys replace kitty's defaults on those chords: Ctrl+Shift+W (close window: use
Alt+Escape or Ctrl+Shift+D), Ctrl+Shift+E (URL hints: a split side by side now, with
Ctrl+Shift+O one under, as in Konsole), Ctrl+Shift+O (pass selection), Ctrl+Shift+Y,
Ctrl+Shift+S (paste selection) and the Ctrl+Shift+A>… background-opacity sequences.

## Files

* `src/aiws/{ai,kitty,view,workspaces,connections,picker,shell}.py`, `src/aiws/tui/{chat,files}.py`
* `data/shell/aiws.fish` (→ `/usr/share/fish/vendor_conf.d/`), `data/shell/aiws.bash`
* `data/shell/completions/aiws.fish` (→ `/usr/share/fish/vendor_completions.d/`), generated:
  `PYTHONPATH=src python3 -m aiws shell completions > data/shell/completions/aiws.fish`
  (the RPM and install.sh generate it at build/install time)
* Tests: `tests/test_aiws_shell.py`
