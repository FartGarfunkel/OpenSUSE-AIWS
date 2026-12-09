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
    // NeedsAttention also pops up an auto-hidden panel, so only for real problems
    // (Core); pending updates show in the tooltip and the panel, not by unhiding it
    readonly property bool attention: status !== null && !coreOk

    Plasmoid.icon: Qt.resolvedUrl("../images/aiws-start.png")
    Plasmoid.title: "AIWS"
    Plasmoid.status: attention ? PlasmaCore.Types.NeedsAttentionStatus
                   : active ? PlasmaCore.Types.ActiveStatus : PlasmaCore.Types.PassiveStatus

    toolTipMainText: "AIWS"
    // hover preview like the Task Manager's: what clicking opens - the AIWS panel itself,
    // live and in miniature (the phosphor one inside AIWS Retro)
    toolTipItem: PreviewToolTip {
        heading: "AIWS"
        line1: root.tipLine1()
        line2: root.tipLine2()
        panel: Component { FullRepresentation {} }
        readonly property bool retro: !!root.status && !!root.status.retro && root.status.retro.running
        panelWidth: Kirigami.Units.gridUnit * (retro ? 28 : 24)
        panelHeight: Kirigami.Units.gridUnit * 34
        width: Kirigami.Units.gridUnit * 18
    }
    // KWin's id of the Desktop Shell window (from `aiws status --json`): its live picture
    readonly property string deskUuid: status && status.desk_window ? status.desk_window : ""
    function human(n) { return n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n) }
    function tipLine1() {
        if (!status) return lastError !== "" ? lastError : i18n("Loading…")
        const d = agentsAll.find(a => a.id === defaultAgent)
        const run = status.agents_running || []
        let s = d ? d.name : i18n("No default agent yet")
        if (d && d.usage && d.usage.today && d.usage.today.tokens > 0) s += " · " + i18n("today %1 tokens", human(d.usage.today.tokens))
        if (run.length) s += " · " + i18np("1 agent running", "%1 agents running", run.length)
        return s
    }
    function tipLine2() {
        if (!status) return ""
        const loaded = modelsInfo.loaded || []
        const bits = [loaded.length ? i18n("Local AI: %1", loaded.join(", ")) : (modelsInfo.ollama_up ? i18n("Local AI on") : i18n("Local AI off"))]
        if (status.perf && status.perf.on) bits.push(i18n("AI Performance on"))
        if (!coreOk) bits.push(i18n("Core: needs a look"))
        if (pendingUpdates > 0) bits.push(i18np("1 update", "%1 updates", pendingUpdates))
        if (status.hands && status.hands.in_control) bits.push(i18n("AI is using the desktop"))
        return bits.join(" · ")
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
