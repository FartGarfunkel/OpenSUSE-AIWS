#!/usr/bin/env python3
"""Let Omarchy's shell host plugins on Plasma (AIWS Retro and Plasma sessions).

  packaging/omarchy-hosted.py TREE      patch the Omarchy tree in TREE (/usr/lib/aiws/omarchy)

Run by packaging/omarchy-tree.sh after unpacking. Every change is inert unless the shell
runs with AIWS_OMARCHY_HOST=plasma (`aiws plugins host`, src/aiws/plugins.py), so the
Hyprland session's Omarchy shell is the stock one. Hosted on Plasma the shell:

- reads its own shell.json (AIWS_OMARCHY_SHELL_JSON): Plasma does the desktop, so the
  hosted shell has no menu, wallpaper, notifications, lock... and only plugin widgets;
- doesn't reload itself when its own files change (a package update restarts it);
- puts each plugin widget over the item a Plasma panel keeps for it (the "Omarchy plugin"
  applet, org.opensuse.aiws.plugin, movable like anything on the panel), on the screens
  with such items and as thick as the panel: the items say where they are in
  $XDG_RUNTIME_DIR/aiws/omarchy-slots.json (watched, so moving one moves its widget at
  once); the bar reserves no room, takes input only on its widgets, and nothing drags;
- tells the items how long their widgets are ($XDG_RUNTIME_DIR/aiws/omarchy-bar.json,
  {screen: {plugin: length}}), so each keeps exactly that much room on the panel.

Each anchor must be found exactly once: a new Omarchy release that moves the code fails
the package build (and tests/test_plugins.py) instead of shipping a bar that misbehaves.
"""
from __future__ import annotations

import sys
from pathlib import Path

MARK = "AIWS hosted"

SHELL = [(
    '''  readonly property string userConfigPath: home + "/.config/omarchy/shell.json"
''',
    '''  // AIWS hosted: the shell on Plasma (aiws plugins) keeps a shell.json of its own
  readonly property string userConfigPath: Quickshell.env("AIWS_OMARCHY_SHELL_JSON") || (home + "/.config/omarchy/shell.json")
  // AIWS hosted: no reload when the shell's own files change - a package update replaces
  // them one at a time and a reload halfway left the bar empty; the update restarts it
  // (aiws-commit-plugin). Plugins still reload when theirs change (Omarchy watches them).
  Binding {
    target: Quickshell
    property: "watchFiles"
    value: false
    when: Quickshell.env("AIWS_OMARCHY_HOST") === "plasma"
  }
''')]

BAR = [
    # the hosted mode's state: where the Plasma panel's slots are, and how long the widgets are
    ("""  readonly property int barSize: vertical ? Style.bar.sizeVertical : Style.bar.sizeHorizontal
""",
     """  // AIWS hosted (AIWS_OMARCHY_HOST=plasma, aiws plugins): only plugin widgets, each laid
  // over the item the Plasma panel keeps for it, on the screens with such a panel and as
  // thick as it; no room reserved, input only on the widgets, no dragging. The items say
  // where they are in $XDG_RUNTIME_DIR/aiws/omarchy-slots.json (aiws-plugin-slot):
  //   {"screens": {"DP-3": {"edge": "top", "thickness": 36}},
  //    "slots": {"DP-3": {"crmne.omastats": 1650}}}       (offset along the screen)
  readonly property bool aiwsHosted: Quickshell.env("AIWS_OMARCHY_HOST") === "plasma"
  property var aiwsSlotData: ({})
  FileView {
    id: aiwsSlotsFile
    path: root.aiwsHosted ? Quickshell.env("XDG_RUNTIME_DIR") + "/aiws/omarchy-slots.json" : ""
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
    onLoaded: {
      try {
        var data = JSON.parse(text())
        if (data && typeof data === "object") root.aiwsSlotData = data
      } catch (e) {}
    }
  }
  readonly property var aiwsScreens: Object.keys((aiwsSlotData && aiwsSlotData.screens) || {})
  readonly property int aiwsThickness: {
    var screens = (aiwsSlotData && aiwsSlotData.screens) || {}
    var most = 0
    for (var name in screens) most = Math.max(most, Number(screens[name].thickness) || 0)
    return most
  }
  function aiwsScreenModel(screens) {
    if (!aiwsHosted) return screens
    var out = []
    for (var i = 0; i < screens.length; i++) if (aiwsScreens.indexOf(screens[i].name) !== -1) out.push(screens[i])
    return out
  }
  // Where a plugin's widget goes on a screen's bar: its slot's offset, -1 for none there
  function aiwsSlotPos(screen, id) {
    var slots = aiwsSlotData && aiwsSlotData.slots && screen ? aiwsSlotData.slots[screen.name] : null
    return slots && slots[id] !== undefined ? Number(slots[id]) : -1
  }
  // How long each plugin's widget is, by screen ($XDG_RUNTIME_DIR/aiws/omarchy-bar.json),
  // so its slot keeps that much room on the panel
  property var aiwsLengths: ({})
  function aiwsReportLength(screenName, id, length) {
    if (!aiwsHosted || !screenName || !id) return
    var screen = aiwsLengths[screenName] || {}
    if (screen[id] === length) return
    var next = Object.assign({}, aiwsLengths)
    next[screenName] = Object.assign({}, screen)
    next[screenName][id] = length
    aiwsLengths = next
    aiwsLengthWrite.restart()
  }
  Timer {
    id: aiwsLengthWrite
    interval: 60
    onTriggered: aiwsLengthFile.setText(JSON.stringify(root.aiwsLengths) + "\\n")
  }
  FileView {
    id: aiwsLengthFile
    path: root.aiwsHosted ? Quickshell.env("XDG_RUNTIME_DIR") + "/aiws/omarchy-bar.json" : ""
    atomicWrites: true
    printErrors: false
  }
  readonly property int barSize: aiwsHosted && aiwsThickness > 0 ? aiwsThickness
    : (vertical ? Style.bar.sizeVertical : Style.bar.sizeHorizontal)
"""),
    # widgets don't drag, and the bar doesn't move to another edge
    ("""  function beginBarDrag(sourceSlot, pressX, pressY) {
""",
     """  function beginBarDrag(sourceSlot, pressX, pressY) {
    if (root.aiwsHosted) return     // AIWS hosted: a widget is moved with its panel item
"""),
    ("""  function beginBarMove(window) {
""",
     """  function beginBarMove(window) {
    if (root.aiwsHosted) return     // AIWS hosted: the bar is where the Plasma panel is
"""),
    # no mist behind the bar: the Plasma panel is there
    ("""  Variants {
    model: Quickshell.screens

    delegate: Component {
      BarMistPanel {
""",
     """  Variants {
    model: root.aiwsHosted ? [] : Quickshell.screens

    delegate: Component {
      BarMistPanel {
"""),
    # a bar only on the screens with slots
    ("""  Variants {
    id: panels
    model: Quickshell.screens
""",
     """  Variants {
    id: panels
    model: root.aiwsScreenModel(Quickshell.screens)
"""),
    # no room of its own (the panel has it)
    ("""    exclusionMode: root.barHidden ? ExclusionMode.Ignore : ExclusionMode.Normal
    exclusiveZone: surfaceThickness
""",
     """    exclusionMode: root.barHidden || root.aiwsHosted ? ExclusionMode.Ignore : ExclusionMode.Normal
    // (setting exclusiveZone turns the mode back to Normal in Quickshell: 0 reserves nothing)
    exclusiveZone: root.aiwsHosted ? 0 : surfaceThickness
"""),
    # ... and Ignore for real: Quickshell's exclusiveZone binding sets the mode back to Normal,
    # and KWin then puts a Normal surface beside the Plasma panel (below it) instead of over it
    ("""    Component.onCompleted: if (!cutoutPending) cutoutWaitOver = true
""",
     """    Component.onCompleted: {
      if (!cutoutPending) cutoutWaitOver = true
      // AIWS hosted: over the Plasma panel, after exclusiveZone's binding made it Normal
      if (root.aiwsHosted) exclusionMode = ExclusionMode.Ignore
    }
"""),
    # input only on the widgets
    ("""    mask: underFullscreen && !dragActive ? noInputRegion : null

    Region {
      id: noInputRegion
    }
""",
     """    mask: root.aiwsHosted ? aiwsInputRegion : (underFullscreen && !dragActive ? noInputRegion : null)

    Region {
      id: noInputRegion
    }

    // AIWS hosted: input only where the plugin widgets are (the Plasma panel below takes the rest)
    property var aiwsInputRegions: []
    Region {
      id: aiwsInputRegion
      regions: barWindow.aiwsInputRegions
    }
"""),
    # the hosted bar's layout: each widget where its slot is
    ("""      Loader {
        anchors.fill: parent
        sourceComponent: root.vertical ? verticalBar : horizontalBar
      }
""",
     """      Loader {
        anchors.fill: parent
        sourceComponent: root.aiwsHosted ? aiwsHostedBar : (root.vertical ? verticalBar : horizontalBar)
      }
"""),
    ("""    Component {
      id: verticalBar
""",
     """    // AIWS hosted: every plugin widget (all in the layout's left section) where the Plasma
    // panel's item for it is; one without an item on this screen is not shown here
    Component {
      id: aiwsHostedBar

      Item {
        anchors.fill: parent

        WidgetPool { id: aiwsHostedPool }

        Repeater {
          model: root.layoutWidgets.sections.left

          ModuleSlot {
            id: aiwsSlotItem
            required property var modelData
            readonly property string aiwsId: String(modelData).slice(0, Math.max(0, String(modelData).lastIndexOf("#")))
            readonly property real aiwsPos: root.aiwsSlotPos(barWindow.screen, aiwsId)
            readonly property int aiwsLength: Math.ceil(root.vertical ? widgetHeight : widgetWidth)
            widgetKey: modelData
            region: "left"
            fixedEdge: "start"
            pool: aiwsHostedPool
            window: barWindow
            visible: aiwsPos >= 0
            x: root.vertical ? Math.round((parent.width - width) / 2) : Math.max(0, Math.round(aiwsPos))
            y: root.vertical ? Math.max(0, Math.round(aiwsPos)) : Math.round((parent.height - height) / 2)
            onAiwsLengthChanged: root.aiwsReportLength(barWindow.screen ? barWindow.screen.name : "", aiwsId, aiwsLength)

            Region {
              id: aiwsSlotRegion
              item: aiwsSlotItem.visible ? aiwsSlotItem : null
            }
            Component.onCompleted: {
              barWindow.aiwsInputRegions = barWindow.aiwsInputRegions.concat([aiwsSlotRegion])
              root.aiwsReportLength(barWindow.screen ? barWindow.screen.name : "", aiwsId, aiwsLength)
            }
            Component.onDestruction: barWindow.aiwsInputRegions = barWindow.aiwsInputRegions.filter(r => r !== aiwsSlotRegion)
          }
        }
      }
    }

    Component {
      id: verticalBar
"""),
]

PATCHES = {"shell/shell.qml": SHELL, "shell/plugins/bar/Bar.qml": BAR}


def patch(tree: Path) -> list[str]:
    done = []
    for rel, pairs in PATCHES.items():
        f = tree / rel
        text = f.read_text()
        if MARK in text:
            raise SystemExit(f"omarchy-hosted: {rel} is patched already")
        for old, new in pairs:
            n = text.count(old)
            if n != 1:
                raise SystemExit(f"omarchy-hosted: {rel}: expected the anchor once, found it {n} times:\n{old}")
            text = text.replace(old, new)
        f.write_text(text)
        done.append(rel)
    return done


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    for rel in patch(Path(sys.argv[1])):
        print(f"omarchy-hosted: patched {rel}")
