# Omarchy plugins on every AIWS desktop

Omarchy's shell has plugins: bar widgets (OmaStats, AI Usage, Solfa, media controls...),
panels, overlays and services, written in QML, each a git repository with a `manifest.json`
at its top. Omarchy's marketplace, <https://plugins.omarchy.org>, lists thousands. AIWS
ships Omarchy's shell (`aiws-omarchy`, Omarchy 4.6.0 in `/usr/lib/aiws/omarchy`) and runs
the plugins on every AIWS desktop:

| Desktop | Who draws the plugins | Where |
|---|---|---|
| AIWS Retro, KDE Plasma | Omarchy's shell next to Plasma, for the plugins only (`aiws-plugins.service`) | each plugin widget over its own item on the Plasma bar |
| AIWS Hyprland with Omarchy's shell | Omarchy's shell, as on Omarchy | Omarchy's bar |

Plugins are installed once, in `~/.config/omarchy/plugins/<id>/` (where Omarchy keeps them),
and turned on for both. They run as you, **unsandboxed**: read a plugin's code before you
add it. Updates fast-forward each plugin's git checkout.

## Using them

**Control Center › Plugins**: your plugins (on/off, *Put on the bar*, *Remove*), *Add from a
git URL*, and the marketplace (search, kind, newest or most stars, only the ones the
marketplace has checked ✓). Or the command line:

```bash
aiws plugins                          # installed, on, on the bar
aiws plugins search usage             # the marketplace, by stars
aiws plugins add akitaonrails.ai-usagebar     # a marketplace id, or a git URL
aiws plugins off crmne.omastats       # on | off | bar ID (its bar item again) | open ID
aiws plugins update                   # every plugin from its repository
aiws plugins remove crmne.omastats
```

**Moving a widget**: on AIWS Retro and Plasma each plugin widget has an item on the bar
("Omarchy Plugin"). Move it like any item on the panel: right-click the bar › *Enter Edit
Mode*, drag it, done; the widget follows within half a second. Remove the item and the
widget is gone from that bar (`aiws plugins bar ID`, or *Put on the bar* in the Control
Center, puts it back). You can also add one from Plasma's widget list (*Add Widgets* ›
*Omarchy Plugin*): it says *PICK A PLUGIN*; click it and choose one of your installed
plugins (its settings page), and that plugin is turned on.

## AI Usage

[ai-usagebar](https://github.com/akitaonrails/ai-usagebar) (MIT): your Claude plan's usage
on the bar (the weekly limit, the 5-hour session when Anthropic reports one, per-model
limits, reset countdowns), and Codex/ChatGPT, Copilot, Grok, OpenRouter and more. Claude and
Codex reuse the logins of their own CLIs (`~/.claude/.credentials.json`, run `claude` once).
The plugin runs the `ai-usagebar` program: AIWS ships upstream's signed release build as the
`ai-usagebar` package (Omarchy uses the same build, `ai-usagebar-bin`), checked against
the sha256 and release key pinned in `packaging/ai-usagebar.lock`. Its settings:
`~/.config/ai-usagebar/config.toml` (or `ai-usagebar-tui` › Settings); every option is in
`/usr/share/ai-usagebar/config.example.toml`.

## How it works on Plasma

- `aiws-plugins.service` runs `aiws plugins host`: on AIWS Retro or Plasma with a plugin
  turned on it becomes Omarchy's shell (Quickshell, `qs -p /usr/lib/aiws/omarchy/shell`)
  with `AIWS_OMARCHY_HOST=plasma`; elsewhere it exits.
- Hosted, the shell reads its own config, `~/.config/omarchy/shell-plasma.json`: only the
  plugins, never Omarchy's menu, wallpaper, notifications, lock, dock, OSD, polkit agent or
  night light (Plasma has its own; `plugins.PLASMA_OFF`).
- `packaging/omarchy-hosted.py` patches Omarchy's bar at build time for this, inert
  without `AIWS_OMARCHY_HOST=plasma`: its bar is a clear strip over the Plasma panel that
  reserves no room, takes the pointer only on the widgets, and puts each widget where its
  bar item is. Every anchor must match exactly once, so an Omarchy release that moves the
  code fails the build (and `tests/test_plugins.py`) rather than shipping a broken bar.
- The bar item (`org.opensuse.aiws.plugin`) tells the shell where it is through
  `/usr/libexec/aiws/aiws-plugin-slot` (`$XDG_RUNTIME_DIR/aiws/omarchy-slots.json`, which
  the shell watches) and keeps as much room as the widget is long (the shell writes the
  lengths to `omarchy-bar.json`). An item not heard from for 90 s is taken for gone.
- Hosted, the shell doesn't reload itself when its own files change (an update replaces
  them one at a time; a reload halfway left the bar empty): the zypper hook
  (`aiws-commit-plugin`) restarts `aiws-plugins.service` after `aiws-omarchy` or Quickshell
  changed. Plugins still reload when their own files change.
- AIWS Glass blurs behind every window but the ones it lists: Quickshell's windows are
  listed (blurred, the clear strip blurred the panel away).

## Limits

- *Bar* plugins (a whole replacement bar) and *suites* are for Hyprland only.
- Plugins made for Hyprland (workspaces, window rules, `hyprctl`) may not work on Plasma.
  Panels and overlays that Hyprland opens with their own keys open on Plasma from the
  Control Center (*Open*) or `aiws plugins open ID`.
- Some plugins need more than the plugin (an Arch package, a script): the marketplace says
  so, and the Control Center shows *Manual setup* or the extra step.
