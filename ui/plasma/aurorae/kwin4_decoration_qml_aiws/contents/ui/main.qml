import QtQuick
import org.kde.kwin.decoration

Decoration {
    id: root
    alpha: true

    DecorationOptions {
        id: options
        deco: decoration
    }

    readonly property color geeko: "#8ce032"
    readonly property color geekoMid: "#5ea31c"
    readonly property color frameInactive: "#2a332c"
    readonly property color titleTop: decoration.client.active ? "#2b362f" : "#1a211c"
    readonly property color titleBot: decoration.client.active ? "#1a211c" : "#121714"
    readonly property color titleLine: decoration.client.active ? "#3d5c28" : "#243028"
    readonly property color titleText: decoration.client.active ? "#8ce032" : "#93a197"
    readonly property int frameW: decoration.client.maximized ? 0 : 1
    // Mock .win-titlebar is padding 6px + 20px buttons. Extra top pad keeps
    // min/max/close out of the 1px geeko frame and the 4px corner radius.
    readonly property int barH: 32
    readonly property int buttonSize: 20

    function applyBorders() {
        borders.setBorders(root.frameW)
        borders.setTitle(root.barH + root.frameW)
        maximizedBorders.setAllBorders(0)
        maximizedBorders.setTitle(root.barH)
        padding.setAllBorders(0)
        extendedBorders.setAllBorders(0)
    }

    Component.onCompleted: applyBorders()
    onBarHChanged: applyBorders()
    onFrameWChanged: applyBorders()

    Connections {
        target: decoration.client
        function onMaximizedChanged() { root.applyBorders() }
    }

    Rectangle {
        id: frame
        anchors.fill: parent
        radius: decoration.client.maximized ? 0 : 4
        color: "transparent"
        border.width: root.frameW
        border.color: decoration.client.active ? root.geekoMid : root.frameInactive
        // clip:true plus radius 4 was slicing the min/max/close buttons
        clip: false

        Rectangle {
            id: titleBar
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.leftMargin: root.frameW
            anchors.rightMargin: root.frameW
            anchors.topMargin: root.frameW
            height: root.barH
            topLeftRadius: decoration.client.maximized ? 0 : 3
            topRightRadius: decoration.client.maximized ? 0 : 3
            gradient: Gradient {
                GradientStop { position: 0.0; color: root.titleTop }
                GradientStop { position: 1.0; color: root.titleBot }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: root.titleLine
            }

            Item {
                id: titleRow
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 8
                anchors.topMargin: 6
                anchors.bottomMargin: 6

                ButtonGroup {
                    id: leftButtonGroup
                    spacing: 4
                    height: root.buttonSize
                    explicitSpacer: root.buttonSize
                    menuButton: menuButtonComponent
                    appMenuButton: appMenuButtonComponent
                    minimizeButton: minimizeButtonComponent
                    maximizeButton: maximizeButtonComponent
                    keepBelowButton: keepBelowButtonComponent
                    keepAboveButton: keepAboveButtonComponent
                    helpButton: helpButtonComponent
                    shadeButton: shadeButtonComponent
                    allDesktopsButton: stickyButtonComponent
                    closeButton: closeButtonComponent
                    buttons: options.titleButtonsLeft
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left
                }

                Text {
                    id: caption
                    textFormat: Text.PlainText
                    text: decoration.client.caption
                    color: root.titleText
                    elide: Text.ElideMiddle
                    font.family: "Noto Sans"
                    font.pixelSize: 12
                    font.weight: Font.DemiBold
                    renderType: Text.NativeRendering
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: leftButtonGroup.right
                    anchors.right: rightButtonGroup.left
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                }

                ButtonGroup {
                    id: rightButtonGroup
                    spacing: 4
                    height: root.buttonSize
                    explicitSpacer: root.buttonSize
                    menuButton: menuButtonComponent
                    appMenuButton: appMenuButtonComponent
                    minimizeButton: minimizeButtonComponent
                    maximizeButton: maximizeButtonComponent
                    keepBelowButton: keepBelowButtonComponent
                    keepAboveButton: keepAboveButtonComponent
                    helpButton: helpButtonComponent
                    shadeButton: shadeButtonComponent
                    allDesktopsButton: stickyButtonComponent
                    closeButton: closeButtonComponent
                    buttons: options.titleButtonsRight
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.right: parent.right
                }

                Component.onCompleted: decoration.installTitleItem(titleRow)
            }
        }
    }

    Component { id: minimizeButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonMinimize; size: root.buttonSize } }
    Component { id: maximizeButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonMaximizeRestore; size: root.buttonSize } }
    Component { id: closeButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonClose; size: root.buttonSize } }
    Component { id: keepBelowButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonKeepBelow; size: root.buttonSize } }
    Component { id: keepAboveButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonKeepAbove; size: root.buttonSize } }
    Component { id: helpButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonQuickHelp; size: root.buttonSize } }
    Component { id: shadeButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonShade; size: root.buttonSize } }
    Component { id: stickyButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonOnAllDesktops; size: root.buttonSize } }
    Component { id: appMenuButtonComponent; AiwsButton { buttonType: DecorationOptions.DecorationButtonApplicationMenu; size: root.buttonSize } }
    Component {
        id: menuButtonComponent
        MenuButton {
            width: root.buttonSize
            height: root.buttonSize
        }
    }
}
