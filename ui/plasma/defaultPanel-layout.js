var panel = new Panel
var panelScreen = panel.screen

// Stock Tumbleweed / Plasma 6 bottom bar. Leave unlocked so the user
// can edit it like any other distro (right-click panel → Edit Panel).
panel.location = "bottom"
panel.hiding = "none"
panel.height = 2 * Math.ceil(gridUnit * 2.5 / 2)

const maximumAspectRatio = 21/9;
if (panel.formFactor === "horizontal") {
    const geo = screenGeometry(panelScreen);
    const maximumWidth = Math.ceil(geo.height * maximumAspectRatio);
    if (geo.width > maximumWidth) {
        panel.alignment = "center";
        panel.minimumLength = maximumWidth;
        panel.maximumLength = maximumWidth;
    }
}

var kickoff = panel.addWidget("org.kde.plasma.kickoff")
kickoff.currentConfigGroup = ["General"]
kickoff.writeConfig("icon", "/usr/share/pixmaps/aiws-start.png")
kickoff.writeConfig("favoritesPortedToKAstats", false)
kickoff.writeConfig("favorites", "preferred://browser,applications:org.kde.discover.desktop,applications:aiws-flathub.desktop,applications:org.opensuse.YaST.desktop,applications:aiws-yast-software.desktop,applications:it.mijorus.gearlever.desktop,applications:aiws-opi.desktop,applications:aiws-snap-store.desktop,applications:org.kde.dolphin.desktop,applications:systemsettings.desktop")

panel.addWidget("org.kde.plasma.pager")

var tasks = panel.addWidget("org.kde.plasma.icontasks")
tasks.currentConfigGroup = ["General"]
tasks.writeConfig("launchers", "applications:org.kde.dolphin.desktop,applications:kitty.desktop,applications:systemsettings.desktop")

panel.addWidget("org.kde.plasma.marginsseparator")

var langIds = ["as","bn","bo","brx","doi","gu","hi","ja","kn","ko","kok","ks","lep","mai","ml","mni","mr","ne","or","pa","sa","sat","sd","si","ta","te","th","ur","vi","zh_CN","zh_TW"]
if (langIds.indexOf(languageId) != -1) {
    panel.addWidget("org.kde.plasma.kimpanel");
}

panel.addWidget("org.kde.plasma.systemtray")
panel.addWidget("org.kde.plasma.digitalclock")
panel.addWidget("org.kde.plasma.showdesktop")
