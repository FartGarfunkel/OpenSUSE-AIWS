# AIWS Hands: your AI can see and use the whole desktop

AIWS Hands is an MCP server (`aiws hands serve`, package `aiws-hands`). AIWS registers it with
every installed agent, so Claude Code, OpenCode (including local Ollama models), Codex, Gemini, Grok
and others can see the screen, read and operate any app, drive your real browser, and run commands,
as root when passwordless mode is on. This works in apps that have no AI of their own, such as Zen
or Vivaldi. You work alongside the agent; it doesn't replace you at the keyboard.

```bash
aiws hands status        # what works, what is switched off, which agents have the tools
aiws hands setup         # input daemon, accessibility, agent registration, kill-switch hotkey
aiws hands stop          # KILL SWITCH (also Meta+Ctrl+Esc): cancel and block until…
aiws hands resume        # …you allow it again
aiws hands browser enable zen      # or vivaldi, firefox, chrome, chromium, brave
aiws hands log 50        # the audit log
```

`aiws setup` (first login) runs `aiws hands setup` for you, and installing an agent with
`aiws agent install` registers the tools with it.

## The tools

| Area | Tools | How it works |
|---|---|---|
| Seeing | `screenshot(target, region)` | Spectacle in background mode on Plasma (`spectacle -b -n -f/-a -o FILE`), grim on Hyprland. Returned as PNG, scaled to ≤1568 px / 1.15 MP, with the mapping back to screen coordinates |
| | `ocr(target, region, lang)` | tesseract; one line per text line, `[x,y,w,h] text` in screen coordinates |
| | `list_windows()`, `active_window()` | KWin: a one-shot KWin script via `org.kde.KWin /Scripting` that answers over D-Bus (`callDBus`). Hyprland: `hyprctl -j clients` |
| | `read_ui(window, query, max_nodes, max_depth, visible_only)` | the AT-SPI accessibility tree (`gi.repository.Atspi`): role, name, text/value, state, actions, position, and an id such as `[e12]` |
| Acting | `focus_window`, `move_window`, `resize_window`, `close_window` | KWin script / `hyprctl dispatch` |
| | `type_text(text, method)`, `key(keys, repeat)` | ydotool (keystrokes, US keymap) or paste via wl-clipboard for Unicode |
| | `mouse_move`, `mouse_click`, `mouse_scroll`, `mouse_drag` | ydotool. `space='image'` (default) means pixels in the last screenshot; `space='screen'` means logical screen coordinates |
| | `click_element(id, action)`, `set_text(id, text)` | AT-SPI Action / EditableText; falls back to clicking the element's centre and typing |
| | `clipboard_get`, `clipboard_set` | wl-paste / wl-copy |
| | `open(target)` | URLs and files with xdg-open; apps by desktop id or menu name with kioclient, gio launch or gtk-launch |
| | `notify(title, body)` | notify-send |
| Browser | `browser_tabs`, `browser_read(mode=text/interactive/html)`, `browser_navigate`, `browser_eval`, `browser_click(selector)`, `browser_type(selector, text, submit)`, `browser_screenshot` | Chromium family over the Chrome DevTools Protocol; Zen/Firefox over WebDriver BiDi (`ws://127.0.0.1:PORT/session`) |
| System | `run(command, as_root, timeout, cwd)` | bash; root through `sudo -n`, which never prompts |
| | `read_file`, `write_file` (with `as_root`), `system_status()` (the `aiws status --json` snapshot), `aiws(args)` (the AIWS CLI), `hands_status()` | |

The server's instructions tell the model to prefer structure over pixels: `browser_*` for web
pages, `read_ui` with `click_element`/`set_text` for apps, and screenshot plus mouse only when
neither works.

## Safety rails (always on, even with full access)

* **Visible indicator.** While a tool touches the screen, keyboard, mouse or a browser, a
  persistent notification says *"AI is using your desktop"* and has a **Stop the AI** button. It
  goes away 20 s after the last such action. `aiws status --json` carries
  `hands.in_control` (plus `in_control_by` and `last_tool`), so the Plasma widget can show a chip.
  The Hyprland waybar module shows **AI IN CONTROL**.
* **Kill switch: Meta+Ctrl+Esc** (`desktop.hotkey_hands_stop`, registered like the other AIWS
  hotkeys) runs `aiws hands stop`. It writes `~/.local/state/aiws/hands-stopped`, sends SIGUSR1 to
  every running server, kills their commands in flight (process groups, TERM then KILL) and this
  user's `ydotool` clients, and releases Ctrl/Shift/Alt/Meta. From then on **every tool except
  `hands_status` refuses** with a `STOPPED` message until `aiws hands resume`. The notification's
  Stop button does the same. On Plasma, `aiws keys apply` (run by `aiws setup`) takes this key
  from KWin's own *Kill Window* action if that action holds it; `aiws keys reset` gives it back.
* **Audit log.** Every call (tool, arguments with long values cut to 300 characters, result,
  duration, calling agent) is one JSON line in `~/.local/state/aiws/hands.log` (mode 0600,
  rotated at 5 MB). Read it with `aiws hands log`.
* **Switches.** All are on by default, because that is what this install is for. Each one can be
  turned off:

  | Setting | Off means |
  |---|---|
  | `hands.enabled` | no tools at all |
  | `hands.screen` | no screenshots, OCR, window list, accessibility tree or clipboard reading |
  | `hands.input` | no keyboard, mouse, window actions, element clicks, clipboard writes or `open` |
  | `hands.root` | `as_root` is refused |
  | `hands.browser` | no `browser_*` tools |

  Example: `aiws settings set hands.input false`. Other settings: `hands.type_method`
  (auto/type/paste), `hands.pointer_scale`, `hands.screenshot_max_edge`.

## Setup details

* **Input daemon.** `ydotool` needs `ydotoold`, which needs `/dev/uinput` and therefore root.
  `aiws hands setup` asks `aiws-privileged hands-input-enable` to start
  `aiws-ydotoold@$USER.service`. Its socket is `/run/aiws-hands/$USER/ydotool.sock`, mode 0600,
  owned by you. On Plasma, setup also turns off pointer acceleration for the ydotoold virtual
  device, live over KWin's D-Bus and saved in `kcminputrc`, because ydotool's absolute moves are
  only exact without acceleration.
* **Accessibility.** Qt and Chromium only publish their UI when asked. Setup writes
  `~/.config/environment.d/90-aiws-hands.conf` (`QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1`,
  `ACCESSIBILITY_ENABLED=1`, `GNOME_ACCESSIBILITY=1`), which takes effect from the next login, and
  sets `org.a11y.Status.IsEnabled=true` for apps started now. Delete the file to turn this off; it
  costs a little memory per app.
* **Browser remote control.** `aiws hands browser enable NAME` copies the browser's `.desktop`
  file into `~/.local/share/applications` and adds `--remote-debugging-port=PORT` to every `Exec=`
  line. For a Flatpak (Zen is `app.zen_browser.zen`) the flag goes right after the app id.
  `flatpak override` can't add command-line arguments, so the `.desktop` override is used. Quit
  the browser completely and start it again. Ports: vivaldi 9222, zen 9223, chrome 9224,
  chromium 9225, brave 9226, firefox 9227. Firefox and Zen show a robot icon and a striped URL bar
  while remote control is on, and sites can see `navigator.webdriver`.
  **Security:** both browser families listen on 127.0.0.1 only. While remote control is on,
  **any process running on this machine** can control that browser, including your logged-in
  sessions, without asking. `aiws hands browser disable NAME` removes it.

## Registration per agent

| Agent | Where | Format | Source checked |
|---|---|---|---|
| Claude Code | `~/.claude.json` (user scope) | `claude mcp add --scope user aiws-hands -- /usr/bin/aiws hands serve` | Claude Code docs |
| OpenCode | `$XDG_CONFIG_HOME/opencode/opencode.json` | `"mcp": {"aiws-hands": {"type": "local", "command": [...], "enabled": true}}`, merged next to the Ollama provider that `aiws models sync` writes | opencode.ai/docs/mcp-servers |
| Codex | `~/.codex/config.toml` (`$CODEX_HOME`) | `[mcp_servers.aiws-hands]` with `command`, `args`, `startup_timeout_sec`, `tool_timeout_sec = 900` (the default of 60 s is too short for `run`) | OpenAI Codex MCP docs |
| Grok Build | `~/.grok/config.toml` (`$GROK_HOME`) | `[mcp_servers.aiws-hands]` with `command`, `args` | xai-org/grok-build user guide 07-mcp-servers |
| Gemini CLI | `~/.gemini/settings.json` | `"mcpServers"` with `command`, `args`, `timeout` (ms) | gemini-cli docs |
| Qwen Code | `~/.qwen/settings.json` | same as Gemini (it is a fork) | Qwen Code docs |
| Copilot CLI | `~/.copilot/mcp-config.json` | `"mcpServers"` with `type: local`, `command`, `args`, `tools: ["*"]` | GitHub docs |
| Cursor CLI | `~/.cursor/mcp.json` | `"mcpServers"` with `command`, `args` | Cursor docs |

Files are merged and nothing else in them changes. A JSON file with comments is never
rewritten; `aiws hands register` reports it as skipped instead. Remove the entries with
`aiws hands unregister`.

**Local models** run through OpenCode's Ollama provider, so they get the same tools. They
need a model that supports **tool calling** (qwen3, qwen2.5, llama3.1/3.2, mistral, gpt-oss,
granite…). `aiws hands status` asks Ollama for each installed model's capabilities and lists
which ones can use tools. With 34 tools, small models (≤4B) often struggle; 8B and up works
better.

## Limits worth knowing

* Wayland apps don't know their window position, so `read_ui` positions are window-relative
  plus the window's position from KWin or Hyprland. Check a click target with a screenshot when
  it matters.
* `type_text` with `method='type'` assumes a US layout and ASCII. `auto` pastes anything else.
  In terminals, paste with `key('ctrl+shift+v')`.
* Google Chrome 136+ ignores `--remote-debugging-port` on the default profile. If another
  Chromium-based browser does the same, `aiws hands browser status` shows it as not reachable.
  The workaround is a separate profile (`--user-data-dir`), which won't have your logins. Zen and
  Firefox use WebDriver BiDi and are not affected.
* GNOME, Sway and other desktops: the window tools are unavailable; screenshots (grim on
  wlroots), AT-SPI, input and the browser tools still work.
