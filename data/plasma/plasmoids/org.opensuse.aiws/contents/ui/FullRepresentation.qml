import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// The popup: Omarchy's agents panel on Plasma. Header with status chips,
// Agents, Local models, Make something, and a footer of AIWS tools.
Item {
    id: full

    Layout.preferredWidth: Kirigami.Units.gridUnit * (retro ? 28 : 24)
    Layout.preferredHeight: Kirigami.Units.gridUnit * 34
    Layout.minimumWidth: Kirigami.Units.gridUnit * 20
    Layout.minimumHeight: Kirigami.Units.gridUnit * 20

    // Dark surfaces whatever the Plasma colour scheme is.
    Kirigami.Theme.colorSet: Kirigami.Theme.Complementary
    Kirigami.Theme.inherit: false

    property bool showMore: false
    // inside AIWS Retro the panel is a phosphor terminal (RetroPanel.qml)
    readonly property bool retro: !!root.status && !!root.status.retro && root.status.retro.running
    // First run: the four headline agents up front, the rest under "More agents".
    readonly property var featured: root.agentsInstalled.length === 0 ? root.agentsMore.slice(0, 4) : []
    readonly property var moreList: root.agentsMore.slice(featured.length)
    readonly property var s: root.status
    readonly property int pad: Kirigami.Units.smallSpacing * 3

    function cpuShort(cpu) {
        return (cpu || "").replace(/\((R|TM)\)/g, "").replace(/ CPU.*$/, "").replace(/ with .*$/, "")
                          .replace(/\s+\d+-Core Processor/, "").replace(/\s+/g, " ").trim()
    }

    readonly property var starters: [
        { label: i18n("Theme"), icon: "draw-brush", tint: root.pal.accent,
          tip: i18n("A new desktop theme, made by your agent"),
          prompt: "Make me a new desktop theme for this openSUSE AIWS machine (KDE Plasma). Ask me for a mood or a few colours first, then build it: a Plasma colour scheme, a matching Konsole/terminal profile and a wallpaper, and apply them. Keep the AIWS Geeko theme as a fallback I can switch back to. Use the aiws skill." },
        { label: i18n("App"), icon: "applications-development", tint: root.pal.teal,
          tip: i18n("A small desktop app, built and installed for you"),
          prompt: "Help me build a small desktop app for this openSUSE AIWS machine. Ask me what it should do first. Build it in ~/Work with Python and Qt (PySide6, already available), keep it to a single project folder, add a .desktop launcher in ~/.local/share/applications and run it when done. Use the aiws skill." },
        { label: i18n("Game"), icon: "applications-games", tint: root.pal.amber,
          tip: i18n("A browser game in one HTML file"),
          prompt: "Make me a small game as a single self-contained HTML file in ~/Games (three.js or plain canvas; no build step, must work offline once loaded). Ask me for an idea or surprise me, then open it in the browser and tell me the controls." },
        { label: i18n("Fix my PC"), icon: "tools-wizard", tint: root.pal.red,
          tip: i18n("aiws doctor --agent: the agent reads a health report and proposes fixes"),
          prompt: "" }
    ]

    RetroPanel {
        anchors.fill: parent
        visible: full.retro
        starters: full.starters
    }

    Rectangle {
        anchors.fill: parent
        visible: !full.retro
        color: root.pal.bg
        radius: 8
        border.width: 1
        border.color: root.pal.border
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: full.pad
        spacing: Kirigami.Units.smallSpacing * 2
        visible: !full.retro

        // ---- header --------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing * 2
            Image {
                source: Qt.resolvedUrl("../images/aiws-start.png")
                sourceSize: Qt.size(Kirigami.Units.iconSizes.medium * 2, Kirigami.Units.iconSizes.medium * 2)
                Layout.preferredWidth: Kirigami.Units.iconSizes.medium + 4
                Layout.preferredHeight: Layout.preferredWidth
                smooth: true
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                RowLayout {
                    spacing: Kirigami.Units.smallSpacing
                    PlasmaComponents.Label {
                        text: "AIWS"
                        color: root.pal.text
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 1.15)
                        font.weight: Font.Bold
                        font.letterSpacing: 1.5
                    }
                    PlasmaComponents.Label {
                        visible: !!full.s
                        text: full.s ? full.s.version : ""
                        color: root.pal.faint
                        font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                        Layout.alignment: Qt.AlignBottom
                        Layout.bottomMargin: 3
                    }
                }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    text: full.s ? full.cpuShort(full.s.machine.cpu) + "  ·  " + Math.round(full.s.machine.ram_gib) + " GB RAM  ·  "
                                   + (full.s.machine.accel === "cpu" ? i18n("CPU inference") : full.s.machine.gpu)
                                 : (root.lastError || i18n("Reading status…"))
                    color: root.pal.dim
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                    elide: Text.ElideRight
                }
            }
            IconButton {
                icon.name: "view-refresh-symbolic"
                tip: i18n("Refresh")
                tinted: true
                tint: root.pal.dim
                onClicked: root.refresh()
                RotationAnimator on rotation {
                    running: root.loading
                    from: 0; to: 360; duration: 900; loops: Animation.Infinite
                    onRunningChanged: if (!running) parent.rotation = 0
                }
            }
        }

        // ---- status chips ------------------------------------------------
        Flow {
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing
            visible: !!full.s

            Chip {
                readonly property bool on: full.s && full.s.account.passwordless
                text: on ? i18n("PASSWORDLESS") : i18n("PASSWORDS ON")
                iconName: on ? "security-low-symbolic" : "security-high-symbolic"
                filled: on
                tint: on ? root.pal.accent : root.pal.dim
                clickable: true
                tip: on ? i18n("No sudo or admin password prompts, automatic login.\nChange in the Control Center.")
                        : i18n("sudo and admin dialogs ask for your password.\nChange in the Control Center.")
                onClicked: root.aiws("control", { close: true })
            }
            Chip {
                visible: !!full.s && full.s.power.available
                readonly property string p: full.s ? full.s.power.short : ""
                text: p.toUpperCase()
                tint: p === "max" ? root.pal.amber : p === "eco" ? root.pal.accent : root.pal.teal
                clickable: true
                tip: i18n("Power profile: %1. Click to switch (%2).", full.s ? full.s.power.profile : "", full.s ? full.s.power.choices.join(" → ") : "")
                onClicked: root.cyclePower()
            }
            Chip {
                readonly property bool on: !!full.s && !!full.s.perf && full.s.perf.on
                text: on ? i18n("AI MAX ON") : i18n("AI MAX")
                iconName: "speedometer-symbolic"
                filled: on
                tint: on ? root.pal.amber : root.pal.dim
                clickable: true
                tip: on ? i18n("AI Performance mode is on:\n%1\n\nClick to go back to normal settings.",
                               (full.s.perf.notes || []).map(n => "• " + n).join("\n"))
                        : i18n("Click for full speed for local AI: performance power profile, AI gets priority, models stay loaded, background maintenance paused. Memory limits stay on.")
                onClicked: root.aiws("perf " + (on ? "off" : "on"))
            }
            Chip {
                readonly property bool up: full.s && full.s.models.ollama_up
                text: up ? i18n("OLLAMA ON") : i18n("OLLAMA OFF")
                tint: up ? root.pal.teal : root.pal.faint
                clickable: true
                tip: up ? i18n("Ollama is serving local models. Click for the model manager.")
                        : (full.s && full.s.models.ollama_installed
                           ? i18n("Ollama is installed but stopped. It starts with the first model you run.")
                           : i18n("Ollama installs with the first model you download."))
                onClicked: root.aiws("models --window ui", { close: true })
            }
            Chip {
                text: root.coreOk ? i18n("CORE OK") : i18np("CORE · 1 ISSUE", "CORE · %1 ISSUES", full.s ? Math.max(1, full.s.core.problems.length) : 1)
                iconName: root.coreOk ? "checkmark-symbolic" : "data-warning"
                tint: root.coreOk ? root.pal.accent : root.pal.amber
                clickable: true
                tip: {
                    if (!full.s) return ""
                    var c = full.s.core
                    var t = i18n("AIWS Core: memory pressure %1%, %2 failed units", c.psi_some.toFixed(1), c.failed_units)
                    if (c.problems.length) t += "\n" + c.problems.join("\n")
                    var ev = c.events.slice(-3).map(e => "• " + e.kind + ": " + e.msg)
                    if (ev.length) t += "\n\n" + i18n("Latest events:") + "\n" + ev.join("\n")
                    return t + "\n\n" + i18n("Click for the full doctor report.")
                }
                onClicked: root.aiws("doctor --window", { close: true })
            }
            Chip {
                visible: root.pendingUpdates > 0
                text: i18np("1 UPDATE", "%1 UPDATES", root.pendingUpdates)
                iconName: "update-none-symbolic"
                tint: root.pal.amber
                clickable: true
                tip: i18n("Tumbleweed updates are waiting. Click to update everything (system, agents, models).")
                onClicked: root.aiws("update --window", { close: true })
            }
        }

        // ---- problems / errors banner ------------------------------------
        Rectangle {
            Layout.fillWidth: true
            visible: (!!full.s && !root.coreOk) || root.lastError !== ""
            readonly property bool isError: root.lastError !== ""
            readonly property color tint: isError ? root.pal.red : root.pal.amber
            implicitHeight: banner.implicitHeight + Kirigami.Units.smallSpacing * 2
            radius: 6
            color: Qt.rgba(tint.r, tint.g, tint.b, 0.10)
            border.width: 1
            border.color: Qt.rgba(tint.r, tint.g, tint.b, 0.45)
            RowLayout {
                id: banner
                anchors.fill: parent
                anchors.leftMargin: Kirigami.Units.smallSpacing * 2
                anchors.rightMargin: Kirigami.Units.smallSpacing
                spacing: Kirigami.Units.smallSpacing
                Kirigami.Icon {
                    source: "data-warning"
                    isMask: true
                    color: parent.parent.tint
                    implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth
                }
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    text: parent.parent.isError ? root.lastError
                          : (full.s ? full.s.core.problems.join(" · ") : "")
                    color: root.pal.text
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.65)
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
                PlasmaComponents.ToolButton {
                    visible: !parent.parent.isError
                    text: i18n("Diagnose")
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.65)
                    onClicked: root.defaultAgent !== "" ? root.aiws("doctor --agent --window", { close: true })
                                                        : root.aiws("doctor --window", { close: true })
                }
            }
        }

        // ---- scrolling body -------------------------------------------------
        PlasmaComponents.ScrollView {
            id: scroll
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: availableWidth
            QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

            ColumnLayout {
                width: scroll.availableWidth
                spacing: Kirigami.Units.smallSpacing * 1.5

                // Agents ------------------------------------------------------
                SectionHeader {
                    title: i18n("Agents")
                    detail: root.agentsInstalled.length ? i18np("%1 installed", "%1 installed", root.agentsInstalled.length) : ""
                }
                PlasmaComponents.Label {
                    visible: !!full.s && root.agentsInstalled.length === 0
                    Layout.fillWidth: true
                    text: i18n("No coding agent yet. Install one, then star it to make it your default.")
                    color: root.pal.dim
                    wrapMode: Text.Wrap
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.68)
                }
                Repeater {
                    model: root.agentsInstalled.concat(full.featured)
                    delegate: AgentRow { agent: modelData }
                }

                // More agents (collapsible) ------------------------------------
                Rectangle {
                    visible: full.moreList.length > 0
                    Layout.fillWidth: true
                    implicitHeight: moreRow.implicitHeight + Kirigami.Units.smallSpacing
                    radius: 6
                    color: moreMouse.containsMouse ? root.pal.surface : "transparent"
                    RowLayout {
                        id: moreRow
                        anchors.fill: parent
                        anchors.leftMargin: Kirigami.Units.smallSpacing
                        spacing: Kirigami.Units.smallSpacing
                        Kirigami.Icon {
                            source: full.showMore ? "go-down-symbolic" : "go-next-symbolic"
                            isMask: true; color: root.pal.dim
                            implicitWidth: Kirigami.Units.iconSizes.small; implicitHeight: implicitWidth
                        }
                        PlasmaComponents.Label {
                            Layout.fillWidth: true
                            text: i18n("More agents (%1)", full.moreList.length)
                            color: root.pal.dim
                            font.weight: Font.DemiBold
                        }
                    }
                    MouseArea {
                        id: moreMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: full.showMore = !full.showMore
                    }
                }
                Repeater {
                    model: full.showMore ? full.moreList : []
                    delegate: AgentRow { agent: modelData }
                }

                // Local models ------------------------------------------------
                SectionHeader {
                    title: i18n("Local models")
                    detail: full.s ? i18n("budget ≈ %1 GB", full.s.machine.model_budget_gib) : ""
                    IconButton {
                        icon.name: "list-add-symbolic"
                        tinted: true; tint: root.pal.accent
                        tip: i18n("Browse and download models")
                        onClicked: root.aiws("models --window ui", { close: true })
                    }
                }
                Repeater {
                    model: root.chatModels
                    delegate: ModelRow { model_: modelData }
                }
                Rectangle {
                    // nothing installed: one-click "Get <best model for this PC>"
                    visible: !!full.s && root.chatModels.length === 0
                    Layout.fillWidth: true
                    implicitHeight: bestCol.implicitHeight + Kirigami.Units.smallSpacing * 4
                    radius: 6
                    color: root.pal.surface
                    border.width: 1
                    border.color: root.pal.border
                    readonly property var best: full.s ? full.s.models.best : null
                    ColumnLayout {
                        id: bestCol
                        anchors.fill: parent
                        anchors.margins: Kirigami.Units.smallSpacing * 2
                        spacing: Kirigami.Units.smallSpacing
                        PlasmaComponents.Label {
                            Layout.fillWidth: true
                            text: parent.parent.best
                                  ? i18n("Run AI offline on this PC. Best fit: <b>%1</b> (%2 GB)%3", parent.parent.best.name,
                                         parent.parent.best.size_gb.toFixed(1),
                                         parent.parent.best.note ? " · " + parent.parent.best.note : "")
                                  : i18n("This PC has little memory to spare for local models. Browse the catalog anyway.")
                            textFormat: Text.StyledText
                            color: root.pal.dim
                            wrapMode: Text.Wrap
                            font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.68)
                        }
                        PlasmaComponents.Button {
                            visible: !!parent.parent.best
                            text: parent.parent.best ? i18n("Get %1", parent.parent.best.id) : ""
                            icon.name: "download"
                            onClicked: root.pullModel(parent.parent.best.id)
                        }
                    }
                }

                // Make something ------------------------------------------------
                SectionHeader { title: i18n("Make something") }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Kirigami.Units.smallSpacing * 1.5
                    rowSpacing: Kirigami.Units.smallSpacing * 1.5
                    Repeater {
                        model: full.starters
                        delegate: MakeTile {
                            label: modelData.label
                            iconName: modelData.icon
                            tint: modelData.tint
                            tip: modelData.tip
                            enabled: root.defaultAgent !== ""
                            onActivated: modelData.prompt === "" ? root.aiws("doctor --agent --window", { close: true })
                                                                 : root.makeWith(modelData.prompt)
                        }
                    }
                }
                PlasmaComponents.Label {
                    visible: !!full.s && root.defaultAgent === ""
                    Layout.fillWidth: true
                    text: i18n("Star an agent above to make it your default; these hand it a starter task.")
                    color: root.pal.faint
                    wrapMode: Text.Wrap
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                }
                Item { implicitHeight: Kirigami.Units.smallSpacing }
            }
        }

        // ---- footer ------------------------------------------------------------
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: root.pal.border }
        RowLayout {
            Layout.fillWidth: true
            spacing: 0
            Repeater {
                model: [
                    { label: i18n("Monitor"), icon: "office-chart-area-stacked", cmd: "monitor --window" },
                    { label: i18n("Models"), icon: "view-process-system", cmd: "models --window ui" },
                    { label: i18n("Control"), icon: "configure-symbolic", cmd: "control", tip: i18n("AIWS Control Center") },
                    { label: i18n("Reset desk"), icon: "view-refresh-symbolic", cmd: "desk reset",
                      tip: i18n("Desktop 1's AIWS Workstation desk: close it and start it fresh") },
                    { label: i18n("Update"), icon: "system-software-update-symbolic", cmd: "update --window" },
                    { label: i18n("Doctor"), icon: "dialog-information", cmd: "doctor --window", tip: i18n("Health report") }
                ]
                delegate: PlasmaComponents.ToolButton {
                    Layout.fillWidth: true
                    display: QQC2.AbstractButton.TextUnderIcon
                    icon.name: modelData.icon
                    icon.width: Kirigami.Units.iconSizes.smallMedium
                    icon.height: Kirigami.Units.iconSizes.smallMedium
                    icon.color: root.pal.teal
                    text: modelData.label
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                    onClicked: root.aiws(modelData.cmd, { close: true })
                    QQC2.ToolTip.text: modelData.tip || ("aiws " + modelData.cmd)
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                }
            }
        }
    }
}
