import QtQuick
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents
import org.kde.kirigami as Kirigami

// Small flat icon button with a tooltip.
PlasmaComponents.ToolButton {
    id: btn
    property string tip: ""
    property color tint: root.pal.text
    property bool tinted: false

    display: QQC2.AbstractButton.IconOnly
    icon.width: Kirigami.Units.iconSizes.small
    icon.height: Kirigami.Units.iconSizes.small
    icon.color: tinted ? tint : Kirigami.Theme.textColor
    implicitWidth: Math.round(Kirigami.Units.gridUnit * 1.6)
    implicitHeight: implicitWidth
    text: tip

    QQC2.ToolTip.text: tip
    QQC2.ToolTip.visible: tip !== "" && hovered
    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
}
