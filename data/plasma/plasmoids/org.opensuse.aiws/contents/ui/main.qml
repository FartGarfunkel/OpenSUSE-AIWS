/*
 * AIWS panel widget: Omarchy's agents panel, ported to Plasma 6.
 * Everything it shows comes from `aiws status --json`; everything it does is
 * an `aiws ...` command, so the CLI stays the single source of truth.
 */
import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

PlasmoidItem {
    id: root

    // ---- AIWS Geeko palette -------------------------------------------------
    readonly property QtObject pal: QtObject {
        readonly property color accent: "#73ba25"
        readonly property color accentDim: "#4c7d18"
        readonly property color teal: "#35b9ab"
        readonly property color amber: "#f2b134"
        readonly property color red: "#e5534b"
        readonly property color bg: "#0d1310"
        readonly property color surface: "#151d19"
        readonly property color surfaceHi: "#1c2621"
        readonly property color border: "#26332c"
        readonly property color text: "#e7efe9"
        readonly property color dim: "#8ea198"
        readonly property color faint: "#5d6e66"
    }

    // ---- state from `aiws status --json` -------------------------------------
    property var status: null
    property string lastError: ""
    property bool loading: false
    property double updatedAt: 0

    readonly property var agentsAll: status ? status.agents : []
    readonly property var agentsInstalled: agentsAll.filter(a => a.installed)
    readonly property var agentsMore: agentsAll.filter(a => !a.installed)
    readonly property string defaultAgent: status ? (status.default_agent || "") : ""
    readonly property var modelsInfo: status ? status.models : ({ installed: [], loaded: [], ollama_up: false, ollama_installed: false, best: null })
    readonly property var chatModels: (modelsInfo.installed || []).filter(m => !m.embedding)
    readonly property bool active: status !== null && ((modelsInfo.loaded || []).length > 0 || (status.agents_running || []).length > 0)
    readonly property int pendingUpdates: status && status.updates ? (status.updates.pending || 0) : 0
    readonly property bool coreOk: !status || !status.core || status.core.ok
    readonly property bool attention: status !== null && (!coreOk || pendingUpdates > 0)

    Plasmoid.icon: Qt.resolvedUrl("../images/aiws-start.png")
    Plasmoid.title: "AIWS"
    Plasmoid.status: attention ? PlasmaCore.Types.NeedsAttentionStatus
                   : active ? PlasmaCore.Types.ActiveStatus : PlasmaCore.Types.PassiveStatus

    toolTipMainText: "AIWS"
    // hover card: a live glance at what clicking opens
    toolTipItem: Item {
        implicitWidth: tip.implicitWidth + Kirigami.Units.largeSpacing * 2
        implicitHeight: tip.implicitHeight + Kirigami.Units.largeSpacing * 2
        ColumnLayout {
            id: tip
            anchors.centerIn: parent
            width: Kirigami.Units.gridUnit * 17
            spacing: Kirigami.Units.smallSpacing
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                Image {
                    source: Qt.resolvedUrl("../images/aiws-start.png")
                    sourceSize.width: Kirigami.Units.iconSizes.medium
                    Layout.preferredWidth: Kirigami.Units.iconSizes.medium
                    Layout.preferredHeight: Kirigami.Units.iconSizes.medium
                }
                ColumnLayout {
                    spacing: 0
                    Kirigami.Heading { level: 4; text: "AIWS" + (root.status ? "  " + root.status.version : "") }
                    Text {
                        color: Kirigami.Theme.disabledTextColor
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        text: root.status && root.status.machine
                              ? root.status.machine.ram_gib + " GiB RAM · " + (root.status.machine.accel === "cpu" ? i18n("CPU only") : root.status.machine.accel)
                              : ""
                    }
                }
            }
            GridLayout {
                columns: 2
                columnSpacing: Kirigami.Units.largeSpacing
                rowSpacing: 2
                Layout.fillWidth: true
                Repeater {
                    model: root.tipRows()
                    delegate: Text {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: index % 2 === 1
                        wrapMode: Text.Wrap
                        text: modelData.t
                        color: modelData.c || (index % 2 === 0 ? Kirigami.Theme.disabledTextColor : Kirigami.Theme.textColor)
                    }
                }
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Kirigami.Theme.disabledTextColor
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                text: i18n("Click: the AIWS panel · Middle-click: your agent · Meta+Alt+Space")
            }
        }
    }
    function human(n) { return n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n) }
    // [label, value] pairs, flattened for the two-column grid
    function tipRows() {
        if (!status) return [{ t: i18n("Status") }, { t: lastError !== "" ? lastError : i18n("Loading…") }]
        var rows = []
        function row(k, v, c) { rows.push({ t: k }); rows.push({ t: v, c: c }) }
        var d = agentsAll.find(a => a.id === defaultAgent)
        var used = d && d.usage && d.usage.today && d.usage.today.tokens > 0 ? "  ·  " + i18n("today %1 tokens", human(d.usage.today.tokens)) : ""
        row(i18n("Agent"), d ? d.name + used : i18n("none yet"))
        var run = status.agents_running || []
        if (run.length) row(i18n("Running"), run.map(id => (agentsAll.find(a => a.id === id) || { name: id }).name).join(", "), "#73ba25")
        var loaded = modelsInfo.loaded || []
        row(i18n("Local AI"), loaded.length ? loaded.join(", ") : (modelsInfo.ollama_up ? i18n("on, no model loaded") : i18n("off")))
        if (status.perf) row(i18n("Performance"), status.perf.on ? i18n("AI Performance ON") : i18n("normal"), status.perf.on ? "#f2b134" : "")
        row(i18n("Core"), coreOk ? i18n("all good") : (status.core.problems || []).slice(0, 2).join("; "), coreOk ? "" : "#f2b134")
        if (pendingUpdates > 0) row(i18n("Updates"), i18np("1 pending", "%1 pending", pendingUpdates))
        if (status.hands && status.hands.in_control) row(i18n("AI Hands"), i18n("using your desktop now"), "#f2b134")
        return rows
    }

    preferredRepresentation: compactRepresentation
    switchWidth: Kirigami.Units.gridUnit * 16
    switchHeight: Kirigami.Units.gridUnit * 20

    compactRepresentation: CompactRepresentation {}
    fullRepresentation: FullRepresentation {}

    // ---- commands -------------------------------------------------------------
    function q(s) { return "'" + String(s).replace(/'/g, "'\\''") + "'" }

    property int seq: 0
    // Every action runs once (the comment keeps identical commands distinct)
    // and refreshes the status when it returns.
    function run(cmd, opts) {
        seq += 1
        actions.connectSource(cmd + " #aiws" + seq)
        if (opts && opts.close) root.expanded = false
    }
    function aiws(args, opts) { run("aiws " + args, opts) }

    function refresh() {
        if (loading) return
        loading = true
        poll.connectSource("aiws status --json")
    }

    function launchDefault() {
        if (defaultAgent === "") { root.expanded = true; return }
        aiws("agent --window", { close: true })
    }
    function launchAgent(id) { aiws("agent --window " + q(id), { close: true }) }
    function setDefault(id) { aiws("agent default " + q(id)) }
    function installAgent(id) { aiws("agent --window install " + q(id)) }
    function makeWith(prompt) {
        if (defaultAgent === "") return
        aiws("agent --window " + q(defaultAgent) + " " + q(prompt), { close: true })
    }
    function runModel(id) { aiws("models --window run " + q(id), { close: true }) }
    function stopModel(id) { aiws("models stop " + q(id)) }
    function pullModel(id) { aiws("models --window pull " + q(id)) }
    function cyclePower() {
        // max → balanced → eco, skipping profiles this machine lacks
        var order = status && status.power && status.power.choices.length ? status.power.choices : ["max", "balanced", "eco"]
        var cur = status && status.power ? status.power.short : "balanced"
        if (order.length > 1) aiws("power " + order[(order.indexOf(cur) + 1) % order.length])
    }

    P5Support.DataSource {
        id: poll
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            root.loading = false
            var out = data["stdout"] || ""
            try {
                root.status = JSON.parse(out)
                root.lastError = ""
                root.updatedAt = Date.now()
            } catch (e) {
                var err = (data["stderr"] || "").trim()
                root.lastError = err !== "" ? err.split("\n").pop() : i18n("`aiws status --json` gave no data")
            }
        }
    }

    P5Support.DataSource {
        id: actions
        engine: "executable"
        connectedSources: []
        onNewData: (source, data) => {
            disconnectSource(source)
            if ((data["exit code"] || 0) !== 0) {
                var err = ((data["stderr"] || "") + (data["stdout"] || "")).trim()
                root.lastError = err !== "" ? err.split("\n").pop() : i18n("Command failed: %1", source.replace(/ #aiws\d+$/, ""))
                clearError.restart()
            }
            root.refresh()
            settle.restart()
        }
    }

    // a model loading / an agent starting shows up a moment after the command returns
    Timer { id: settle; interval: 2500; onTriggered: root.refresh() }
    Timer { id: clearError; interval: 8000; onTriggered: root.lastError = "" }

    Timer {
        interval: root.expanded ? 15000 : 60000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    onExpandedChanged: () => { if (root.expanded) root.refresh() }

    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: i18n("Launch default agent")
            icon.name: "utilities-terminal"
            enabled: root.defaultAgent !== ""
            onTriggered: root.launchDefault()
        },
        PlasmaCore.Action {
            text: i18n("Models…")
            icon.name: "view-process-system"
            onTriggered: root.aiws("models ui --window")
        },
        PlasmaCore.Action {
            text: i18n("Reset desk")
            icon.name: "view-refresh"
            onTriggered: root.aiws("desk reset")
        },
        PlasmaCore.Action {
            text: i18n("AIWS Control Center")
            icon.name: "configure"
            onTriggered: root.aiws("control")
        },
        PlasmaCore.Action {
            text: i18n("Refresh")
            icon.name: "view-refresh"
            onTriggered: root.refresh()
        }
    ]
}
