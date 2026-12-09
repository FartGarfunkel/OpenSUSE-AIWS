/*
 * Hover preview in the shape of Plasma's own Task Manager window previews
 * (plasma-desktop applets/taskmanager/qml/ToolTipInstance.qml, Plasma 6.8):
 * the name as a level-3 heading, up to two dimmed lines, then a thumbnail with a
 * drop shadow, Kirigami.Units.gridUnit * 16 wide. The thumbnail is live (PipeWire,
 * like task previews) when a window is given, otherwise a picture - or, given a
 * `panel`, a live miniature of that item (the AIWS panel clicking opens).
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
    property Component panel: null    // or a live miniature of this (drawn, not clickable)
    property real panelWidth: Kirigami.Units.gridUnit * 24
    property real panelHeight: Kirigami.Units.gridUnit * 34
    readonly property int inset: Kirigami.Units.smallSpacing * 2
    // the tooltip is on screen: only then stream the window's live picture (an always-on
    // screencast cost CPU and flooded the journal with "Window not available")
    readonly property bool shown: card.Window.window !== null && card.Window.window.visible
    readonly property bool liveReady: liveLoader.item !== null && liveLoader.item.ready === true
    readonly property bool hasThumb: card.panel === null && (liveReady || (card.image.toString() !== "" && still.status === Image.Ready))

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

    // the panel itself, scaled to the tooltip's width (only while the tooltip shows)
    Item {
        id: mini
        visible: card.panel !== null
        Layout.fillWidth: true
        Layout.leftMargin: card.inset
        Layout.rightMargin: card.inset
        Layout.bottomMargin: card.inset
        readonly property real k: width / Math.max(1, card.panelWidth)
        Layout.preferredHeight: Math.round(card.panelHeight * k)
        clip: true
        Loader {
            active: card.panel !== null && card.shown
            sourceComponent: card.panel
            width: card.panelWidth
            height: card.panelHeight
            scale: mini.k
            transformOrigin: Item.TopLeft
            enabled: false
        }
    }

    Item {
        id: thumb
        Layout.fillWidth: true
        Layout.preferredHeight: Kirigami.Units.gridUnit * 8
        visible: card.panel === null && (card.winUuid !== "" || card.image.toString() !== "")
        clip: true

        // in a Loader, like the Task Manager: PipeWire may be unavailable
        Loader {
            id: liveLoader
            anchors.fill: parent
            anchors.margins: card.inset
            active: card.panel === null && card.winUuid !== "" && card.shown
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
