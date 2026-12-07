import QtQuick
import QtQuick.Layouts
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// "AGENTS ───────── [extra]" like Omarchy's section rules.
RowLayout {
    id: header
    property string title
    property string detail: ""
    default property alias extra: tail.data

    Layout.fillWidth: true
    Layout.topMargin: Kirigami.Units.smallSpacing
    spacing: Kirigami.Units.smallSpacing

    PlasmaComponents.Label {
        text: header.title.toUpperCase()
        color: root.pal.accent
        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
        font.weight: Font.Bold
        font.letterSpacing: 1.4
    }
    PlasmaComponents.Label {
        visible: header.detail !== ""
        text: header.detail
        color: root.pal.faint
        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.alignment: Qt.AlignVCenter
        implicitHeight: 1
        color: root.pal.border
    }
    RowLayout {
        id: tail
        spacing: 0
    }
}
