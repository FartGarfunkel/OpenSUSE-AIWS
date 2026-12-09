/*
 * AIWS Retro: the login screen (SDDM), shown while AIWS Retro is your desktop.
 * WELCOME BACK! on a phosphor screen, laid out like the lock screen: LOGIN / PASSWORD, the desktop to start
 * (AIWS Retro, openSUSE Plasma, Hyprland...), sleep, restart, shut down.
 * Along the bottom, labelled soft keys like the AT&T UNIX PC's: press F1-F8 or click.
 * Plain QtQuick and SDDM's own API only.
 */
import QtQuick
import QtQuick.Effects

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

    // laid out like the lock screen (and drawn like the Control Center): date and time,
    // the heading, the stripe, two dim lines, one outlined box with LOGIN and PASSWORD
    component Btn: Rectangle {
        id: b
        property string label
        property bool on: true
        signal activated()
        implicitWidth: bt.implicitWidth + root.px * 1.6
        implicitHeight: Math.round(root.px * 2.4)
        color: bm.containsMouse && on ? root.fg : "transparent"
        border.width: 1
        border.color: on ? root.fg : root.faint
        Text {
            id: bt
            anchors.centerIn: parent
            text: b.label
            font.family: root.pixel; font.pixelSize: 16
            color: bm.containsMouse && b.on ? root.bg : b.on ? root.fg : root.faint
        }
        MouseArea { id: bm; anchors.fill: parent; hoverEnabled: true; onClicked: if (b.on) b.activated() }
    }

    Column {
        id: block
        anchors.centerIn: parent
        width: Math.min(root.width * 0.8, root.px * 46)
        spacing: Math.round(root.px * 0.8)

        Row {
            width: parent.width
            Text {
                width: parent.width / 2
                text: Qt.formatDate(root.now, "ddd MM/dd/yy").toUpperCase()
                font.family: root.head; font.pixelSize: root.px; color: root.fg
            }
            Text {
                width: parent.width / 2
                horizontalAlignment: Text.AlignRight
                text: Qt.formatTime(root.now, Qt.locale().timeFormat(Locale.ShortFormat))
                font.family: root.head; font.pixelSize: root.px; color: root.fg
            }
        }
        // the heading and the stripe glow like the Control Center's (phosphor bloom)
        Column {
            width: parent.width
            spacing: Math.round(root.px * 0.8)
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowColor: root.fg
                shadowBlur: 0.7
                shadowOpacity: 0.85
                shadowHorizontalOffset: 0
                shadowVerticalOffset: 0
                blurMax: 24
                autoPaddingEnabled: true
            }
            Text {
                text: "WELCOME\nBACK!"
                lineHeight: 0.95
                font.family: root.head; font.pixelSize: Math.round(root.px * 4.2)
                color: root.fg
            }
            Column {
                width: parent.width
                spacing: 0
                Repeater {
                    model: root.rainbow
                    Rectangle { width: parent.width; height: Math.max(3, Math.round(root.px * 0.28)); color: modelData }
                }
            }
        }
        Text {
            text: "AIWS RETRO WORKSTATION\nPLEASE LOGIN TO CONTINUE."
            lineHeight: 1.3
            font.family: root.mono; font.pixelSize: root.px; color: root.dim
        }

        component Field: Row {
            id: field
            property alias label: lab.text
            property alias input: inp
            spacing: Math.round(root.px * 0.5)
            Text {
                id: lab
                font.family: root.pixel; font.pixelSize: 32
                color: root.fg
            }
            TextInput {
                id: inp
                anchors.verticalCenter: lab.verticalCenter
                width: block.width - lab.implicitWidth - root.px * 2.6
                font.family: root.mono; font.pixelSize: root.px
                color: root.fg
                selectionColor: root.fg
                selectedTextColor: root.bg
                clip: true
                onAccepted: root.login()
                cursorDelegate: Rectangle {
                    width: Math.round(root.px * 0.6); color: root.fg
                    visible: inp.activeFocus
                    SequentialAnimation on opacity {
                        loops: Animation.Infinite; running: inp.activeFocus
                        NumberAnimation { to: 0; duration: 0 } PauseAnimation { duration: 530 }
                        NumberAnimation { to: 1; duration: 0 } PauseAnimation { duration: 530 }
                    }
                }
                MouseArea { anchors.fill: parent; onClicked: inp.forceActiveFocus() }
            }
        }

        Rectangle {                         // a card, like the Control Center's
            width: parent.width
            height: Math.round(root.px * 6.2)
            color: Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.05)
            border.width: 1
            border.color: Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.4)
            Column {
                anchors.fill: parent
                anchors.margins: Math.round(root.px * 0.8)
                spacing: Math.round(root.px * 0.5)
                Field {
                    id: userField
                    label: "LOGIN:"
                    Component.onCompleted: {
                        input.text = userModel.lastUser || (root.users.length ? root.users[0] : "")
                    }
                }
                Field { id: passField; label: "PASSWORD:"; input.echoMode: TextInput.Password; input.passwordCharacter: "*" }
            }
        }

        Row {
            spacing: Math.round(root.px * 0.6)
            Btn { label: "LOGIN ->"; onActivated: root.login() }
            Btn {
                label: "DESKTOP: " + (root.sessions[root.session] || "").toUpperCase() + "  (F1)"
                onActivated: root.session = (root.session + 1) % Math.max(1, sessionModel.count)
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

    Text {
        anchors { right: parent.right; bottom: keys.top; margins: root.px }
        text: (sddm.hostName ? sddm.hostName.toUpperCase() + " · " : "") + "OPENSUSE TUMBLEWEED · AIWS"
        font.family: root.mono; font.pixelSize: Math.round(root.px * 0.75); color: root.dim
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
                border.color: modelData[2] ? root.dim : Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.15)
                Text {
                    anchors.centerIn: parent
                    horizontalAlignment: Text.AlignHCenter
                    text: "F" + (parent.index + 1) + (parent.modelData[0] ? "\n" + parent.modelData[0] : "")
                    lineHeight: 1.05
                    font.family: root.pixel; font.pixelSize: 16
                    color: km.containsMouse && parent.modelData[2] ? root.bg : parent.modelData[2] ? root.fg : root.faint
                }
                MouseArea { id: km; anchors.fill: parent; hoverEnabled: true; onClicked: root.softKey(parent.index) }
            }
        }
    }
}
