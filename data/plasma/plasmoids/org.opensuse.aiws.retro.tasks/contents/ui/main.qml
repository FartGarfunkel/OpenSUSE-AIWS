/*
 * AIWS Retro: the task bar. Pinned apps are phosphor line icons in small boxes; open
 * windows are text buttons with their titles, the active one in inverse video, a
 * minimized one dim, one asking for attention in amber.
 * Click: bring up / minimize. Middle click: another window. Right click: the menu.
 * Hover: a window's live preview, like Plasma's Task Manager (PreviewToolTip.qml); a
 * pinned app's name.
 * Windows and launchers come from KDE's task manager library (org.kde.taskmanager),
 * like Plasma's own task bars.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.extras as PlasmaExtras
import org.kde.kirigami as Kirigami
import org.kde.taskmanager as TaskManager

PlasmoidItem {
    id: root

    readonly property color fg: Kirigami.Theme.textColor
    readonly property color bg: Kirigami.Theme.backgroundColor
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.55)
    readonly property color amber: Kirigami.Theme.neutralTextColor
    readonly property string mono: Kirigami.Theme.defaultFont.family

    preferredRepresentation: fullRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    Plasmoid.constraintHints: Plasmoid.CanFillArea
    Layout.fillWidth: true
    Layout.fillHeight: true

    TaskManager.VirtualDesktopInfo { id: vdi }
    TaskManager.ActivityInfo { id: activityInfo }

    TaskManager.TasksModel {
        id: tasksModel
        sortMode: TaskManager.TasksModel.SortManual
        groupMode: TaskManager.TasksModel.GroupDisabled
        separateLaunchers: true
        launchInPlace: false
        virtualDesktop: vdi.currentDesktop
        activity: activityInfo.currentActivity
        screenGeometry: Plasmoid.containment.screenGeometry
        filterByVirtualDesktop: Plasmoid.configuration.showOnlyCurrentDesktop
        filterByScreen: Plasmoid.configuration.showOnlyCurrentScreen
        filterByActivity: true
        launcherList: Plasmoid.configuration.launchers
        onLauncherListChanged: {
            if (JSON.stringify(launcherList) !== JSON.stringify(Plasmoid.configuration.launchers))
                Plasmoid.configuration.launchers = launcherList
        }
    }

    // the bar's phosphor line icons (AIWS-Retro icon theme, also in hicolor)
    function symbolic(appId) {
        const a = (appId || "").toLowerCase()
        const map = [
            [/konsole|kitty|terminal|alacritty|foot|wezterm|ghostty|yakuake/, "terminal"],
            [/dolphin|nautilus|nemo|thunar|filemanager|files/, "folder"],
            [/firefox|vivaldi|chrom|zen|brave|browser|falkon|epiphany|librewolf|opera/, "browser"],
            [/systemsettings|kcm|settings|control-center|control/, "settings"],
            [/discover|myrlyn|software|yast/, "software"],
            [/steam|lutris|heroic|game|retroarch/, "games"],
            [/code|zed|cursor|kate|kwrite|editor|gedit|vim/, "editor"],
            [/spotify|elisa|music|rhythmbox|strawberry|amarok/, "music"],
            [/vlc|mpv|haruna|video|totem|celluloid|kdenlive/, "video"],
            [/thunderbird|kmail|mail|evolution|geary/, "mail"],
            [/gimp|krita|inkscape|blender|okular|gwenview|image|photo/, "image"],
            [/messages|kdeconnect|phone/, "phone"],
            [/libreoffice|calligra|office|writer|calc/, "document"],
            [/aiws|claude|chat|agent|grok|gpt/, "chat"]]
        for (const m of map) if (m[0].test(a)) return "aiws-retro-" + m[1]
        return "aiws-retro-app"
    }

    function index(i) { return tasksModel.makeModelIndex(i) }
    function clicked(i, launcher, active) {
        if (launcher) tasksModel.requestActivate(index(i))           // starts it
        else if (active) tasksModel.requestToggleMinimized(index(i))
        else tasksModel.requestActivate(index(i))
    }

    RowLayout {
        id: bar
        anchors.fill: parent
        spacing: Math.round(parent.height * 0.14)
        readonly property int boxH: Math.round(height * 0.72)
        readonly property int px: Math.max(10, Math.round(height * 0.36))
        readonly property int windows: Math.max(1, tasksModel.count - launcherCount)
        property int launcherCount: 0
        readonly property real buttonW: Math.max(8 * 6, Math.min(8 * (Plasmoid.configuration.maxButtonChars || 22) + 16,
                                                                 (width - launcherCount * (boxH + spacing)) / windows - spacing))

        Repeater {
            id: rep
            model: tasksModel
            onCountChanged: recount.restart()

            delegate: Item {
                id: task
                required property var model
                required property int index
                readonly property bool launcher: model.IsLauncher === true
                readonly property bool active: model.IsActive === true
                readonly property bool minimized: model.IsMinimized === true
                readonly property bool attention: model.IsDemandingAttention === true
                readonly property bool starting: model.IsStartup === true
                readonly property bool hot: mouse.containsMouse
                Layout.preferredWidth: launcher ? bar.boxH : bar.buttonW
                Layout.preferredHeight: bar.boxH
                Layout.alignment: Qt.AlignVCenter

                Rectangle {
                    anchors.fill: parent
                    color: task.active && !task.launcher ? root.fg
                         : task.hot ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.16) : "transparent"
                    border.width: 1
                    border.color: task.attention ? root.amber : task.minimized || task.starting ? root.dim : root.fg
                }
                Kirigami.Icon {
                    visible: task.launcher
                    anchors.centerIn: parent
                    width: Math.round(bar.boxH * 0.62)
                    height: width
                    source: root.symbolic(task.model.AppId)
                    fallback: "aiws-retro-app"
                    isMask: true
                    color: root.fg
                }
                Text {
                    visible: !task.launcher
                    anchors.fill: parent
                    anchors.leftMargin: Math.round(bar.px * 0.6)
                    anchors.rightMargin: Math.round(bar.px * 0.6)
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    text: task.starting ? (task.model.AppName || "STARTING") + "..."
                                        : (task.model.display || task.model.AppName || "")
                    font.family: "Mx437 IBM VGA 8x16"     // the era's VGA font, sharp at 16 px
                    font.pixelSize: 16
                    color: task.active ? root.bg : task.attention ? root.amber : task.minimized || task.starting ? root.dim : root.fg
                }
                // a window's preview: its app, its title and a live picture of it (PipeWire, like
                // the Task Manager's); made here, shown only while the tooltip is up
                readonly property var winIds: task.model.WinIdList || []
                property Item preview: PreviewToolTip {
                    heading: task.model.AppName || task.model.display || ""
                    line1: task.model.display !== task.model.AppName ? (task.model.display || "") : ""
                    winUuid: task.winIds.length > 0 ? String(task.winIds[0]) : ""
                }
                // the tooltip wraps the button's mouse area, as libplasma means it (and like the
                // tray's icons): it gets the hover, hides on a click, the click goes to the button
                PlasmaCore.ToolTipArea {
                    anchors.fill: parent
                    location: Plasmoid.location
                    mainItem: task.launcher || task.starting ? null : task.preview
                    mainText: task.model.AppName || task.model.display || ""
                    subText: task.launcher ? "Click: start" : task.starting ? "Starting..." : ""
                    MouseArea {
                        id: mouse
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
                        onClicked: event => {
                            if (event.button === Qt.MiddleButton) tasksModel.requestNewInstance(root.index(task.index))
                            else if (event.button === Qt.RightButton) { menu.task = task; menu.visualParent = task; menu.openRelative() }
                            else root.clicked(task.index, task.launcher, task.active)
                        }
                    }
                }
            }
        }
        Item { Layout.fillWidth: true }
    }

    Timer {
        id: recount
        interval: 50
        onTriggered: {
            let n = 0
            for (let i = 0; i < rep.count; i++) {
                const it = rep.itemAt(i)
                if (it && it.launcher) n++
            }
            bar.launcherCount = n
        }
    }

    PlasmaExtras.Menu {
        id: menu
        property var task: null
        placement: PlasmaExtras.Menu.TopPosedLeftAlignedPopup
        readonly property bool isLauncher: !!task && task.launcher
        readonly property string url: task ? (task.model.LauncherUrlWithoutIcon || "") : ""
        readonly property bool pinned: !!url && tasksModel.launcherPosition(url) >= 0

        PlasmaExtras.MenuItem {
            text: "NEW WINDOW"
            onClicked: tasksModel.requestNewInstance(root.index(menu.task.index))
        }
        PlasmaExtras.MenuItem {
            visible: !menu.isLauncher
            text: menu.task && menu.task.minimized ? "RESTORE" : "MINIMIZE"
            onClicked: tasksModel.requestToggleMinimized(root.index(menu.task.index))
        }
        PlasmaExtras.MenuItem {
            visible: !menu.isLauncher
            text: "MAXIMIZE"
            onClicked: tasksModel.requestToggleMaximized(root.index(menu.task.index))
        }
        PlasmaExtras.MenuItem {
            visible: !!menu.url
            text: menu.pinned ? "UNPIN FROM BAR" : "PIN TO BAR"
            onClicked: menu.pinned ? tasksModel.requestRemoveLauncher(menu.url) : tasksModel.requestAddLauncher(menu.url)
        }
        PlasmaExtras.MenuItem {
            visible: !menu.isLauncher
            text: "CLOSE"
            onClicked: tasksModel.requestClose(root.index(menu.task.index))
        }
    }
}
