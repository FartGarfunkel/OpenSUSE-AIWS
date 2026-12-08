import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// One agent line, like Omarchy's: mark, name + plan/version, star, launch.
// Uninstalled agents (under "More agents") get an Install button instead.
Rectangle {
    id: row
    property var agent
    readonly property bool isDefault: !!agent && agent.default

    Layout.fillWidth: true
    implicitHeight: content.implicitHeight + Kirigami.Units.smallSpacing * 2
    radius: 6
    color: hover.hovered ? root.pal.surfaceHi : root.pal.surface
    border.width: 1
    border.color: isDefault ? Qt.rgba(0.45, 0.73, 0.15, 0.55) : root.pal.border

    HoverHandler { id: hover }

    RowLayout {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Kirigami.Units.smallSpacing * 2
        anchors.rightMargin: Kirigami.Units.smallSpacing
        spacing: Kirigami.Units.smallSpacing * 2

        AgentMark { agent: row.agent; dimmed: !row.agent.installed }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents.Label {
                    text: row.agent.name
                    color: row.agent.installed ? root.pal.text : root.pal.dim
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    Layout.fillWidth: !row.agent.installed
                }
                PlasmaComponents.Label {
                    visible: row.agent.running
                    text: i18n("running")
                    color: root.pal.accent
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.6)
                    font.weight: Font.DemiBold
                }
            }
            PlasmaComponents.Label {
                Layout.fillWidth: true
                text: row.agent.installed
                      ? row.agent.vendor + (row.agent.version ? "  ·  v" + row.agent.version : "")
                        + (row.isDefault ? "  ·  " + i18n("default") : "")
                      : row.agent.description
                color: row.isDefault ? root.pal.accent : root.pal.faint
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                elide: Text.ElideRight
                QQC2.ToolTip.text: row.agent.description
                QQC2.ToolTip.visible: hover.hovered && truncated
            }
            PlasmaComponents.Label {
                // usage meter from the agent's own local logs (aiws agent usage)
                readonly property var u: row.agent.usage ? row.agent.usage.today : null
                visible: !!u && u.tokens > 0
                function human(n) { return n >= 1e9 ? (n / 1e9).toFixed(1) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M"
                                           : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(n) }
                text: u ? i18n("today %1 tokens", human(u.tokens)) + (u.cost > 0 ? "  ·  $" + u.cost.toFixed(2) : "")
                          + (row.agent.usage["5h"].tokens > 0 ? "  ·  " + i18n("5 h: %1", human(row.agent.usage["5h"].tokens)) : "")
                        : ""
                color: root.pal.teal
                font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.58)
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }

        IconButton {
            visible: row.agent.installed
            icon.name: row.isDefault ? "starred-symbolic" : "non-starred-symbolic"
            tinted: true
            tint: row.isDefault ? root.pal.accent : root.pal.dim
            opacity: row.isDefault || hover.hovered ? 1 : 0.55
            tip: row.isDefault ? i18n("Default agent") : i18n("Make %1 the default agent", row.agent.name)
            onClicked: if (!row.isDefault) root.setDefault(row.agent.id)
        }
        IconButton {
            visible: row.agent.installed
            icon.name: "utilities-terminal-symbolic"
            tinted: true
            tint: root.pal.teal
            tip: i18n("Launch %1", row.agent.name)
            onClicked: root.launchAgent(row.agent.id)
        }
        PlasmaComponents.Button {
            visible: !row.agent.installed
            text: i18n("Install")
            icon.name: "download"
            flat: !hover.hovered
            onClicked: root.installAgent(row.agent.id)
            QQC2.ToolTip.text: i18n("aiws agent install %1 (opens a terminal)", row.agent.id)
            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
        }
    }

    TapHandler {
        // double-click anywhere on an installed line launches it
        enabled: row.agent.installed
        onDoubleTapped: root.launchAgent(row.agent.id)
    }
}
