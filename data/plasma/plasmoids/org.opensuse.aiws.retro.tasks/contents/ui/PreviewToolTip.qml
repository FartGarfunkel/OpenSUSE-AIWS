/*
 * Hover preview in the shape of Plasma's own Task Manager window previews
 * (plasma-desktop applets/taskmanager/qml/ToolTipInstance.qml, Plasma 6.8):
 * the name as a level-3 heading, up to two dimmed lines, then a thumbnail with a
 * drop shadow, Kirigami.Units.gridUnit * 16 wide. The thumbnail is live (PipeWire,
 * like task previews) when a window is given, otherwise a picture.
 */
import QtQuick
import QtQuick.Layouts
import Qt5Compat.GraphicalEffects as GE
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: card

    property string heading: ""
    property string line1: ""
    property string line2: ""
    property string winUuid: ""       // live thumbnail of this window
    property url image: ""            // or this picture
    readonly property int inset: Kirigami.Units.smallSpacing * 2
    // the tooltip is on screen: only then stream the window's live picture (an always-on
    // screencast cost CPU and flooded the journal with "Window not available")
    readonly property bool shown: card.Window.window !== null && card.Window.window.visible
    readonly property bool liveReady: liveLoader.item !== null && liveLoader.item.ready === true
    readonly property bool hasThumb: liveReady || (card.image.toString() !== "" && still.status === Image.Ready)

    width: Kirigami.Units.gridUnit * 16
    spacing: Kirigami.Units.smallSpacing

    ColumnLayout {
        spacing: 0
        Layout.fillWidth: true
        Layout.leftMargin: card.inset
        Layout.rightMargin: card.inset
        Layout.topMargin: card.inset
        Layout.bottomMargin: card.hasThumb ? 0 : card.inset
        Kirigami.Heading {
            level: 3
            text: card.heading
            Layout.fillWidth: true
            maximumLineCount: 1
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
        PlasmaComponents3.Label {
            text: card.line1
            visible: text !== ""
            Layout.fillWidth: true
            opacity: 0.75
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
        PlasmaComponents3.Label {
            text: card.line2
            visible: text !== ""
            Layout.fillWidth: true
            opacity: 0.75
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
    }

    Item {
        id: thumb
        Layout.fillWidth: true
        Layout.preferredHeight: Kirigami.Units.gridUnit * 8
        visible: card.winUuid !== "" || card.image.toString() !== ""
        clip: true

        // in a Loader, like the Task Manager: PipeWire may be unavailable
        Loader {
            id: liveLoader
            anchors.fill: parent
            anchors.margins: card.inset
            active: card.winUuid !== "" && card.shown
            asynchronous: true
            source: "LiveThumbnail.qml"
            onLoaded: item.uuid = Qt.binding(() => card.winUuid)
        }
        Image {
            id: still
            anchors.fill: parent
            anchors.margins: card.inset
            visible: !card.liveReady && status === Image.Ready
            source: card.image
            fillMode: Image.PreserveAspectFit
            asynchronous: true
            cache: false
            sourceSize.width: 512
        }
        Loader {
            active: card.hasThumb
            asynchronous: true
            anchors.fill: card.liveReady ? liveLoader : still
            sourceComponent: GE.DropShadow {
                horizontalOffset: 0
                verticalOffset: 3
                radius: 8
                samples: Math.round(radius * 1.5)
                color: "Black"
                source: card.liveReady ? liveLoader.item : still
            }
        }
    }
}
