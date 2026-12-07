import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// A "Make something" starter tile: glyph + label, hands a prompt to the default agent.
Rectangle {
    id: tile
    property string label
    property string iconName
    property string tip: ""
    property color tint: root.pal.accent
    signal activated()

    Layout.fillWidth: true
    implicitHeight: Math.round(Kirigami.Units.gridUnit * 2.3)
    radius: 6
    opacity: enabled ? 1 : 0.45
    color: mouse.containsMouse && enabled ? Qt.rgba(tint.r, tint.g, tint.b, 0.16) : root.pal.surface
    border.width: 1
    border.color: mouse.containsMouse && enabled ? Qt.rgba(tint.r, tint.g, tint.b, 0.7) : root.pal.border
    Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Kirigami.Units.smallSpacing * 2.5
        anchors.rightMargin: Kirigami.Units.smallSpacing * 2
        spacing: Kirigami.Units.smallSpacing * 2
        Kirigami.Icon {
            source: tile.iconName
            implicitWidth: Kirigami.Units.iconSizes.small
            implicitHeight: implicitWidth
            isMask: true
            color: tile.tint
        }
        PlasmaComponents.Label {
            Layout.fillWidth: true
            text: tile.label
            color: root.pal.text
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        Kirigami.Icon {
            source: "go-next-symbolic"
            implicitWidth: Kirigami.Units.iconSizes.small - 4
            implicitHeight: implicitWidth
            isMask: true
            color: root.pal.faint
            opacity: mouse.containsMouse ? 1 : 0
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: tile.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: tile.activated()
    }
    QQC2.ToolTip.text: tile.tip
    QQC2.ToolTip.visible: tile.tip !== "" && mouse.containsMouse
    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
}
