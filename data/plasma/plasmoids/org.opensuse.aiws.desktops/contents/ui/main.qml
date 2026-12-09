/*
 * Desktops (compact): the virtual desktops as small screens in a 2 x 2 grid (default) or
 * in one row, the way Omarchy's bar shows its workspaces, instead of the stock pager's
 * big grid with window outlines.
 * Styles (right-click > Configure, the AIWS Control Center, or
 * `aiws desktop desktops boxes|dots|numbers|pager`):
 *   boxes    small screens in a row (default, no numbers)
 *   dots     a pill for the current desktop, a dot for each other one
 *   numbers  1 2 3 4, like Omarchy's Waybar
 *   retro    numbered boxes, the current one lit (AIWS Retro's bar)
 * Desktops with windows on them stand out; click one to go there, scroll to move
 * along; hovering one lists its windows.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.kirigami as Kirigami
import org.kde.taskmanager as TaskManager
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root

    readonly property string style: Plasmoid.configuration.style || "boxes"
    readonly property real k: Math.max(0.4, (Plasmoid.configuration.scale || 100) / 100)
    // grid: two rows in a horizontal panel (two columns in a vertical one); row: one line
    readonly property bool gridMode: (Plasmoid.configuration.layout || "grid") === "grid" && vdi.numberOfDesktops > 2
    readonly property color accent: Kirigami.Theme.highlightColor
    readonly property color fg: Kirigami.Theme.textColor
    property var windows: ({})          // desktop id -> window titles on it

    preferredRepresentation: compactRepresentation
    fullRepresentation: Item {}
    // each desktop has its own tooltip (below); none for the widget as a whole
    toolTipMainText: ""
    toolTipSubText: ""
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground

    TaskManager.VirtualDesktopInfo { id: vdi }

    TaskManager.TasksModel {
        id: tasks
        groupMode: TaskManager.TasksModel.GroupDisabled
        filterByVirtualDesktop: false
        filterByScreen: false
        filterByActivity: false
        filterMinimized: false
    }

    Instantiator {
        id: inst
        model: Plasmoid.configuration.showOccupied ? tasks : null
        delegate: QtObject {
            required property var model
            readonly property var desks: model.VirtualDesktops
            readonly property bool everywhere: model.IsOnAllVirtualDesktops === true
            readonly property string title: model.display || ""
            onDesksChanged: recount.restart()
            onEverywhereChanged: recount.restart()
            onTitleChanged: recount.restart()
        }
        onObjectAdded: recount.restart()
        onObjectRemoved: recount.restart()
        onModelChanged: recount.restart()
    }

    Timer {
        id: recount
        interval: 120
        onTriggered: {
            const m = {}
            for (let i = 0; i < inst.count; i++) {
                const o = inst.objectAt(i)
                // a window pinned to every desktop doesn't make each one "busy"
                if (!o || o.everywhere || !o.desks) continue
                for (const d of o.desks) {
                    const key = String(d)
                    if (!m[key]) m[key] = []
                    m[key].push(o.title)
                }
            }
            root.windows = m
        }
    }

    function indexOfCurrent() {
        const ids = vdi.desktopIds
        for (let i = 0; i < ids.length; i++)
            if (String(ids[i]) === String(vdi.currentDesktop)) return i
        return 0
    }

    // KWin does the switch (VirtualDesktopInfo.requestActivate is not callable from QML)
    function activate(i) {
        DBus.SessionBus.asyncCall({service: "org.kde.KWin", path: "/KWin", iface: "org.kde.KWin",
                                   member: "setCurrentDesktop", arguments: [i + 1], signature: "(i)"})
    }

    function step(d) {
        const n = vdi.desktopIds.length
        if (!n) return
        let i = indexOfCurrent() + d
        if (i < 0 || i >= n) {
            if (!vdi.navigationWrappingAround) return
            i = (i + n) % n
        }
        activate(i)
    }

    compactRepresentation: MouseArea {
        id: area
        readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
        readonly property real thick: Math.min(vertical ? width : height, Kirigami.Units.gridUnit * 2.5)
        // one unit everything is sized from: the panel thickness, then the Size option
        // (two rows share the thickness in the grid)
        readonly property int u: Math.max(4, Math.round(thick * root.k * (!root.gridMode ? 0.42
                                                     : root.style === "numbers" ? 0.27
                                                     : root.style === "retro" ? 0.33 : 0.36)))
        readonly property int gap: root.style === "dots" ? Math.max(3, Math.round(u * 0.35))
                                                         : Math.max(2, Math.round(u * 0.22))
        property real wheelAcc: 0

        Layout.minimumWidth: vertical ? -1 : grid.implicitWidth + gap * 2
        Layout.preferredWidth: vertical ? -1 : grid.implicitWidth + gap * 2
        Layout.maximumWidth: vertical ? -1 : grid.implicitWidth + gap * 2
        Layout.minimumHeight: vertical ? grid.implicitHeight + gap * 2 : -1
        Layout.preferredHeight: vertical ? grid.implicitHeight + gap * 2 : -1
        Layout.maximumHeight: vertical ? grid.implicitHeight + gap * 2 : -1

        onWheel: wheel => {
            wheelAcc += wheel.angleDelta.y !== 0 ? wheel.angleDelta.y : -wheel.angleDelta.x
            while (wheelAcc >= 120) { wheelAcc -= 120; root.step(-1) }
            while (wheelAcc <= -120) { wheelAcc += 120; root.step(1) }
        }

        Grid {
            id: grid
            anchors.centerIn: parent
            columns: area.vertical ? (root.gridMode ? 2 : 1)
                   : root.gridMode ? Math.ceil(vdi.numberOfDesktops / 2) : Math.max(1, vdi.numberOfDesktops)
            spacing: area.gap
            verticalItemAlignment: Grid.AlignVCenter
            horizontalItemAlignment: Grid.AlignHCenter

            Repeater {
                model: vdi.desktopIds

                delegate: PlasmaCore.ToolTipArea {
                    id: cell
                    required property var modelData
                    required property int index
                    readonly property bool current: String(modelData) === String(vdi.currentDesktop)
                    readonly property var wins: root.windows[String(modelData)] || []
                    readonly property bool busy: wins.length > 0
                    readonly property bool hot: mouse.containsMouse
                    readonly property int u: area.u

                    mainText: vdi.desktopNames[index] || i18n("Desktop %1", index + 1)
                    subText: !Plasmoid.configuration.showOccupied ? ""
                           : busy ? wins.slice(0, 8).join("\n") + (wins.length > 8 ? "\n…" : "")
                           : i18n("No windows")
                    location: Plasmoid.location

                    width: root.style === "dots" ? (current ? Math.round(u * 1.15) * 2 : Math.round(u * 0.55))
                         : root.style === "numbers" ? Math.max(Math.round(u * 1.5), num.implicitWidth + Math.round(u * 0.6))
                         : root.style === "retro" ? Math.round(u * 1.45)
                         : Math.round(u * 1.55)
                    height: root.style === "dots" ? Math.round(u * 0.55)
                          : root.style === "numbers" ? Math.round(u * 1.6)
                          : root.style === "retro" ? Math.round(u * 1.2)
                          : u
                    readonly property bool retro: root.style === "retro"
                    Behavior on width { enabled: !cell.retro; NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.OutCubic } }

                    // boxes and dots
                    Rectangle {
                        visible: root.style !== "numbers"
                        anchors.fill: parent
                        radius: root.style === "dots" ? height / 2 : cell.retro ? 0 : Math.max(2, Math.round(cell.u * 0.18))
                        color: cell.current ? (cell.retro ? root.fg : root.accent)
                             : cell.retro ? (cell.hot ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.18) : "transparent")
                             : root.style === "dots" ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, cell.hot ? 0.85 : cell.busy ? 0.6 : 0.25)
                             : Qt.rgba(root.fg.r, root.fg.g, root.fg.b, cell.busy ? 0.26 : 0.07)
                        border.width: root.style === "dots" ? 0 : 1
                        border.color: cell.retro ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, cell.current || cell.busy || cell.hot ? 1 : 0.5)
                                    : cell.current ? Qt.lighter(root.accent, 1.2)
                                    : cell.hot ? root.accent
                                    : Qt.rgba(root.fg.r, root.fg.g, root.fg.b, cell.busy ? 0.5 : 0.28)
                        Behavior on color { enabled: !cell.retro; ColorAnimation { duration: Kirigami.Units.shortDuration } }
                    }

                    // numbers
                    Text {
                        id: num
                        visible: root.style === "numbers" || cell.retro
                        anchors.centerIn: parent
                        text: String(cell.index + 1)
                        font.pixelSize: Math.max(8, Math.round(cell.u * (cell.retro ? 0.9 : 0.95)))
                        font.family: Kirigami.Theme.defaultFont.family
                        font.bold: cell.current
                        color: cell.retro ? (cell.current ? Kirigami.Theme.backgroundColor
                                                          : Qt.rgba(root.fg.r, root.fg.g, root.fg.b, cell.busy || cell.hot ? 1 : 0.6))
                             : cell.current || cell.hot ? root.accent
                             : Qt.rgba(root.fg.r, root.fg.g, root.fg.b, cell.busy ? 0.95 : 0.45)
                    }
                    Rectangle {
                        visible: root.style === "numbers" && cell.current
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.bottom: parent.bottom
                        width: Math.round(parent.width * 0.6)
                        height: Math.max(2, Math.round(cell.u * 0.12))
                        radius: height / 2
                        color: root.accent
                    }

                    MouseArea {
                        id: mouse
                        // a little more than the drawing, so small dots are easy to hit
                        anchors.fill: parent
                        anchors.margins: -Math.round(area.gap / 2)
                        hoverEnabled: true
                        onClicked: root.activate(cell.index)
                    }
                }
            }
        }
    }
}
