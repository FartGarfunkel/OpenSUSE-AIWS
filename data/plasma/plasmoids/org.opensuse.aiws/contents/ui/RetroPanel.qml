import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// The AIWS panel inside AIWS Retro: the same status and the same actions as the
// regular popup, drawn as a phosphor terminal panel (outlined boxes, inverse video
// on hover, the rainbow stripe of the era, amber for anything that needs a look).
Item {
    id: panel

    readonly property var s: root.status
    readonly property color fg: Kirigami.Theme.textColor
    readonly property color bg: Kirigami.Theme.backgroundColor
    readonly property color dim: Qt.rgba(fg.r, fg.g, fg.b, 0.62)
    readonly property color faint: Qt.rgba(fg.r, fg.g, fg.b, 0.32)
    readonly property color amber: Kirigami.Theme.neutralTextColor
    readonly property color red: Kirigami.Theme.negativeTextColor
    readonly property string mono: Kirigami.Theme.defaultFont.family
    readonly property string pixel: "Mx437 IBM VGA 8x16"   // chrome in the era's VGA font (16 px)
    readonly property int px: Math.max(12, Math.round(Kirigami.Units.gridUnit * 0.74))
    readonly property var rainbow: ["#e8423f", "#f08a24", "#f5c518", "#3dbb4c", "#2f8fe0"]
    property bool showMore: false
    property var starters: []           // the regular popup's starter tasks (prompts)

    readonly property var featured: root.agentsInstalled.length === 0 ? root.agentsMore.slice(0, 4) : []
    readonly property var moreList: root.agentsMore.slice(featured.length)

    function cpuShort(cpu) {
        return (cpu || "").replace(/\((R|TM)\)/g, "").replace(/ CPU.*$/, "").replace(/ with .*$/, "")
                          .replace(/\s+\d+-Core Processor/, "").replace(/\s+/g, " ").trim()
    }

    // an outlined box: inverse video while pointed at
    component Box: Rectangle {
        id: box
        property string label
        property color tone: panel.fg
        property bool lit: false
        property bool fill: false
        property alias hovered: m.containsMouse
        signal activated()
        implicitWidth: t.implicitWidth + panel.px * 1.2
        implicitHeight: Math.round(panel.px * 2)
        color: m.containsMouse || lit ? tone : fill ? Qt.rgba(tone.r, tone.g, tone.b, 0.12) : "transparent"
        border.width: 1
        border.color: tone
        Text {
            id: t
            anchors.centerIn: parent
            width: Math.min(implicitWidth, box.width - panel.px)
            elide: Text.ElideRight
            text: box.label
            font.family: panel.pixel; font.pixelSize: 16
            color: m.containsMouse || box.lit ? panel.bg : box.tone
        }
        MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; onClicked: box.activated() }
    }

    component Heading: RowLayout {
        property string title
        property string detail
        Layout.fillWidth: true
        Layout.topMargin: panel.px * 0.4
        Text { text: parent.title.toUpperCase(); font.family: panel.pixel; font.pixelSize: 16; color: panel.fg }
        Text { text: parent.detail; font.family: panel.mono; font.pixelSize: Math.round(panel.px * 0.9); color: panel.dim }
        Item { Layout.fillWidth: true }
    }

    // [C] Claude Code  running · Anthropic · v2.1.30 · default
    component Row_: Rectangle {
        id: line
        property string mark
        property string name
        property string detail
        property bool dimmed: false
        property string action: ""
        signal activated()
        signal acted()
        Layout.fillWidth: true
        implicitHeight: Math.round(panel.px * 2.3)
        color: lm.containsMouse ? Qt.rgba(panel.fg.r, panel.fg.g, panel.fg.b, 0.10) : "transparent"
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 2
            spacing: panel.px * 0.6
            Rectangle {
                implicitWidth: Math.round(panel.px * 1.6); implicitHeight: implicitWidth
                color: "transparent"; border.width: 1; border.color: line.dimmed ? panel.faint : panel.fg
                Text { anchors.centerIn: parent; text: line.mark; font.family: panel.mono; font.pixelSize: panel.px; color: line.dimmed ? panel.dim : panel.fg }
            }
            Text { text: line.name; font.family: panel.mono; font.pixelSize: panel.px; color: line.dimmed ? panel.dim : panel.fg }
            Text {
                Layout.fillWidth: true
                text: line.detail; elide: Text.ElideRight
                font.family: panel.mono; font.pixelSize: Math.round(panel.px * 0.85); color: panel.dim
            }
            Box { visible: line.action !== ""; label: line.action; implicitHeight: Math.round(panel.px * 1.7); onActivated: line.acted() }
        }
        MouseArea {
            id: lm
            anchors.fill: parent
            anchors.rightMargin: line.action !== "" ? panel.px * 6 : 0
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: line.activated()
        }
    }

    Rectangle { anchors.fill: parent; color: panel.bg }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: panel.px
        spacing: Math.round(panel.px * 0.55)

        RowLayout {
            Layout.fillWidth: true
            Text { text: "AIWS"; font.family: panel.pixel; font.pixelSize: 32; color: panel.fg }
            Text {
                text: panel.s ? panel.s.version : ""
                Layout.alignment: Qt.AlignBottom
                font.family: panel.mono; font.pixelSize: panel.px; color: panel.dim
            }
            Item { Layout.fillWidth: true }
            Box { label: root.loading ? "..." : "REFRESH"; implicitHeight: Math.round(panel.px * 1.7); onActivated: root.refresh() }
        }
        Text {
            Layout.fillWidth: true
            elide: Text.ElideRight
            text: panel.s ? panel.cpuShort(panel.s.machine.cpu) + " · " + Math.round(panel.s.machine.ram_gib) + " GB RAM · "
                            + (panel.s.machine.accel === "cpu" ? "CPU inference" : panel.s.machine.gpu)
                          : (root.lastError || "READING STATUS...")
            font.family: panel.mono; font.pixelSize: Math.round(panel.px * 0.9); color: panel.dim
        }
        Column {
            Layout.fillWidth: true
            Layout.leftMargin: -panel.px
            Layout.rightMargin: -panel.px
            Repeater {
                model: panel.rainbow
                Rectangle { width: parent.width; height: Math.max(3, Math.round(panel.px * 0.3)); color: modelData }
            }
        }

        Flow {
            Layout.fillWidth: true
            spacing: Math.round(panel.px * 0.5)
            visible: !!panel.s
            Box {
                readonly property bool on: !!panel.s && panel.s.account.passwordless
                label: on ? "PASSWORDLESS" : "PASSWORDS ON"
                onActivated: root.aiws("control", { close: true })
            }
            Box {
                visible: !!panel.s && panel.s.power.available
                label: panel.s ? panel.s.power.short.toUpperCase() : ""
                tone: panel.s && panel.s.power.short === "max" ? panel.amber : panel.fg
                onActivated: root.cyclePower()
            }
            Box {
                readonly property bool on: !!panel.s && !!panel.s.perf && panel.s.perf.on
                label: on ? "AI MAX ON" : "AI MAX"
                tone: on ? panel.amber : panel.dim
                onActivated: root.aiws("perf " + (on ? "off" : "on"))
            }
            Box {
                readonly property bool up: !!panel.s && panel.s.models.ollama_up
                label: up ? "OLLAMA ON" : "OLLAMA OFF"
                tone: up ? panel.fg : panel.dim
                onActivated: root.aiws("models --window ui", { close: true })
            }
            Box {
                label: root.coreOk ? "CORE: OK" : "CORE: " + (panel.s ? Math.max(1, panel.s.core.problems.length) : 1)
                       + ((panel.s && panel.s.core.problems.length > 1) ? " ISSUES" : " ISSUE")
                tone: root.coreOk ? panel.fg : panel.amber
                onActivated: root.aiws("doctor --window", { close: true })
            }
            Box {
                visible: root.pendingUpdates > 0
                label: root.pendingUpdates + (root.pendingUpdates === 1 ? " UPDATE" : " UPDATES")
                tone: panel.amber
                onActivated: root.aiws("update --window", { close: true })
            }
        }

        // ! 1 failed unit: aiws-core-boot.service    [DIAGNOSE]
        Rectangle {
            Layout.fillWidth: true
            readonly property bool isError: root.lastError !== ""
            readonly property color tone: isError ? panel.red : panel.amber
            visible: (!!panel.s && !root.coreOk) || isError
            implicitHeight: Math.round(panel.px * 2.6)
            color: Qt.rgba(tone.r, tone.g, tone.b, 0.12)
            border.width: 1
            border.color: tone
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: panel.px * 0.6
                anchors.rightMargin: panel.px * 0.4
                Text { text: "!"; font.family: panel.mono; font.pixelSize: panel.px; font.bold: true; color: parent.parent.tone }
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: parent.parent.isError ? root.lastError : (panel.s ? panel.s.core.problems.join(" · ") : "")
                    font.family: panel.mono; font.pixelSize: Math.round(panel.px * 0.9); color: parent.parent.tone
                }
                Box {
                    visible: !parent.parent.isError
                    label: "DIAGNOSE"
                    tone: panel.amber
                    implicitHeight: Math.round(panel.px * 1.8)
                    onActivated: root.defaultAgent !== "" ? root.aiws("doctor --agent --window", { close: true })
                                                          : root.aiws("doctor --window", { close: true })
                }
            }
        }

        QQC2.ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

            ColumnLayout {
                width: scroll.availableWidth
                spacing: Math.round(panel.px * 0.35)

                Heading {
                    title: "Agents"
                    detail: root.agentsInstalled.length ? root.agentsInstalled.length + " installed" : "none yet"
                }
                Repeater {
                    model: root.agentsInstalled.concat(panel.featured)
                    delegate: Row_ {
                        required property var modelData
                        mark: (modelData.name || "?").charAt(0).toUpperCase()
                        name: modelData.name
                        dimmed: !modelData.installed
                        detail: modelData.installed
                                ? [modelData.running ? "running" : "", modelData.vendor,
                                   modelData.version ? "v" + modelData.version : "", modelData.default ? "default" : ""]
                                  .filter(x => x).join(" · ")
                                : modelData.description
                        action: modelData.installed ? (modelData.default ? "" : "DEFAULT") : "INSTALL"
                        onActivated: modelData.installed ? root.launchAgent(modelData.id) : root.installAgent(modelData.id)
                        onActed: modelData.installed ? root.setDefault(modelData.id) : root.installAgent(modelData.id)
                    }
                }
                Text {
                    visible: panel.moreList.length > 0
                    text: (panel.showMore ? "v " : "> ") + "More agents (" + panel.moreList.length + ")"
                    font.family: panel.mono; font.pixelSize: panel.px; color: panel.dim
                    MouseArea { anchors.fill: parent; onClicked: panel.showMore = !panel.showMore }
                }
                Repeater {
                    model: panel.showMore ? panel.moreList : []
                    delegate: Row_ {
                        required property var modelData
                        mark: (modelData.name || "?").charAt(0).toUpperCase()
                        name: modelData.name
                        dimmed: true
                        detail: modelData.description
                        action: "INSTALL"
                        onActivated: root.installAgent(modelData.id)
                        onActed: root.installAgent(modelData.id)
                    }
                }

                Heading {
                    title: "Local models"
                    detail: panel.s ? "budget: " + panel.s.machine.model_budget_gib + " GiB" : ""
                }
                Repeater {
                    model: root.chatModels
                    delegate: Row_ {
                        required property var modelData
                        mark: "Q"
                        name: modelData.name
                        detail: [modelData.loaded ? "running" : "stopped", modelData.size_gb.toFixed(1) + " GB", modelData.fit || ""]
                                .filter(x => x).join(" · ")
                        action: modelData.loaded ? "STOP" : "RUN"
                        onActivated: modelData.loaded ? root.stopModel(modelData.id) : root.runModel(modelData.id)
                        onActed: modelData.loaded ? root.stopModel(modelData.id) : root.runModel(modelData.id)
                    }
                }
                RowLayout {
                    visible: !!panel.s && root.chatModels.length === 0
                    Layout.fillWidth: true
                    readonly property var best: panel.s ? panel.s.models.best : null
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.Wrap
                        text: parent.best ? "Run AI offline. Best fit: " + parent.best.name + " (" + parent.best.size_gb.toFixed(1) + " GB)"
                                          : "Little memory to spare for local models."
                        font.family: panel.mono; font.pixelSize: Math.round(panel.px * 0.9); color: panel.dim
                    }
                    Box {
                        label: parent.best ? "GET" : "BROWSE"
                        onActivated: parent.best ? root.pullModel(parent.best.id) : root.aiws("models --window ui", { close: true })
                    }
                }

                Heading { title: "Make something" }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Math.round(panel.px * 0.5)
                    rowSpacing: Math.round(panel.px * 0.5)
                    Repeater {
                        model: [["> THEME", 0], ["> APP", 1], ["> GAME", 2], ["> FIX MY PC", 3]]
                        delegate: Box {
                            required property var modelData
                            Layout.fillWidth: true
                            label: modelData[0]
                            tone: root.defaultAgent !== "" ? panel.fg : panel.faint
                            onActivated: {
                                if (root.defaultAgent === "") return
                                const st = panel.starters[modelData[1]]
                                st.prompt === "" ? root.aiws("doctor --agent --window", { close: true }) : root.makeWith(st.prompt)
                            }
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Math.round(panel.px * 0.4)
            Repeater {
                model: [["MONITOR", "monitor --window"], ["MODELS", "models --window ui"], ["CONTROL", "control"],
                        ["UPDATE", "update --window"], ["DOCTOR", "doctor --window"]]
                delegate: Box {
                    required property var modelData
                    Layout.fillWidth: true
                    label: modelData[0]
                    onActivated: root.aiws(modelData[1], { close: true })
                }
            }
        }

        // the desk on desktop 1: its panels back in place (nothing closes), the desk's windows
        // started afresh (its shell session kept), or a fresh shell (everything running in the
        // Desktop Shell closes: a second click within a few seconds confirms)
        RowLayout {
            Layout.fillWidth: true
            spacing: Math.round(panel.px * 0.4)
            Box {
                Layout.fillWidth: true
                label: "PANELS BACK"
                onActivated: root.aiws("desk place", { close: true })
            }
            Box {
                Layout.fillWidth: true
                label: "RESET DESK"
                onActivated: root.aiws("desk reset", { close: true })
            }
            Box {
                id: freshBox
                property bool armed: false
                Layout.fillWidth: true
                tone: armed ? panel.amber : panel.fg
                lit: armed
                label: armed ? "CLOSE ALL IN IT?" : "FRESH SHELL"
                onActivated: {
                    if (!armed) {
                        armed = true
                        disarm.restart()
                        return
                    }
                    armed = false
                    root.aiws("desk fresh --yes", { close: true })
                }
                Timer { id: disarm; interval: 4000; onTriggered: freshBox.armed = false }
            }
        }
    }
}
