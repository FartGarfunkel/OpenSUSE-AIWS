import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// A local model line, like Omarchy's local-models lines: name, memory and
// fit for this PC, running state, play (chat) and stop (unload).
Rectangle {
    id: row
    property var model_

    readonly property var fitInfo: ({
        "fits": [root.pal.accent, i18n("fits")],
        "slow": [root.pal.teal, i18n("fits, slow on CPU")],
        "tight": [root.pal.amber, i18n("tight")],
        "too-big": [root.pal.red, i18n("too big")],
        "needs-gpu": [root.pal.faint, i18n("needs GPU")]
    })
    readonly property var fit: fitInfo[model_.fit] || [root.pal.faint, model_.fit]

    Layout.fillWidth: true
    implicitHeight: content.implicitHeight + Kirigami.Units.smallSpacing * 2
    radius: 6
    color: hover.hovered ? root.pal.surfaceHi : root.pal.surface
    border.width: 1
    border.color: model_.loaded ? Qt.rgba(0.21, 0.73, 0.67, 0.6) : root.pal.border

    HoverHandler { id: hover }

    RowLayout {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Kirigami.Units.smallSpacing * 2
        anchors.rightMargin: Kirigami.Units.smallSpacing
        spacing: Kirigami.Units.smallSpacing * 2

        Rectangle {
            implicitWidth: Math.round(Kirigami.Units.gridUnit * 1.7)
            implicitHeight: implicitWidth
            radius: Math.round(width * 0.28)
            color: Qt.rgba(0.21, 0.73, 0.67, row.model_.loaded ? 0.22 : 0.10)
            border.width: 1
            border.color: Qt.rgba(0.21, 0.73, 0.67, row.model_.loaded ? 0.8 : 0.35)
            Kirigami.Icon {
                anchors.centerIn: parent
                width: Kirigami.Units.iconSizes.small; height: width
                source: "view-process-system"
                isMask: true
                color: row.model_.loaded ? root.pal.teal : root.pal.dim
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents.Label {
                    Layout.fillWidth: true
                    text: row.model_.name
                    color: root.pal.text
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
            }
            RowLayout {
                spacing: Kirigami.Units.smallSpacing
                PlasmaComponents.Label {
                    text: row.model_.loaded ? "▶ " + i18n("running") : i18n("stopped")
                    color: row.model_.loaded ? root.pal.teal : root.pal.faint
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                    font.weight: row.model_.loaded ? Font.DemiBold : Font.Normal
                }
                PlasmaComponents.Label {
                    text: "·  " + row.model_.size_gb.toFixed(1) + " GB"
                          + (row.model_.params ? "  ·  " + row.model_.params : "")
                    color: root.pal.faint
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                }
                Rectangle {
                    implicitWidth: Kirigami.Units.smallSpacing * 1.5; implicitHeight: implicitWidth
                    radius: width / 2
                    color: row.fit[0]
                }
                PlasmaComponents.Label {
                    text: row.fit[1]
                    color: row.fit[0]
                    font.pixelSize: Math.round(Kirigami.Units.gridUnit * 0.62)
                }
                Item { Layout.fillWidth: true }
            }
        }

        IconButton {
            icon.name: "media-playback-start-symbolic"
            tinted: true
            tint: root.pal.accent
            tip: row.model_.loaded ? i18n("Chat with %1", row.model_.id) : i18n("Start %1 and chat", row.model_.id)
            onClicked: root.runModel(row.model_.id)
        }
        IconButton {
            icon.name: "media-playback-stop-symbolic"
            enabled: row.model_.loaded
            opacity: enabled ? 1 : 0.35
            tinted: true
            tint: root.pal.red
            tip: i18n("Unload %1 (frees its memory)", row.model_.id)
            onClicked: root.stopModel(row.model_.id)
        }
    }
}
