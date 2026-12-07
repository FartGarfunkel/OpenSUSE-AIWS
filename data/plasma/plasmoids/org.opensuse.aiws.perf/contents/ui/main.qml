/*
 * AI Performance toggle for the Plasma panel. One click switches AIWS's AI
 * Performance mode on or off (`aiws perf toggle`); the state comes from
 * `aiws perf status --json`, so the CLI stays the single source of truth.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    readonly property color amber: "#f2b134"
    readonly property color dim: "#8ea198"
    property bool on: false
    property bool busy: false
    property var notes: []
    property string error: ""

    Plasmoid.icon: "speedometer"
    Plasmoid.title: i18n("AI Performance")
    Plasmoid.status: on ? PlasmaCore.Types.ActiveStatus : PlasmaCore.Types.PassiveStatus
    toolTipMainText: on ? i18n("AI Performance: ON") : i18n("AI Performance: off")
    toolTipSubText: {
        if (error !== "") return error
        if (busy) return i18n("Switching…")
        if (on) return notes.map(n => "• " + n).join("\n") + "\n\n" + i18n("Click to go back to normal settings.")
        return i18n("Click for full speed for local AI: performance power profile, AI gets priority, models stay loaded, background maintenance paused.\nMemory limits stay on, so the desktop cannot freeze.")
    }

    preferredRepresentation: compactRepresentation
    fullRepresentation: Item {}

    compactRepresentation: MouseArea {
        id: btn
        readonly property bool vertical: Plasmoid.formFactor === 3
        Layout.minimumWidth: vertical ? Kirigami.Units.iconSizes.small : height
        Layout.minimumHeight: vertical ? width : Kirigami.Units.iconSizes.small
        hoverEnabled: true
        onClicked: root.toggle()

        Rectangle {
            anchors.fill: parent
            anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.08)
            radius: height / 4
            color: root.on ? Qt.rgba(root.amber.r, root.amber.g, root.amber.b, btn.containsMouse ? 0.32 : 0.22)
                           : (btn.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : "transparent")
            border.width: root.on ? 1 : 0
            border.color: Qt.rgba(root.amber.r, root.amber.g, root.amber.b, 0.7)
            Behavior on color { ColorAnimation { duration: 200 } }
        }
        Kirigami.Icon {
            anchors.fill: parent
            anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.2)
            source: "speedometer-symbolic"
            fallback: "speedometer"
            isMask: true
            color: root.on ? root.amber : root.dim
            opacity: root.busy ? 0.4 : 1.0
            Behavior on opacity { NumberAnimation { duration: 150 } }
        }
    }

    function toggle() {
        if (busy) return
        busy = true
        error = ""
        act.connectSource("aiws perf " + (on ? "off" : "on") + " --json")
    }
    function refresh() { poll.connectSource("aiws perf status --json") }

    function take(data) {
        try {
            var st = JSON.parse((data["stdout"] || "").trim().split("\n").pop())
            root.on = !!st.on
            root.notes = st.notes || []
        } catch (e) {
            var err = (data["stderr"] || "").trim()
            if (err !== "") root.error = err.split("\n").pop()
        }
    }

    P5Support.DataSource {
        id: act
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            root.busy = false
            if ((data["exit code"] || 0) !== 0) {
                var err = ((data["stderr"] || "") + (data["stdout"] || "")).trim()
                root.error = err !== "" ? err.split("\n").pop() : i18n("Could not switch AI Performance mode")
            }
            root.take(data)
            root.refresh()
        }
    }
    P5Support.DataSource {
        id: poll
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => { disconnectSource(source); root.take(data) }
    }
    Timer { interval: 20000; running: true; repeat: true; triggeredOnStart: true; onTriggered: root.refresh() }

    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: root.on ? i18n("Back to normal settings") : i18n("Full speed for local AI")
            icon.name: "speedometer"
            onTriggered: root.toggle()
        },
        PlasmaCore.Action {
            text: i18n("Power settings in AIWS Control Center")
            icon.name: "configure"
            onTriggered: act.connectSource("aiws control #perf")
        }
    ]
}
