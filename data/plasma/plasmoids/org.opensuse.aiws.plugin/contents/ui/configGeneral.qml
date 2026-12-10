/*
 * AIWS: which Omarchy plugin this bar item shows (its settings page). The list is the
 * installed plugins with a bar widget (aiws-plugin-slot list); add more in the AIWS
 * Control Center (Plugins).
 */
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasma5support as P5Support

Kirigami.FormLayout {
    id: page

    property string cfg_pluginId
    property string cfg_label
    property var choices: []

    P5Support.DataSource {
        engine: "executable"
        connectedSources: ["/usr/libexec/aiws/aiws-plugin-slot list"]
        onNewData: (source, data) => {
            disconnectSource(source)
            try { page.choices = JSON.parse(String(data.stdout || "[]")) } catch (e) { page.choices = [] }
        }
    }

    QQC2.ComboBox {
        Kirigami.FormData.label: "Omarchy plugin:"
        enabled: page.choices.length > 0
        model: page.choices.map(c => c.name)
        currentIndex: page.choices.findIndex(c => c.id === page.cfg_pluginId)
        onActivated: (i) => {
            page.cfg_pluginId = page.choices[i].id
            page.cfg_label = page.choices[i].name
        }
    }
    QQC2.Label {
        Layout.maximumWidth: Kirigami.Units.gridUnit * 26
        wrapMode: Text.Wrap
        text: page.choices.length > 0
            ? "Omarchy's shell draws this plugin's widget where this item is on the bar; move the item and the widget follows. More plugins: AIWS Control Center › Plugins."
            : "No Omarchy plugin with a bar widget is installed yet: add one in the AIWS Control Center (Plugins), then pick it here."
    }
}
