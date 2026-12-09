/*
 * AIWS Retro: the ☰ APPS launcher. A text menu like the workstations of the 80s and
 * 90s: sections on the left, apps on the right; type to search, arrows to move,
 * Enter to start, Esc to close; right-click an app for its actions, favourites, desktop, bar, edit and uninstall.
 * Favourites are yours to arrange: drag one up or down in FAVORITES (or Ctrl+Up / Ctrl+Down,
 * or MOVE UP / MOVE DOWN on the right-click menu); drag any app onto FAVORITES to add it.
 * The index is `aiws retro menu` (the installed .desktop files, read the way Plasma
 * reads them); apps start through `kstart --application` (Plasma's own launcher job).
 * Meta opens it (X-Plasma-Provides: org.kde.plasma.launchermenu).
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.plasma.extras as PlasmaExtras
import org.kde.kirigami as Kirigami
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root

    readonly property color fg: Kirigami.Theme.textColor
    readonly property color bg: Kirigami.Theme.backgroundColor
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.62)
    readonly property color faint: Qt.rgba(fg.r, fg.g, fg.b, 0.32)
    readonly property color amber: Kirigami.Theme.neutralTextColor
    readonly property string mono: Kirigami.Theme.defaultFont.family
    readonly property string pixel: "Mx437 IBM VGA 8x16"   // the era's VGA font, sharp at 16 px
    readonly property int px: Math.max(11, Kirigami.Theme.defaultFont.pixelSize > 0 ? Kirigami.Theme.defaultFont.pixelSize
                                                                                  : Math.round(Kirigami.Units.gridUnit * 0.72))
    readonly property var rainbow: ["#e8423f", "#f08a24", "#f5c518", "#3dbb4c", "#2f8fe0"]

    property var index: ({apps: [], sections: [], favorites: [], user: ""})
    property double loadedAt: 0
    property string section: "FAVORITES"
    property string query: ""
    readonly property var favorites: (Plasmoid.configuration.favorites || []).length ? Plasmoid.configuration.favorites
                                                                                   : (index.favorites || [])
    readonly property var sections: ["FAVORITES", "ALL"].concat(index.sections || [])
    readonly property var shown: filter(index, section, query, favorites)

    Plasmoid.icon: "application-menu"
    Plasmoid.title: "APPS"
    toolTipMainText: ""
    toolTipSubText: ""
    preferredRepresentation: compactRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground

    function filter(idx, sec, q, favs) {
        const apps = idx.apps || []
        q = q.trim().toLowerCase()
        if (q.length) {
            const words = q.split(/\s+/)
            const hits = []
            for (const a of apps) {
                const hay = (a.name + " " + a.generic + " " + a.keywords + " " + a.comment + " " + a.id).toLowerCase()
                if (!words.every(w => hay.indexOf(w) >= 0)) continue
                const n = a.name.toLowerCase()
                hits.push({a: a, s: n.startsWith(q) ? 0 : n.indexOf(q) >= 0 ? 1 : 2})
            }
            hits.sort((x, y) => x.s - y.s || x.a.name.localeCompare(y.a.name))
            return hits.map(x => x.a)
        }
        if (sec === "FAVORITES") {
            const byId = {}
            for (const a of apps) byId[a.id] = a
            return favs.map(id => byId[id]).filter(a => !!a)
        }
        if (sec === "ALL") return apps
        return apps.filter(a => a.section === sec)
    }

    P5Support.DataSource {
        id: exec
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            if (source.indexOf("aiws retro menu") === 0) {
                try {
                    root.index = JSON.parse(data.stdout)
                    root.loadedAt = Date.now()
                } catch (e) {}
            }
        }
    }
    property int seq: 0
    function run(cmd) { exec.connectSource(cmd + " #" + (++seq)) }
    function refresh(force) { if (force || Date.now() - loadedAt > 60000) exec.connectSource("aiws retro menu") }
    Component.onCompleted: refresh(true)

    function launch(app) {
        if (!app || !/^[A-Za-z0-9._@+-]+\.desktop$/.test(app.id)) return
        run("kstart --application " + app.id.replace(/\.desktop$/, ""))    // (with the suffix it waits forever)
        root.expanded = false
    }
    function isFavorite(id) { return favorites.indexOf(id) >= 0 }
    function isPinned(id) { return (index.pinned || []).indexOf(id) >= 0 }
    // the right-click menu's commands (aiws retro app ...): ids are checked here and there
    function appCommand(what, app, key) {
        if (!app || !/^[A-Za-z0-9._@+-]+\.desktop$/.test(app.id)) return
        if (key && !/^[A-Za-z0-9._-]+$/.test(key)) return
        run("aiws retro app " + what + " " + app.id + (key ? " " + key : ""))
        if (what === "pin" || what === "unpin") {
            const p = (index.pinned || []).filter(x => x !== app.id)
            if (what === "pin") p.push(app.id)
            const idx = Object.assign({}, index); idx.pinned = p; index = idx
        }
        if (what !== "pin" && what !== "unpin") root.expanded = false
    }
    function toggleFavorite(id) {
        const f = favorites.slice()
        const i = f.indexOf(id)
        if (i >= 0) f.splice(i, 1); else f.push(id)
        Plasmoid.configuration.favorites = f
    }
    // favourites in your order: move one before the favourite shown at slot `slot` (0 .. the
    // number shown; the number shown: to the end). Slots count what FAVORITES shows - an app
    // in the list but not installed keeps its place in the saved order
    function moveFavorite(id, slot) {
        const f = favorites.slice()
        const from = f.indexOf(id)
        if (from < 0) return
        const shownIds = filter(index, "FAVORITES", "", favorites).map(a => a.id)
        const before = slot < shownIds.length ? shownIds[slot] : ""
        if (before === id) return
        f.splice(from, 1)
        const at = before !== "" ? f.indexOf(before) : f.length
        f.splice(at < 0 ? f.length : at, 0, id)
        Plasmoid.configuration.favorites = f
    }
    function addFavorite(id) {
        if (!isFavorite(id)) Plasmoid.configuration.favorites = favorites.concat([id])
    }
    // a drag in the menu: the app being dragged, where it would land
    property string dragId: ""
    property int dropSlot: -1                    // FAVORITES: before this row (-1: nowhere)
    property bool dropOnFavorites: false         // over FAVORITES in the sections column
    readonly property bool arranging: section === "FAVORITES" && query === ""
    function power(what) {
        root.expanded = false
        if (what === "lock") {
            DBus.SessionBus.asyncCall({service: "org.freedesktop.ScreenSaver", path: "/ScreenSaver",
                                       iface: "org.freedesktop.ScreenSaver", member: "Lock"})
        } else if (what === "sleep") {
            DBus.SystemBus.asyncCall({service: "org.freedesktop.login1", path: "/org/freedesktop/login1",
                                      iface: "org.freedesktop.login1.Manager", member: "Suspend",
                                      arguments: [true], signature: "(b)"})
        } else if (what === "plasma") {
            run("aiws retro off --yes")
        } else {
            const member = {logout: "logout", restart: "logoutAndReboot", shutdown: "logoutAndShutdown"}[what]
            if (member) DBus.SessionBus.asyncCall({service: "org.kde.Shutdown", path: "/Shutdown",
                                                   iface: "org.kde.Shutdown", member: member})
        }
    }

    // ---- the button on the bar ------------------------------------------------
    compactRepresentation: MouseArea {
        id: btn
        hoverEnabled: true
        readonly property bool lit: containsMouse || root.expanded
        Layout.minimumWidth: label.implicitWidth + Math.round(height * 0.7)
        Layout.preferredWidth: Layout.minimumWidth
        Layout.maximumWidth: Layout.minimumWidth
        onClicked: root.expanded = !root.expanded

        Rectangle {
            anchors.fill: parent
            anchors.topMargin: Math.round(parent.height * 0.14)
            anchors.bottomMargin: anchors.topMargin
            color: btn.lit ? root.fg : "transparent"
            border.width: 1
            border.color: root.fg
            Text {
                id: label
                anchors.centerIn: parent
                text: "☰ " + (Plasmoid.configuration.label || "APPS")
                font.family: root.pixel
                font.pixelSize: 16
                color: btn.lit ? root.bg : root.fg
            }
        }
    }

    // ---- the menu ---------------------------------------------------------------
    fullRepresentation: FocusScope {
        id: full
        Layout.preferredWidth: Kirigami.Units.gridUnit * 40
        Layout.preferredHeight: Kirigami.Units.gridUnit * 27
        Layout.minimumWidth: Kirigami.Units.gridUnit * 30
        Layout.minimumHeight: Kirigami.Units.gridUnit * 20
        focus: true
        property string pending: ""          // a power action waiting for Y / N

        Connections {
            target: root
            function onExpandedChanged() {
                if (!root.expanded) return
                root.refresh(false)
                search.text = ""
                full.pending = ""
                root.section = root.favorites.length ? "FAVORITES" : "ALL"
                appList.currentIndex = 0
                search.forceActiveFocus()
            }
        }

        function moveSection(d) {
            const i = Math.max(0, root.sections.indexOf(root.section))
            root.section = root.sections[(i + d + root.sections.length) % root.sections.length]
            appList.currentIndex = 0
        }
        function ask(what) { full.pending = what; search.forceActiveFocus() }
        // a favourite one place up or down (Ctrl+Up / Ctrl+Down, MOVE UP / MOVE DOWN)
        function nudge(id, d) {
            const at = root.shown.findIndex(a => a.id === id)
            if (!root.arranging || at < 0) return
            const to = at + d
            if (to < 0 || to >= root.shown.length) return
            root.moveFavorite(id, d < 0 ? to : to + 1)
            appList.currentIndex = to
        }
        // dragging an app: where it would land (FAVORITES: between which rows; or onto
        // FAVORITES in the sections column, from any section)
        function dragMoved(item, x, y) {
            const s = item.mapToItem(secList, x, y)
            root.dropOnFavorites = !root.arranging && s.x >= 0 && s.x < secList.width
                                   && secList.indexAt(s.x, s.y + secList.contentY) === 0
            if (root.arranging) {
                const c = item.mapToItem(appList.contentItem, x, y)
                const h = Math.round(root.px * 1.7)
                root.dropSlot = Math.max(0, Math.min(root.shown.length, Math.round(c.y / h)))
            } else {
                root.dropSlot = -1
            }
        }
        function dragDropped() {
            if (root.dropOnFavorites) root.addFavorite(root.dragId)
            else if (root.arranging && root.dropSlot >= 0) {
                const id = root.dragId
                root.moveFavorite(id, root.dropSlot)
                appList.currentIndex = Math.max(0, root.shown.findIndex(a => a.id === id))
            }
            dragEnd()
        }
        function dragEnd() { root.dragId = ""; root.dropSlot = -1; root.dropOnFavorites = false }

        // ---- right-click: what Plasma's launcher offers ------------------------------
        function openMenu(app, item) {
            appMenu.app = app
            appMenu.clearMenuItems()
            for (const a of (app.actions || [])) {
                appMenu.addMenuItem(menuItem.createObject(appMenu, {text: a[1].toUpperCase(), what: "action", key: a[0]}))
            }
            if ((app.actions || []).length) appMenu.addMenuItem(menuItem.createObject(appMenu, {separator: true}))
            const fixed = [
                [root.isFavorite(app.id) ? "REMOVE FROM FAVORITES" : "ADD TO FAVORITES", "favorite"],
            ]
            if (root.arranging) {
                const at = root.shown.findIndex(a => a.id === app.id)
                if (at > 0) fixed.push(["MOVE UP", "up"])
                if (at >= 0 && at < root.shown.length - 1) fixed.push(["MOVE DOWN", "down"])
            }
            fixed.push(
                ["ADD TO DESKTOP", "desktop"],
                [root.isPinned(app.id) ? "UNPIN FROM BAR" : "PIN TO BAR", root.isPinned(app.id) ? "unpin" : "pin"],
                ["EDIT APPLICATION...", "edit"],
                ["UNINSTALL OR MANAGE...", "uninstall"])
            for (const f of fixed) appMenu.addMenuItem(menuItem.createObject(appMenu, {text: f[0], what: f[1]}))
            appMenu.visualParent = item
            appMenu.openRelative()
        }
        Component {
            id: menuItem
            PlasmaExtras.MenuItem {
                property string what: ""
                property string key: ""
                onClicked: {
                    if (what === "favorite") root.toggleFavorite(appMenu.app.id)
                    else if (what === "up" || what === "down") full.nudge(appMenu.app.id, what === "up" ? -1 : 1)
                    else root.appCommand(what, appMenu.app, key)
                }
            }
        }
        PlasmaExtras.Menu {
            id: appMenu
            property var app: null
            placement: PlasmaExtras.Menu.RightPosedTopAlignedPopup
        }

        ColumnLayout {
            anchors.fill: parent
            spacing: Math.round(root.px * 0.45)

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "AIWS RETRO"
                    font.family: root.pixel; font.pixelSize: 32
                    color: root.fg
                }
                Text {
                    text: "LAUNCHER"
                    Layout.alignment: Qt.AlignBottom
                    font.family: root.pixel; font.pixelSize: 16
                    color: root.dim
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: (root.index.user || "").toUpperCase()
                    font.family: root.mono; font.pixelSize: root.px
                    color: root.dim
                }
            }
            Column {                                       // the stripe of the era
                Layout.fillWidth: true
                spacing: 0
                Repeater {
                    model: root.rainbow
                    Rectangle { width: parent.width; height: Math.max(2, Math.round(root.px * 0.22)); color: modelData }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: full.pending ? "CONFIRM>" : "SEARCH>"
                    font.family: root.pixel; font.pixelSize: 16
                    color: full.pending ? root.amber : root.fg
                }
                TextInput {
                    id: search
                    Layout.fillWidth: true
                    visible: !full.pending
                    font.family: root.mono; font.pixelSize: root.px
                    color: root.fg
                    selectionColor: root.fg
                    selectedTextColor: root.bg
                    focus: true
                    cursorDelegate: Rectangle {
                        width: Math.round(root.px * 0.6); color: root.fg
                        SequentialAnimation on opacity {
                            loops: Animation.Infinite; running: search.activeFocus
                            NumberAnimation { to: 0; duration: 0 } PauseAnimation { duration: 530 }
                            NumberAnimation { to: 1; duration: 0 } PauseAnimation { duration: 530 }
                        }
                    }
                    onTextChanged: { root.query = text; appList.currentIndex = 0 }
                    Keys.onPressed: event => {
                        if (full.pending) {
                            if (event.key === Qt.Key_Y || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                root.power(full.pending); full.pending = ""
                            } else if (event.key === Qt.Key_N || event.key === Qt.Key_Escape) {
                                full.pending = ""
                            }
                            event.accepted = true
                            return
                        }
                        if ((event.key === Qt.Key_Up || event.key === Qt.Key_Down) && (event.modifiers & Qt.ControlModifier)) {
                            const app = root.shown[appList.currentIndex]
                            if (app) full.nudge(app.id, event.key === Qt.Key_Up ? -1 : 1)
                            event.accepted = true
                        }
                        else if (event.key === Qt.Key_Down) { appList.incrementCurrentIndex(); event.accepted = true }
                        else if (event.key === Qt.Key_Up) { appList.decrementCurrentIndex(); event.accepted = true }
                        else if (event.key === Qt.Key_PageDown) { appList.currentIndex = Math.min(appList.count - 1, appList.currentIndex + 10); event.accepted = true }
                        else if (event.key === Qt.Key_PageUp) { appList.currentIndex = Math.max(0, appList.currentIndex - 10); event.accepted = true }
                        else if ((event.key === Qt.Key_Right || event.key === Qt.Key_Tab) && !search.text) { full.moveSection(1); event.accepted = true }
                        else if ((event.key === Qt.Key_Left || event.key === Qt.Key_Backtab) && !search.text) { full.moveSection(-1); event.accepted = true }
                        else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            root.launch(root.shown[appList.currentIndex]); event.accepted = true
                        } else if (event.key === Qt.Key_Escape) {
                            if (search.text) search.text = ""; else root.expanded = false
                            event.accepted = true
                        }
                    }
                }
                Text {
                    visible: !!full.pending
                    Layout.fillWidth: true
                    text: ({lock: "LOCK THE SCREEN", sleep: "SLEEP", logout: "LOG OUT", restart: "RESTART",
                            shutdown: "SHUT DOWN", plasma: "SWITCH TO OPENSUSE PLASMA (LOG OUT AND BACK IN)"}[full.pending] || "")
                          + "?  [Y]ES  [N]O"
                    font.family: root.mono; font.pixelSize: root.px; font.bold: true
                    color: root.amber
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.faint }

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Math.round(root.px * 0.6)

                ListView {
                    id: secList
                    Layout.preferredWidth: Math.round(root.px * 11)
                    Layout.fillHeight: true
                    model: root.sections
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    delegate: Rectangle {
                        required property string modelData
                        readonly property bool on: modelData === root.section && !root.query
                        readonly property bool target: root.dropOnFavorites && modelData === "FAVORITES"
                        width: ListView.view.width
                        height: Math.round(root.px * 1.7)
                        color: on ? root.fg : secMouse.containsMouse ? Qt.rgba(root.fg.r, root.fg.g, root.fg.b, 0.14) : "transparent"
                        border.width: target ? 2 : 0
                        border.color: root.amber
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            x: Math.round(root.px * 0.4)
                            text: (parent.on ? "> " : "  ") + parent.modelData
                            font.family: root.pixel; font.pixelSize: 16
                            color: parent.on ? root.bg : root.fg
                        }
                        MouseArea {
                            id: secMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: { search.text = ""; root.section = parent.modelData; appList.currentIndex = 0; search.forceActiveFocus() }
                        }
                    }
                }
                Rectangle { Layout.fillHeight: true; implicitWidth: 1; color: root.faint }

                ListView {
                    id: appList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: root.shown
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    highlightMoveDuration: 0
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        readonly property bool on: index === appList.currentIndex
                        width: ListView.view.width
                        height: Math.round(root.px * 1.7)
                        color: on ? root.fg : "transparent"
                        Kirigami.Icon {
                            id: appIcon
                            visible: !!Plasmoid.configuration.showIcons
                            anchors.verticalCenter: parent.verticalCenter
                            x: Math.round(root.px * 0.4)
                            width: visible ? Math.round(root.px * 1.25) : 0
                            height: width
                            source: row.modelData.icon || "aiws-retro-app"
                            fallback: "aiws-retro-app"
                            // one colour, like the line icons, whatever the app ships
                            isMask: true
                            color: row.on ? root.bg : root.fg
                        }
                        Text {
                            id: nameText
                            anchors.verticalCenter: parent.verticalCenter
                            x: appIcon.visible ? appIcon.x + appIcon.width + Math.round(root.px * 0.5) : Math.round(root.px * 0.4)
                            width: Math.min(implicitWidth, parent.width * 0.58)
                            elide: Text.ElideRight
                            text: (appIcon.visible ? "" : row.on ? "> " : "  ") + row.modelData.name + (root.isFavorite(row.modelData.id) ? " *" : "")
                            font.family: root.mono; font.pixelSize: root.px; font.bold: row.on
                            color: row.on ? root.bg : root.fg
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: nameText.right
                            anchors.leftMargin: Math.round(root.px)
                            anchors.right: parent.right
                            anchors.rightMargin: Math.round(root.px * 0.4)
                            elide: Text.ElideRight
                            text: (row.modelData.generic || row.modelData.comment || "").toLowerCase()
                            font.family: root.mono; font.pixelSize: Math.round(root.px * 0.9)
                            color: row.on ? root.bg : root.dim
                        }
                        opacity: root.dragId === row.modelData.id ? 0.55 : 1
                        MouseArea {
                            id: rowMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            acceptedButtons: Qt.LeftButton | Qt.RightButton
                            preventStealing: true            // a drag arranges; the list does not scroll away
                            property point pressAt
                            property bool dragged: false
                            onEntered: if (root.dragId === "") appList.currentIndex = row.index
                            onPressed: mouse => { pressAt = Qt.point(mouse.x, mouse.y); dragged = false }
                            onPositionChanged: mouse => {
                                if (!pressed || !(mouse.buttons & Qt.LeftButton)) return
                                if (root.dragId === "" && Math.abs(mouse.y - pressAt.y) + Math.abs(mouse.x - pressAt.x)
                                        > Kirigami.Units.gridUnit * 0.6) {
                                    dragged = true
                                    root.dragId = row.modelData.id
                                }
                                if (root.dragId !== "") full.dragMoved(rowMouse, mouse.x, mouse.y)
                            }
                            onReleased: mouse => { if (root.dragId !== "") full.dragDropped() }
                            onCanceled: full.dragEnd()
                            onClicked: mouse => {
                                if (dragged) return                  // that was a drag, not a click
                                if (mouse.button === Qt.RightButton) full.openMenu(row.modelData, row)
                                else root.launch(row.modelData)
                            }
                        }
                    }
                    Rectangle {                          // where a dragged favourite would land
                        visible: root.dragId !== "" && root.arranging && root.dropSlot >= 0
                        x: 0
                        y: root.dropSlot * Math.round(root.px * 1.7) - 1
                        width: appList.width
                        height: 2
                        color: root.amber
                        z: 10
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: appList.count === 0
                        text: root.loadedAt === 0 ? "LOADING..." : root.query ? "NO MATCH FOR \"" + root.query.toUpperCase() + "\"" : "EMPTY"
                        font.family: root.mono; font.pixelSize: root.px
                        color: root.dim
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.faint }

            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(root.px * 0.5)
                Repeater {
                    model: [["LOCK", "lock"], ["SLEEP", "sleep"], ["LOG OUT", "logout"], ["RESTART", "restart"],
                            ["SHUT DOWN", "shutdown"], ["PLASMA", "plasma"]]
                    delegate: Rectangle {
                        required property var modelData
                        implicitWidth: t.implicitWidth + Math.round(root.px * 1.2)
                        implicitHeight: Math.round(root.px * 1.8)
                        color: m.containsMouse ? root.fg : "transparent"
                        border.width: 1
                        border.color: modelData[1] === "plasma" ? root.dim : root.fg
                        Text {
                            id: t
                            anchors.centerIn: parent
                            text: parent.modelData[0]
                            font.family: root.pixel; font.pixelSize: 16
                            color: m.containsMouse ? root.bg : root.fg
                        }
                        MouseArea {
                            id: m
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: full.ask(parent.modelData[1])
                        }
                    }
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: appList.count + (appList.count === 1 ? " APP" : " APPS")
                    font.family: root.mono; font.pixelSize: Math.round(root.px * 0.9)
                    color: root.dim
                }
            }
        }
    }
}
