/*
 * AIWS Retro: the login screen (SDDM), shown while AIWS Retro is your desktop.
 * WELCOME BACK! on a phosphor screen: LOGIN / PASSWORD, the desktop to start
 * (AIWS Retro, openSUSE Plasma, Hyprland...), sleep, restart, shut down.
 * Along the bottom, labelled soft keys like the AT&T UNIX PC's: press F1-F8 or click.
 * Plain QtQuick and SDDM's own API only.
 */
import QtQuick

Rectangle {
    id: root
    width: 1920
    height: 1080

    readonly property color fg: config.phosphor || "#33ff66"
    readonly property color bg: Qt.rgba(fg.r * 0.03 + 0.012, fg.g * 0.03 + 0.012, fg.b * 0.03 + 0.012, 1)
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.6)
    readonly property color faint: Qt.rgba(fg.r, fg.g, fg.b, 0.3)
    readonly property color red: "#ff5050"
    readonly property string mono: "IBM Plex Mono"
    readonly property string head: "MxPlus IBM BIOS"
    readonly property string pixel: "Mx437 IBM VGA 8x16"    // the era's VGA font, sharp at 16 / 32 px
    readonly property int px: Math.max(14, Math.round(Math.min(width, height) / 44))
    readonly property var rainbow: ["#e8423f", "#f08a24", "#f5c518", "#3dbb4c", "#2f8fe0"]

    property var users: []
    property var sessions: []
    property int session: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property string message: ""
    property var now: new Date()
    color: bg

    Repeater { model: userModel; delegate: Item { Component.onCompleted: root.users = root.users.concat([model.name]) } }
    Repeater { model: sessionModel; delegate: Item { Component.onCompleted: { const s = root.sessions.slice(); s[index] = model.name; root.sessions = s } } }

    function login() {
        root.message = "CHECKING..."
        sddm.login(userField.input.text.trim(), passField.input.text, root.session)
    }
    Connections {
        target: sddm
        function onLoginFailed() { root.message = "ACCESS DENIED"; passField.input.text = ""; passField.input.forceActiveFocus() }
        function onLoginSucceeded() { root.message = "WELCOME." }
    }
    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.now = new Date() }

    // a faint raster, like the tube
    Column {
        anchors.fill: parent
        clip: true
        Repeater {
            model: Math.ceil(root.height / 3)
            Rectangle { width: root.width; height: 3; color: index % 2 ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.025) : "transparent" }
        }
    }

    Column {
        id: block
        anchors.centerIn: parent
        width: Math.min(root.width * 0.8, root.px * 44)
        spacing: Math.round(root.px * 0.8)

        Row {
            width: parent.width
            Text {
                width: parent.width / 2
                text: Qt.formatDate(root.now, "ddd/MM/dd/yy").toUpperCase()
                font.family: root.head; font.pixelSize: root.px; color: root.fg
            }
            Text {
                width: parent.width / 2
                horizontalAlignment: Text.AlignRight
                text: Qt.formatTime(root.now, "hh:mm")
                font.family: root.head; font.pixelSize: root.px; color: root.fg
            }
        }
        Row {
            spacing: root.px * 2
            Text {
                text: "WELCOME\nBACK!"
                lineHeight: 0.95
                font.family: root.head; font.pixelSize: Math.round(root.px * 4.4)
                color: root.fg
            }
            Row {                                       // a terminal and a cassette, line-drawn
                anchors.bottom: parent.bottom
                anchors.bottomMargin: root.px * 0.4
                spacing: root.px * 0.8
                Canvas {
                    width: root.px * 3.6; height: root.px * 3
                    onPaint: {
                        const c = getContext("2d"), u = width / 18
                        c.reset(); c.strokeStyle = root.fg; c.fillStyle = root.fg; c.lineWidth = Math.max(1.5, u * 0.9)
                        c.strokeRect(u * 3, u * 1, u * 12, u * 9)          // the screen
                        c.fillRect(u * 5, u * 3.2, u * 1.5, u * 1.2)       // > _
                        c.fillRect(u * 7.5, u * 5.5, u * 3, u * 1)
                        c.strokeRect(u * 1, u * 11.5, u * 16, u * 3)       // the keyboard
                        for (let i = 0; i < 6; i++) c.fillRect(u * (2.6 + i * 2.4), u * 12.6, u * 1.2, u * 0.8)
                    }
                }
                Canvas {
                    width: root.px * 3.6; height: root.px * 2.4
                    onPaint: {
                        const c = getContext("2d"), u = width / 18
                        c.reset(); c.strokeStyle = root.fg; c.lineWidth = Math.max(1.5, u * 0.9)
                        c.strokeRect(u * 1, u * 1, u * 16, u * 10)         // the cassette
                        c.strokeRect(u * 4, u * 3.5, u * 10, u * 4)        // its window
                        c.beginPath(); c.arc(u * 6.5, u * 5.5, u * 1.2, 0, Math.PI * 2); c.stroke()
                        c.beginPath(); c.arc(u * 11.5, u * 5.5, u * 1.2, 0, Math.PI * 2); c.stroke()
                    }
                }
            }
        }
        Column {
            width: parent.width
            Repeater {
                model: root.rainbow
                Rectangle { width: parent.width; height: Math.max(3, Math.round(root.px * 0.28)); color: modelData }
            }
        }
        Text {
            text: "GREAT TO SEE YOU AGAIN.\nPLEASE LOGIN TO CONTINUE."
            lineHeight: 1.3
            font.family: root.mono; font.pixelSize: root.px; color: root.dim
        }

        component Field: Rectangle {
            id: field
            property alias label: lab.text
            property alias input: inp
            width: block.width
            height: Math.round(root.px * 2.6)
            color: "transparent"
            border.width: 1
            border.color: inp.activeFocus ? root.fg : root.faint
            Text {
                id: lab
                anchors.verticalCenter: parent.verticalCenter
                x: Math.round(root.px * 0.7)
                font.family: root.pixel; font.pixelSize: 32
                color: root.fg
            }
            TextInput {
                id: inp
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: lab.right
                anchors.leftMargin: Math.round(root.px * 0.8)
                anchors.right: parent.right
                anchors.rightMargin: Math.round(root.px * 0.7)
                font.family: root.mono; font.pixelSize: root.px
                color: root.fg
                selectionColor: root.fg
                selectedTextColor: root.bg
                clip: true
                onAccepted: root.login()
                cursorDelegate: Rectangle {
                    width: Math.round(root.px * 0.6); color: root.fg
                    SequentialAnimation on opacity {
                        loops: Animation.Infinite; running: inp.activeFocus
                        NumberAnimation { to: 0; duration: 0 } PauseAnimation { duration: 530 }
                        NumberAnimation { to: 1; duration: 0 } PauseAnimation { duration: 530 }
                    }
                }
            }
            MouseArea { anchors.fill: parent; onClicked: inp.forceActiveFocus() }
        }

        Field {
            id: userField
            label: "LOGIN:   "
            Component.onCompleted: {
                input.text = userModel.lastUser || (root.users.length ? root.users[0] : "")
            }
        }
        Field { id: passField; label: "PASSWORD:"; input.echoMode: TextInput.Password; input.passwordCharacter: "*" }

        Rectangle {
            width: block.width
            height: Math.round(root.px * 2.6)
            color: goMouse.containsMouse ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.85) : root.fg
            Text {
                anchors.centerIn: parent
                text: "LOGIN  ->"
                font.family: root.mono; font.pixelSize: root.px; font.bold: true
                color: root.bg
            }
            MouseArea { id: goMouse; anchors.fill: parent; hoverEnabled: true; onClicked: root.login() }
        }

        Row {
            width: block.width
            spacing: Math.round(root.px * 0.6)
            Text {
                text: "DESKTOP (F1):"
                font.family: root.mono; font.pixelSize: root.px; color: root.dim
            }
            Text {
                text: "< " + (root.sessions[root.session] || "").toUpperCase() + " >"
                font.family: root.mono; font.pixelSize: root.px; font.bold: true; color: root.fg
                MouseArea {
                    anchors.fill: parent
                    onClicked: root.session = (root.session + 1) % Math.max(1, sessionModel.count)
                }
            }
        }
        Text {
            visible: root.message.length > 0
            text: "! " + root.message
            font.family: root.mono; font.pixelSize: root.px; font.bold: true
            color: root.message === "ACCESS DENIED" ? root.red : root.fg
        }
    }

    function focusNext() { (userField.input.text ? passField.input : userField.input).forceActiveFocus() }
    Component.onCompleted: focusNext()
    Timer { interval: 300; running: true; onTriggered: root.focusNext() }   // after the user name is filled in

    // the soft keys: [label, action] for F1..F8 (empty slots stay, like the keyboard overlay)
    readonly property var softKeys: [
        ["DESKTOP", "session", true], ["", "", false], ["SLEEP", "suspend", sddm.canSuspend],
        ["RESTART", "reboot", sddm.canReboot], ["SHUT DOWN", "powerOff", sddm.canPowerOff],
        ["", "", false], ["", "", false], ["", "", false]]
    function softKey(i) {
        const k = softKeys[i]
        if (!k || !k[2]) return
        if (k[1] === "session") root.session = (root.session + 1) % Math.max(1, sessionModel.count)
        else sddm[k[1]]()
    }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) { root.login(); event.accepted = true }
        else if (event.key >= Qt.Key_F1 && event.key <= Qt.Key_F8) { root.softKey(event.key - Qt.Key_F1); event.accepted = true }
        else if (event.key === Qt.Key_Tab && (event.modifiers & Qt.ControlModifier)) { root.softKey(0); event.accepted = true }
    }

    // status line (top) and message line, like the UNIX PC's Office screen
    Text {
        anchors { left: parent.left; top: parent.top; margins: root.px }
        text: (sddm.hostName || "").toUpperCase() + "   OPENSUSE TUMBLEWEED · AIWS RETRO"
        font.family: root.mono; font.pixelSize: Math.round(root.px * 0.8); color: root.dim
    }
    Row {
        id: keys
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: root.px }
        spacing: Math.round(root.px * 0.5)
        readonly property real slot: (width - spacing * 7) / 8
        Repeater {
            model: root.softKeys
            delegate: Rectangle {
                required property var modelData
                required property int index
                width: keys.slot
                height: Math.round(root.px * 2.6)
                color: km.containsMouse && modelData[2] ? root.fg : "transparent"
                border.width: 1
                border.color: modelData[2] ? root.fg : root.faint
                Text {
                    anchors.centerIn: parent
                    horizontalAlignment: Text.AlignHCenter
                    text: "F" + (parent.index + 1) + (parent.modelData[0] ? "\n" + parent.modelData[0] : "")
                    lineHeight: 1.1
                    font.family: root.mono; font.pixelSize: Math.round(root.px * 0.75)
                    color: km.containsMouse && parent.modelData[2] ? root.bg : parent.modelData[2] ? root.fg : root.faint
                }
                MouseArea { id: km; anchors.fill: parent; hoverEnabled: true; onClicked: root.softKey(parent.index) }
            }
        }
    }
}
