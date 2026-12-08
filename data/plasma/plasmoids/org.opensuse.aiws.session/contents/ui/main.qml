/*
 * Switch Desktop: next to the AIWS button. One click brings AIWS Hyprland (Omarchy's
 * keyboard-driven tiling desktop) to the front: it runs next to Plasma on its own
 * screen, so switching is instant and nothing closes; the same button on Hyprland's
 * bar comes back. `aiws session` does the work (single source of truth).
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    readonly property color green: "#73ba25"
    readonly property color dim: "#8ea198"
    property string target: ""
    property string label: ""
    property bool busy: false
    property string error: ""

    Plasmoid.icon: "view-grid"
    Plasmoid.title: i18n("Switch Desktop")
    Plasmoid.status: target === "" ? PlasmaCore.Types.HiddenStatus : PlasmaCore.Types.ActiveStatus
    toolTipMainText: target === "" ? i18n("Switch Desktop") : i18n("Switch to %1", label)
    toolTipSubText: error !== "" ? error
        : i18n("Instant: both desktops keep running, your apps here stay open. The same button on Hyprland's bar brings you back.\nKeyboard-driven tiling, like Omarchy: Super + Return terminal, Super + 2…5 workspaces, Super + K shows every key.")

    preferredRepresentation: compactRepresentation
    fullRepresentation: Item {}

    compactRepresentation: MouseArea {
        id: btn
        readonly property bool vertical: Plasmoid.formFactor === 3
        Layout.minimumWidth: vertical ? Kirigami.Units.iconSizes.small : height
        Layout.minimumHeight: vertical ? width : Kirigami.Units.iconSizes.small
        hoverEnabled: true
        visible: root.target !== ""
        onClicked: root.go()

        Rectangle {
            anchors.fill: parent
            anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.08)
            radius: height / 4
            color: btn.containsMouse ? Qt.rgba(root.green.r, root.green.g, root.green.b, 0.18) : "transparent"
            Behavior on color { ColorAnimation { duration: 150 } }
        }
        Kirigami.Icon {
            anchors.fill: parent
            anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.2)
            source: Qt.resolvedUrl("../images/tiling.svg")
            isMask: true
            color: btn.containsMouse ? root.green : root.dim
            opacity: root.busy ? 0.4 : 1.0
        }
    }

    function go() {
        if (busy || target === "") return
        busy = true
        error = ""
        act.connectSource("aiws session switch " + target + " --gui")
    }

    P5Support.DataSource {
        id: act
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            root.busy = false
            var err = (data["stderr"] || "").trim()
            if ((data["exit code"] || 0) > 1 && err !== "") root.error = err.split("\n").pop()
        }
    }
    P5Support.DataSource {
        id: poll
        engine: "executable"
        connectedSources: ["aiws session status --json"]
        onNewData: (source, data) => {
            disconnectSource(source)
            try {
                var st = JSON.parse((data["stdout"] || "").trim().split("\n").pop())
                root.target = st.target || ""
                root.label = st.label || ""
            } catch (e) {}
        }
    }

    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: i18n("Switch to %1", root.label)
            icon.name: "system-switch-user"
            enabled: root.target !== ""
            onTriggered: root.go()
        }
    ]
}
