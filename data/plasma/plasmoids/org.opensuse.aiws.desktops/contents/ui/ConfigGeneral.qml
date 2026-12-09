import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    property string cfg_style
    property string cfg_layout
    property alias cfg_showOccupied: occupied.checked
    property alias cfg_scale: scale.value

    Kirigami.FormLayout {
        QQC2.ComboBox {
            id: style
            Kirigami.FormData.label: i18n("Show desktops as:")
            textRole: "text"
            valueRole: "value"
            model: [
                { text: i18n("Boxes (small screens)"), value: "boxes" },
                { text: i18n("Dots (a pill for the current one)"), value: "dots" },
                { text: i18n("Numbers (like Omarchy's bar)"), value: "numbers" }
            ]
            Component.onCompleted: currentIndex = Math.max(0, indexOfValue(cfg_style))
            onActivated: cfg_style = currentValue
        }
        QQC2.ComboBox {
            id: layoutBox
            Kirigami.FormData.label: i18n("Arrange:")
            textRole: "text"
            valueRole: "value"
            model: [
                { text: i18n("Grid (2 rows)"), value: "grid" },
                { text: i18n("One row"), value: "row" }
            ]
            Component.onCompleted: currentIndex = Math.max(0, indexOfValue(cfg_layout || "grid"))
            onActivated: cfg_layout = currentValue
        }
        QQC2.CheckBox {
            id: occupied
            text: i18n("Highlight desktops that have windows")
        }
        RowLayout {
            Kirigami.FormData.label: i18n("Size:")
            QQC2.Slider {
                id: scale
                from: 60; to: 160; stepSize: 10
                Layout.preferredWidth: Kirigami.Units.gridUnit * 10
            }
            QQC2.Label { text: scale.value + " %" }
        }
        QQC2.Label {
            Layout.maximumWidth: Kirigami.Units.gridUnit * 22
            wrapMode: Text.Wrap
            opacity: 0.7
            text: i18n("Click a desktop to go there; scroll to move between them. The classic openSUSE pager (with window outlines) comes back with “aiws desktop desktops pager” or in the AIWS Control Center.")
        }
    }
}
