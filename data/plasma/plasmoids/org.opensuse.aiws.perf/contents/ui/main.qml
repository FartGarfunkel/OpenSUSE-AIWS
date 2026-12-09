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

    // the desktop's own colours: Plasma's text colour, amber (neutral) while on; inside
    // AIWS Retro a labelled box like the bar's others (and the AIWS console's AI MAX chip)
    readonly property color fg: Kirigami.Theme.textColor
    readonly property color amber: Kirigami.Theme.neutralTextColor
    property bool retro: false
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
        Layout.minimumWidth: root.retro ? box.implicitWidth : vertical ? Kirigami.Units.iconSizes.small : height
        Layout.preferredWidth: Layout.minimumWidth
        Layout.maximumWidth: root.retro ? Layout.minimumWidth : -1
        Layout.minimumHeight: vertical ? width : Kirigami.Units.iconSizes.small
        hoverEnabled: true
        onClicked: root.toggle()

        // Plasma: a symbolic icon like the panel's others, Plasma's own hover highlight
        Rectangle {
            visible: !root.retro
            anchors.fill: parent
            anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.08)
            radius: Kirigami.Units.cornerRadius
            color: btn.containsMouse ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.12) : "transparent"
        }
        Kirigami.Icon {
            visible: !root.retro
            anchors.fill: parent
            anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.2)
            source: "speedometer-symbolic"
            fallback: "speedometer"
            isMask: true
            color: root.on ? root.amber : root.fg
            opacity: root.busy ? 0.4 : 1.0
        }
        // AIWS Retro: AI / AI MAX in a box, inverse while pointed at
        Rectangle {
            id: box
            visible: root.retro
            anchors.fill: parent
            anchors.topMargin: Math.round(parent.height * 0.14)
            anchors.bottomMargin: anchors.topMargin
            implicitWidth: lab.implicitWidth + Math.round(btn.height * 0.7)
            readonly property color tone: root.on ? root.amber : root.fg
            color: btn.containsMouse ? tone : "transparent"
            border.width: 1
            border.color: tone
            opacity: root.busy ? 0.5 : 1.0
            Text {
                id: lab
                anchors.centerIn: parent
                text: root.on ? "AI MAX" : "AI"
                font.family: "Mx437 IBM VGA 8x16"
                font.pixelSize: 16
                color: btn.containsMouse ? Kirigami.Theme.backgroundColor : box.tone
            }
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
            root.retro = !!st.retro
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
