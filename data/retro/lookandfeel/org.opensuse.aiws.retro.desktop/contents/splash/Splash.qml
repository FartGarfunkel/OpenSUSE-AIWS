/*
 * AIWS Retro: the start-up screen (KSplash) while the desktop loads: a power-on
 * self test that fills in as Plasma reports its stages, then WELCOME BACK!
 */
import QtQuick
import org.kde.kirigami as Kirigami

Rectangle {
    id: root
    property int stage
    color: Kirigami.Theme.backgroundColor

    // the bar keeps moving like a real one: it creeps on while Plasma works on a stage and
    // catches up when the next one is reported (24 blocks, ~6 stages)
    property int shown: 0
    property int spin: 0
    onStageChanged: shown = Math.max(shown, Math.min(24, stage * 4))
    Timer {
        interval: 140; running: true; repeat: true
        onTriggered: {
            root.spin = (root.spin + 1) % 4
            const cap = Math.min(23, (root.stage + 1) * 4 - 1)
            if (root.shown < cap) root.shown += 1
        }
    }

    readonly property color fg: Kirigami.Theme.textColor
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.6)
    readonly property string mono: Kirigami.Theme.defaultFont.family
    readonly property string head: "MxPlus IBM BIOS"
    readonly property int px: Math.max(14, Math.round(Math.min(width, height) / 44))
    readonly property var lines: [
        "AIWS RETRO BIOS 2.0      (C) OPENSUSE AIWS",
        "MEMORY TEST ................ OK",
        "WINDOW MANAGER ............. OK",
        "DESKTOP SHELL .............. OK",
        "SYSTEM TRAY ................ OK",
        "AI WORKSTATION ............. OK",
        "READY."]

    Column {
        anchors { left: parent.left; top: parent.top; margins: root.px * 2 }
        spacing: Math.round(root.px * 0.35)
        Repeater {
            model: root.lines
            Text {
                visible: index <= root.stage
                text: modelData
                font.family: index === 0 ? root.head : root.mono
                font.pixelSize: root.px
                color: index === 0 ? root.fg : root.dim
            }
        }
        Rectangle {
            width: Math.round(root.px * 0.6); height: root.px; color: root.fg
            SequentialAnimation on opacity {
                loops: Animation.Infinite; running: true
                NumberAnimation { to: 0; duration: 0 } PauseAnimation { duration: 530 }
                NumberAnimation { to: 1; duration: 0 } PauseAnimation { duration: 530 }
            }
        }
    }

    Column {
        anchors.centerIn: parent
        width: Math.min(root.width * 0.7, root.px * 36)
        spacing: Math.round(root.px * 0.8)
        opacity: root.stage >= 4 ? 1 : 0
        Text {
            text: "WELCOME\nBACK!"
            lineHeight: 0.95
            font.family: root.head; font.pixelSize: Math.round(root.px * 4.2)
            color: root.fg
        }
        Column {
            width: parent.width
            Repeater {
                model: ["#e8423f", "#f08a24", "#f5c518", "#3dbb4c", "#2f8fe0"]
                Rectangle { width: parent.width; height: Math.max(3, Math.round(root.px * 0.28)); color: modelData }
            }
        }
        // progress, in blocks
        Text {
            text: "[" + "█".repeat(root.shown) + " ".repeat(24 - root.shown) + "] " + "|/-\\".charAt(root.spin)
            font.family: root.mono; font.pixelSize: root.px
            color: root.fg
        }
    }
}
