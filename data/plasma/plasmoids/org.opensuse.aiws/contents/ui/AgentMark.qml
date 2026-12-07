import QtQuick
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// An agent's mark: a rounded tile in its maker's colour with its initial.
Rectangle {
    id: mark
    property var agent
    property bool dimmed: false
    readonly property var vendorColors: ({
        "Anthropic": "#d97757", "OpenAI": "#10a37f", "SST": "#f5a524", "xAI": "#cfd3d6",
        "Google": "#4c8bf5", "GitHub": "#8b949e", "Alibaba": "#ff7a1a", "Charm": "#ff5fd2",
        "Amp": "#f34e3f", "Mario Zechner": "#9b7cf6", "Kilo Code": "#f8f675", "Moonshot AI": "#6c8cff",
        "Augment Code": "#e6e6e6", "Cursor": "#c9d1d9", "Codebuff": "#35b9ab"
    })
    readonly property color base: vendorColors[agent ? agent.vendor : ""] || root.pal.teal

    implicitWidth: Math.round(Kirigami.Units.gridUnit * 1.6)
    implicitHeight: implicitWidth
    radius: Math.round(width * 0.28)
    color: Qt.rgba(base.r, base.g, base.b, dimmed ? 0.10 : 0.18)
    border.width: 1
    border.color: Qt.rgba(base.r, base.g, base.b, dimmed ? 0.35 : 0.7)

    PlasmaComponents.Label {
        anchors.centerIn: parent
        text: mark.agent ? mark.agent.name.charAt(0).toUpperCase() : "?"
        color: mark.dimmed ? Qt.rgba(mark.base.r, mark.base.g, mark.base.b, 0.7) : mark.base
        font.pixelSize: Math.round(mark.height * 0.52)
        font.weight: Font.Bold
    }

    // running: a pulsing green dot on the corner
    Rectangle {
        visible: !!mark.agent && mark.agent.running
        width: Math.round(mark.width * 0.36); height: width; radius: width / 2
        color: root.pal.accent
        border.width: 2; border.color: root.pal.surface
        anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.margins: -Math.round(width * 0.3)
    }
}
