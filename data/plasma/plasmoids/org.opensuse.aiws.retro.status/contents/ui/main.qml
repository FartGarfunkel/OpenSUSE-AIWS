/*
 * AIWS Retro: the readouts at the end of the bar.
 *   MEM: 2.1G   memory in use (click: the system monitor)
 *   OK          no failed services; "2 FAIL" in amber otherwise (click: AIWS Doctor)
 *   6:45 PM 12/7/26   the clock in your locale's short format (click: a calendar)
 * Each box has its own tooltip (the memory, which services failed, the date); the
 * widget as a whole has none - one tooltip for all three showed the memory on all.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    readonly property color fg: Kirigami.Theme.textColor
    readonly property color bg: Kirigami.Theme.backgroundColor
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.6)
    readonly property color amber: Kirigami.Theme.neutralTextColor
    readonly property string mono: Kirigami.Theme.defaultFont.family

    property real memUsedKiB: 0
    property real memTotalKiB: 0
    property int failed: 0
    property var failedUnits: []        // what failed, for the FAIL box's tooltip
    property var now: new Date()

    preferredRepresentation: compactRepresentation
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    toolTipMainText: ""
    toolTipSubText: ""

    function gib(k) { return (k / 1048576).toFixed(1) }

    P5Support.DataSource {
        id: exec
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source)
            const out = (data.stdout || "").trim().split(/\s+/)
            if (source.indexOf("meminfo") >= 0 && out.length >= 2) {
                root.memTotalKiB = Number(out[0]) || 0
                root.memUsedKiB = Math.max(0, root.memTotalKiB - (Number(out[1]) || 0))
            } else if (source.indexOf("--failed") >= 0) {
                // "system|user UNIT LOAD ACTIVE SUB DESCRIPTION..." per failed unit
                const lines = (data.stdout || "").split("\n").map(l => l.trim()).filter(l => l !== "")
                root.failed = lines.length
                root.failedUnits = lines.map(l => {
                    const f = l.split(/\s+/)
                    const unit = f[1] || ""
                    const desc = f.slice(5).join(" ") || unit
                    // app-...: something Plasma or Dolphin was asked to open (its description: the file)
                    const what = unit.indexOf("app-") === 0 ? "Couldn't open: " + desc : desc
                    return what + (f[0] === "user" ? "  (yours)" : "  (system)")
                })
            }
        }
    }
    property int seq: 0
    function run(cmd) { exec.connectSource(cmd + " #" + (++seq)) }
    function poll() { run("awk '/^MemTotal:/ {t=$2} /^MemAvailable:/ {a=$2} END {print t, a}' /proc/meminfo") }
    function pollFailed() {
        run("systemctl --failed --no-legend --plain 2>/dev/null | sed 's/^/system /'; "
            + "systemctl --user --failed --no-legend --plain 2>/dev/null | sed 's/^/user /'")
    }
    function open(desktopId, fallback) {
        run("if [ -n \"$(find /usr/share/applications ~/.local/share/applications -name '" + desktopId
            + "' 2>/dev/null | head -1)\" ]; then kstart --application " + desktopId.replace(/\.desktop$/, "") + "; else "
            + fallback + "; fi")
    }

    Timer { interval: 5000; running: true; repeat: true; triggeredOnStart: true; onTriggered: root.poll() }
    Timer { interval: 30000; running: true; repeat: true; triggeredOnStart: true; onTriggered: root.pollFailed() }
    Timer {
        interval: 1000; running: true; repeat: true
        onTriggered: { const d = new Date(); if (d.getMinutes() !== root.now.getMinutes() || d.getDate() !== root.now.getDate()) root.now = d }
    }

    compactRepresentation: RowLayout {
        id: row
        spacing: Math.round(height * 0.14)
        readonly property int boxH: Math.round(height * 0.72)
        readonly property int px: Math.max(10, Math.round(height * 0.36))
        Layout.minimumWidth: implicitWidth
        Layout.preferredWidth: implicitWidth

        component Box: Rectangle {
            id: box
            property alias text: t.text
            property color tone: root.fg
            property bool lit: false
            property string tipMain
            property string tipSub
            signal activated()
            Layout.preferredHeight: row.boxH
            Layout.preferredWidth: t.implicitWidth + Math.round(row.px * 1.2)
            Layout.alignment: Qt.AlignVCenter
            color: lit || m.containsMouse ? Qt.rgba(tone.r, tone.g, tone.b, lit ? 1 : 0.16) : "transparent"
            border.width: 1
            border.color: tone
            Text {
                id: t
                anchors.centerIn: parent
                font.family: "Mx437 IBM VGA 8x16"     // the era's VGA font, sharp at 16 px
                font.pixelSize: 16
                color: box.lit ? root.bg : box.tone
            }
            // the tooltip wraps the box's mouse area, as libplasma means it (and like the tray's
            // icons): it gets the hover, hides on a click, and the click goes to the box
            PlasmaCore.ToolTipArea {
                anchors.fill: parent
                mainText: box.tipMain
                subText: box.tipSub
                location: Plasmoid.location
                MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; onClicked: box.activated() }
            }
        }

        Box {
            visible: Plasmoid.configuration.showMemory && root.memTotalKiB > 0
            text: "MEM: " + root.gib(root.memUsedKiB) + "G"
            tipMain: "MEMORY"
            tipSub: root.gib(root.memUsedKiB) + " OF " + root.gib(root.memTotalKiB) + " GiB IN USE · "
                    + root.gib(root.memTotalKiB - root.memUsedKiB) + " GiB AVAILABLE\nClick: the system monitor"
            onActivated: root.open("org.kde.plasma-systemmonitor.desktop", "kstart --application aiws-monitor")
        }
        Box {
            visible: Plasmoid.configuration.showStatus
            text: root.failed > 0 ? root.failed + " FAIL" : "OK"
            tone: root.failed > 0 ? root.amber : root.fg
            tipMain: root.failed === 0 ? "ALL SERVICES OK"
                     : root.failed === 1 ? "1 FAILED SERVICE" : root.failed + " FAILED SERVICES"
            tipSub: (root.failed === 0 ? "No system or user service has failed."
                     : root.failedUnits.slice(0, 6).join("\n") + (root.failed > 6 ? "\n... and " + (root.failed - 6) + " more" : ""))
                    + "\nClick: AIWS Doctor (what failed and why)"
            onActivated: root.open("aiws-doctor.desktop", "kstart --application org.kde.plasma-systemmonitor")
        }
        Box {
            text: Qt.formatTime(root.now, Qt.locale().timeFormat(Locale.ShortFormat))
                  + (Plasmoid.configuration.showDate ? "  " + Qt.formatDate(root.now, Qt.locale().dateFormat(Locale.ShortFormat)) : "")
            lit: root.expanded
            tipMain: Qt.formatDate(root.now, Qt.locale().dateFormat(Locale.LongFormat))
            tipSub: "Click: the calendar"
            onActivated: root.expanded = !root.expanded
        }
    }

    fullRepresentation: Item {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20
        Layout.preferredHeight: Kirigami.Units.gridUnit * 19
        ColumnLayout {
            anchors.fill: parent
            Text {
                text: Qt.formatDate(root.now, Qt.locale().dateFormat(Locale.LongFormat)).toUpperCase()
                font.family: root.mono; font.bold: true
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.8)
                color: root.fg
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.dim }
            Loader {                     // Plasma's calendar (the digital clock's); text only without it
                Layout.fillWidth: true
                Layout.fillHeight: true
                source: "Calendar.qml"
            }
        }
    }
}
