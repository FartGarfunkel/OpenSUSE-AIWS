import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.kirigami as Kirigami

// The panel button: the AIWS Geeko with two status dots.
//   green (bottom right): a local model is loaded or an agent is running
//   amber (top right):    AIWS Core reports a problem or updates are pending
MouseArea {
    id: compact

    readonly property bool vertical: Plasmoid.formFactor === 3 /* PlasmaCore.Types.Vertical */
    Layout.minimumWidth: vertical ? Kirigami.Units.iconSizes.small : height
    Layout.minimumHeight: vertical ? width : Kirigami.Units.iconSizes.small

    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.MiddleButton
    property bool wasExpanded: false
    onPressed: mouse => { wasExpanded = root.expanded }
    onClicked: mouse => {
        if (mouse.button === Qt.MiddleButton) root.launchDefault()
        else root.expanded = !wasExpanded
    }

    Kirigami.Icon {
        id: icon
        anchors.fill: parent
        anchors.margins: Math.round(Math.min(parent.width, parent.height) * 0.06)
        source: Qt.resolvedUrl("../images/aiws-start.png")
        fallback: "aiws"
        active: compact.containsMouse
    }

    component Dot: Rectangle {
        width: Math.max(6, Math.round(Math.min(compact.width, compact.height) * 0.3))
        height: width
        radius: width / 2
        border.width: Math.max(1, Math.round(width / 6))
        border.color: Kirigami.Theme.backgroundColor
    }

    Dot {
        visible: root.active
        color: root.pal.accent
        anchors.right: icon.right
        anchors.bottom: icon.bottom
        anchors.rightMargin: -Math.round(width * 0.15)
        anchors.bottomMargin: -Math.round(width * 0.15)
        SequentialAnimation on opacity {
            running: root.active
            loops: Animation.Infinite
            NumberAnimation { to: 0.55; duration: 1400; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1.0; duration: 1400; easing.type: Easing.InOutSine }
        }
    }

    Dot {
        visible: root.attention
        color: root.pal.amber
        anchors.right: icon.right
        anchors.top: icon.top
        anchors.rightMargin: -Math.round(width * 0.15)
        anchors.topMargin: -Math.round(width * 0.15)
    }
}
