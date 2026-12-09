/*
 * AIWS Retro: the lock screen (kscreenlocker loads it from the running shell package;
 * openSUSE Plasma keeps its own). If this ever fails to load, kscreenlocker shows its
 * built-in lock screen instead: nobody is ever locked out.
 *
 * PAM through kscreenlocker's `authenticator`, the way Plasma's own lock screen does:
 * startAuthenticating() on every key press, click and every few seconds (the greeter
 * sets up its authenticators asynchronously; calling again is harmless); a password
 * prompt (promptForSecret) is answered with respond();
 * succeeded() unlocks: at once after a password, after Enter for a passwordless account;
 * failed(0) is a wrong password: say so, start again.
 */
import QtQuick
import QtQuick.Effects
import org.kde.kirigami as Kirigami

FocusScope {
    id: root
    focus: true

    // what kscreenlocker's greeter expects of a lock screen's root item
    property bool debug: false
    property string notification
    signal clearPassword()
    signal notificationRepeated()
    property bool viewVisible: false
    implicitWidth: 800
    implicitHeight: 600

    readonly property color fg: Kirigami.Theme.textColor
    readonly property color bg: Kirigami.Theme.backgroundColor
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.55)
    readonly property color amber: Kirigami.Theme.neutralTextColor
    readonly property color red: Kirigami.Theme.negativeTextColor
    readonly property string mono: Kirigami.Theme.defaultFont.family
    readonly property string head: "MxPlus IBM BIOS"
    readonly property int px: Math.max(14, Math.round(Math.min(width, height) / 42))

    property bool asking: false        // PAM has asked for a password (this lock)
    property bool waiting: false       // ... and is waiting for the answer right now
    property bool ready: false         // passwordless: unlocked by PAM, Enter to go
    property bool havePending: false   // typed before PAM asked: answered when it does
    property string pending: ""
    property var now: new Date()

    // start a PAM conversation unless one is running (the greeter ignores a second one,
    // and sets its authenticators up asynchronously, so this is called often)
    function begin() {
        if (!ready && !waiting && !authenticator.busy) authenticator.startAuthenticating()
    }
    function answer() {
        if (havePending && waiting && !authenticator.inPasswordDelay) {
            waiting = false
            havePending = false
            authenticator.respond(pending)
            pending = ""
        }
    }
    function submit() {
        if (ready) { Qt.quit(); return }
        pending = input.text
        havePending = true
        input.text = ""
        root.notification = ""
        begin()
        answer()
    }

    Connections {
        target: authenticator
        function onSucceeded() {
            authenticator.stopAuthenticating()
            if (authenticator.hadPrompt) Qt.quit()
            else { root.ready = true; root.asking = false }
        }
        function onFailed(kind) {
            if (kind != 0) return                      // fingerprint and the like
            root.notification = "ACCESS DENIED"
            root.waiting = false
            root.havePending = false
            root.pending = ""
            input.text = ""
        }
        function onPromptForSecretChanged() {
            if (authenticator.promptForSecret.length > 0) {
                root.asking = true
                root.waiting = true
                input.forceActiveFocus()
                root.answer()
            }
        }
        function onInPasswordDelayChanged() { root.answer() }
        function onErrorMessageChanged() { if (authenticator.errorMessage) root.notification = authenticator.errorMessage.toUpperCase() }
        function onInfoMessageChanged() { if (authenticator.infoMessage) root.notification = authenticator.infoMessage.toUpperCase() }
    }
    onClearPassword: input.text = ""
    onViewVisibleChanged: if (viewVisible) input.forceActiveFocus()
    Component.onCompleted: input.forceActiveFocus()
    Timer { interval: 400; running: true; onTriggered: { input.forceActiveFocus(); root.begin() } }
    // like Plasma's lock screen: keep a PAM conversation going while the screen is locked
    // (after a wrong password the last one has to finish first)
    Timer { interval: 700; running: !root.ready && !root.waiting; repeat: true; onTriggered: root.begin() }
    // typing always reaches the prompt, even before it has the keyboard focus
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) { root.submit(); event.accepted = true }
        else if (event.key === Qt.Key_Backspace) { input.text = input.text.slice(0, -1); event.accepted = true }
        else if (event.text.length && event.text.charCodeAt(0) >= 32) { input.text += event.text; event.accepted = true }
        input.forceActiveFocus()
        root.begin()
    }

    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.now = new Date() }
    // like Plasma's lock screen: keep (re)starting PAM while the screen is locked
    Timer { interval: 5000; running: !root.ready && !authenticator.unlocked; repeat: true; onTriggered: root.begin() }

    Rectangle { anchors.fill: parent; color: root.bg }
    // a faint raster, like the tube
    Column {
        anchors.fill: parent
        clip: true
        Repeater {
            model: Math.ceil(root.height / 3)
            Rectangle { width: root.width; height: 3; color: index % 2 ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.025) : "transparent" }
        }
    }

    MouseArea { anchors.fill: parent; onClicked: { input.forceActiveFocus(); root.begin() } }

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
                text: "SYSTEM\nLOCKED"
                lineHeight: 0.95
                font.family: root.head; font.pixelSize: Math.round(root.px * 4.2)
                color: root.fg
            }
            Column {
                width: parent.width
                spacing: 0
                Repeater {
                    model: ["#e8423f", "#f08a24", "#f5c518", "#3dbb4c", "#2f8fe0"]
                    Rectangle { width: parent.width; height: Math.max(3, Math.round(root.px * 0.28)); color: modelData }
                }
            }
        }
        Text {
            text: "AIWS RETRO WORKSTATION\n" + (root.ready ? "READY." : root.asking ? "PLEASE ENTER YOUR PASSWORD." : "PRESS ENTER TO CONTINUE.")
            font.family: root.mono; font.pixelSize: root.px; color: root.dim
            lineHeight: 1.3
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
                Text {
                    text: "LOGIN: " + (typeof kscreenlocker_userName !== "undefined" ? kscreenlocker_userName : "")
                    font.family: "Mx437 IBM VGA 8x16"; font.pixelSize: 32; color: root.fg
                }
                Row {
                    spacing: Math.round(root.px * 0.5)
                    Text {
                        text: root.ready ? "UNLOCK? PRESS ENTER" : root.asking ? "PASSWORD:" : "> "
                        font.family: "Mx437 IBM VGA 8x16"; font.pixelSize: 32; color: root.fg
                    }
                    TextInput {
                        id: input
                        width: root.ready ? 1 : block.width * 0.5     // keeps the keyboard when ready
                        echoMode: TextInput.Password
                        passwordCharacter: "*"
                        font.family: root.mono; font.pixelSize: root.px
                        color: root.fg
                        focus: true
                        cursorDelegate: Rectangle {
                            width: Math.round(root.px * 0.6); color: root.fg
                            SequentialAnimation on opacity {
                                loops: Animation.Infinite; running: input.activeFocus
                                NumberAnimation { to: 0; duration: 0 } PauseAnimation { duration: 530 }
                                NumberAnimation { to: 1; duration: 0 } PauseAnimation { duration: 530 }
                            }
                        }
                        onAccepted: root.submit()
                        Keys.onPressed: event => {
                            if (root.ready && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space)) {
                                Qt.quit(); event.accepted = true
                            } else {
                                root.begin()
                            }
                        }
                    }
                }
            }
        }
        Text {
            visible: root.notification.length > 0
            text: "! " + root.notification
            font.family: root.mono; font.pixelSize: root.px; font.bold: true
            color: root.notification === "ACCESS DENIED" ? root.red : root.amber
        }
    }

    Text {
        anchors { right: parent.right; bottom: parent.bottom; margins: root.px }
        text: "OPENSUSE TUMBLEWEED · AIWS"
        font.family: root.mono; font.pixelSize: Math.round(root.px * 0.75); color: root.dim
    }
}
