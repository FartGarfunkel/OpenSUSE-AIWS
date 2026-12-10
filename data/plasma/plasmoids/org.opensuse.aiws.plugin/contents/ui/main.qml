/*
 * AIWS: an Omarchy plugin's place on the bar (OmaStats, AI Usage, Solfa...).
 * Omarchy's shell, hosted on Plasma (aiws plugins, aiws-plugins.service), draws the plugin's
 * widget over this item: the item tells the shell where it is (aiws-plugin-slot set) and
 * keeps as much room as the widget is long (aiws-plugin-slot wait). Move it like anything on
 * the panel - in its edit mode, or on the Control Center's Plugins page - and the widget
 * moves with it. Until the shell draws the widget the item shows the plugin's name; an item
 * added from Plasma's widget list asks which plugin (its settings: configGeneral.qml).
 */
import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    readonly property string pluginId: String(Plasmoid.configuration.pluginId || "")
    readonly property string label: String(Plasmoid.configuration.label || pluginId || "Omarchy plugin")
    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property string edge: Plasmoid.location === PlasmaCore.Types.TopEdge ? "top"
        : Plasmoid.location === PlasmaCore.Types.BottomEdge ? "bottom"
        : Plasmoid.location === PlasmaCore.Types.LeftEdge ? "left"
        : Plasmoid.location === PlasmaCore.Types.RightEdge ? "right" : ""
    readonly property string helper: "/usr/libexec/aiws/aiws-plugin-slot"
    property int length: 0              // the widget's length as the shell draws it; 0: not drawn
    property string sent: ""            // where this item last told the shell it is
    property string screenName: ""
    property bool waiting: false
    property string shownId: ""         // the plugin this item last told the shell about

    // a plugin picked in the settings: the old one's place forgotten, the new one turned on
    // (aiws plugins on: in the hosted shell's config, and the shell started)
    onPluginIdChanged: {
        if (root.shownId !== "" && root.shownId !== root.pluginId && root.screenName !== "")
            run(helper + " unset " + q(root.shownId) + " " + q(root.screenName))
        root.sent = ""
        root.length = 0
        root.shownId = root.pluginId
        if (root.pluginId !== "")
            run("/usr/bin/aiws plugins on " + q(root.pluginId) + " --no-bar")
    }
    Component.onCompleted: root.shownId = root.pluginId

    // the item itself is what the panel shows (as the AIWS task list does): a compact
    // representation alone is never shown
    preferredRepresentation: fullRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    toolTipMainText: ""                 // the widget has its own
    toolTipSubText: ""

    function q(s) { return "'" + String(s).replace(/'/g, "'\\''") + "'" }

    P5Support.DataSource {
        id: exec
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            if (source.indexOf(" wait ") >= 0) {
                const n = parseInt(String(data.stdout || "").trim())
                if (!isNaN(n) && n >= 0) root.length = n
                root.waiting = false
                waitAgain.restart()
            }
        }
    }
    property int seq: 0
    function run(cmd) { exec.connectSource(cmd + " #" + (++seq)) }

    // the widget's length: one waiting helper at a time, asked again as soon as it answers
    Timer { id: waitAgain; interval: 50; onTriggered: root.waitForLength() }
    function waitForLength() {
        if (root.waiting || !root.pluginId || !root.screenName) return
        root.waiting = true
        run(helper + " wait " + q(root.screenName) + " " + q(root.pluginId) + " " + root.length)
    }

    Component.onDestruction: {
        if (root.sent !== "" && root.pluginId)
            run(helper + " unset " + q(root.pluginId) + " " + q(root.screenName))
    }

    readonly property bool drawn: root.length > 0
    readonly property int along: drawn ? root.length
        : (root.vertical ? name.implicitHeight : name.implicitWidth) + Kirigami.Units.smallSpacing * 4

    Layout.minimumWidth: root.vertical ? -1 : along
    Layout.preferredWidth: root.vertical ? -1 : along
    Layout.maximumWidth: root.vertical ? -1 : along
    Layout.minimumHeight: root.vertical ? along : -1
    Layout.preferredHeight: root.vertical ? along : -1
    Layout.maximumHeight: root.vertical ? along : -1
    Layout.fillHeight: !root.vertical
    Layout.fillWidth: root.vertical

    // until the shell draws the widget here: the plugin's name, dim (no plugin yet: click to pick)
    Text {
        id: name
        anchors.centerIn: parent
        visible: !root.drawn
        text: root.pluginId ? root.label.toUpperCase() : "PICK A PLUGIN"
        color: Kirigami.Theme.textColor
        opacity: 0.55
        rotation: root.vertical ? -90 : 0
        font.family: Kirigami.Theme.defaultFont.family
        font.pixelSize: Math.max(9, Math.round((root.vertical ? root.width : root.height) * 0.34))
    }
    MouseArea {
        anchors.fill: parent
        enabled: !root.pluginId
        visible: enabled
        cursorShape: Qt.PointingHandCursor
        onClicked: Plasmoid.internalAction("configure").trigger()
    }

    // Where this item is on its screen, for the shell. A panel moves its items without
    // telling them (another item grows, one is dragged in edit mode), so it is looked at
    // twice a second and sent when it changed, and again every half minute (an item not
    // heard from for 90 s is taken for gone).
    function report(force) {
        const win = root.Window.window
        if (!win || !root.pluginId || root.edge === "" || root.width <= 0 || root.height <= 0) return
        const p = root.mapToItem(null, 0, 0)
        const scr = root.Screen
        const pos = Math.round(root.vertical ? win.y - scr.virtualY + p.y : win.x - scr.virtualX + p.x)
        const thick = Math.round(root.vertical ? win.width : win.height)
        const key = [scr.name, root.edge, thick, pos].join(" ")
        if (!force && key === root.sent) return
        root.sent = key
        root.screenName = scr.name
        root.run(root.helper + " set " + root.q(root.pluginId) + " " + root.q(scr.name) + " " + root.edge
                 + " " + thick + " " + pos)
        root.waitForLength()
    }
    Timer {
        interval: 500; repeat: true; triggeredOnStart: true
        running: root.pluginId !== "" && root.edge !== ""
        onTriggered: root.report(false)
    }
    Timer {
        interval: 30000; repeat: true
        running: root.pluginId !== "" && root.edge !== ""
        onTriggered: root.report(true)
    }
}
