// AIWS Retro (once per account, run by plasmashell): the bar's desktop switcher in one row
// of numbered boxes, matching the bar's other boxes
var ps = panels();
for (var i = 0; i < ps.length; i++) {
    var ws = ps[i].widgets("org.opensuse.aiws.desktops");
    for (var j = 0; j < ws.length; j++) {
        ws[j].currentConfigGroup = ["General"];
        if (ws[j].readConfig("style", "") === "retro") ws[j].writeConfig("layout", "row");
    }
}
