import QtQuick
import org.kde.kwin.decoration

DecorationButton {
    id: button
    property int size: 20
    width: size
    height: size

    readonly property color fill: {
        if (button.pressed)
            return "#5ea31c"
        if (button.hovered)
            return "#8ce032"
        return Qt.rgba(1, 1, 1, 0.08)
    }
    readonly property color stroke: {
        if (button.hovered || button.pressed)
            return "#8ce032"
        return Qt.rgba(1, 1, 1, 0.18)
    }
    readonly property color glyph: {
        if (button.hovered || button.pressed)
            return "#0c100d"
        if (!decoration.client.active)
            return "#93a197"
        return "#e6ede8"
    }

    Rectangle {
        anchors.fill: parent
        radius: 3
        color: button.fill
        border.width: 1
        border.color: button.stroke

        // minimize
        Rectangle {
            visible: button.buttonType === DecorationOptions.DecorationButtonMinimize
            width: 9
            height: 1.5
            radius: 0.5
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: 3
            color: button.glyph
        }
        // maximize / restore
        Rectangle {
            visible: button.buttonType === DecorationOptions.DecorationButtonMaximizeRestore
            width: 8
            height: 8
            anchors.centerIn: parent
            color: "transparent"
            border.width: 1.2
            border.color: button.glyph
            radius: 0.5
        }
        Rectangle {
            visible: button.buttonType === DecorationOptions.DecorationButtonMaximizeRestore && decoration.client.maximized
            width: 8
            height: 8
            anchors.centerIn: parent
            anchors.horizontalCenterOffset: 2
            anchors.verticalCenterOffset: -2
            color: "transparent"
            border.width: 1
            border.color: button.glyph
            radius: 0.5
            z: -1
        }
        // close
        Item {
            visible: button.buttonType === DecorationOptions.DecorationButtonClose
            anchors.centerIn: parent
            width: 10
            height: 10
            Rectangle {
                width: 11
                height: 1.5
                radius: 0.7
                anchors.centerIn: parent
                rotation: 45
                color: button.glyph
            }
            Rectangle {
                width: 11
                height: 1.5
                radius: 0.7
                anchors.centerIn: parent
                rotation: -45
                color: button.glyph
            }
        }
        // generic fallback (keep above/below, etc.)
        Rectangle {
            visible: button.buttonType !== DecorationOptions.DecorationButtonMinimize
                     && button.buttonType !== DecorationOptions.DecorationButtonMaximizeRestore
                     && button.buttonType !== DecorationOptions.DecorationButtonClose
            width: 6
            height: 6
            radius: 1
            anchors.centerIn: parent
            color: "transparent"
            border.width: 1
            border.color: button.glyph
        }
    }
}
