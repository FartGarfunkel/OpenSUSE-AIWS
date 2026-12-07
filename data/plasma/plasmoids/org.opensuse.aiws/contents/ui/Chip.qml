import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// A status pill in the header. Clickable when `clickable`.
Rectangle {
    id: chip
    property string text
    property string iconName: ""
    property color tint: root.pal.accent
    property bool filled: false
    property bool clickable: false
    property string tip: ""
    signal clicked()

    implicitHeight: Math.round(Kirigami.Units.gridUnit * 1.25)
    implicitWidth: row.implicitWidth + Kirigami.Units.smallSpacing * 3
    radius: height / 2
    color: filled ? tint : (mouse.containsMouse && clickable ? Qt.rgba(tint.r, tint.g, tint.b, 0.22)
                                                             : Qt.rgba(tint.r, tint.g, tint.b, 0.12))
    border.width: filled ? 0 : 1
    border.color: Qt.rgba(tint.r, tint.g, tint.b, 0.55)

    Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }

    RowLayout {
        id: row
        anchors.centerIn: parent
        spacing: Kirigami.Units.smallSpacing
        Kirigami.Icon {
            visible: chip.iconName !== ""
            source: chip.iconName
            color: chip.filled ? root.pal.bg : chip.tint
            isMask: true
            implicitWidth: Kirigami.Units.iconSizes.small - 2
            implicitHeight: implicitWidth
        }
        PlasmaComponents.Label {
            text: chip.text
            color: chip.filled ? root.pal.bg : chip.tint
            font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
            font.weight: Font.DemiBold
            font.letterSpacing: 0.3
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: chip.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: if (chip.clickable) chip.clicked()
    }

    QQC2.ToolTip.text: chip.tip
    QQC2.ToolTip.visible: chip.tip !== "" && mouse.containsMouse
    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
}
