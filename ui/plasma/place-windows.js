function apply() {
    var list = workspace.stackingOrder;
    for (var i = 0; i < list.length; i++) {
        var c = list[i];
        var t = "" + (c.caption || "") + " " + (c.resourceName || "") + " " + (c.resourceClass || "");
        var g = null;
        if (t.indexOf("aiws-term") !== -1 || t.indexOf("Desktop Shell") !== -1)
            g = {x:14, y:14, width:1465, height:1008};
        else if (t.indexOf("aiws-cpu") !== -1 || t.indexOf("[1] CPU") !== -1)
            g = {x:1491, y:14, width:415, height:240};
        else if (t.indexOf("aiws-gpu") !== -1 || t.indexOf("[2] GPU") !== -1)
            g = {x:1491, y:266, width:415, height:226};
        else if (t.indexOf("aiws-proc") !== -1 || t.indexOf("[3] MEM") !== -1)
            g = {x:1491, y:504, width:415, height:518};
        if (g) {
            c.minimized = false;
            try { c.frameGeometry = g; } catch (e) {}
        }
    }
}
apply();
if (workspace.windowAdded) workspace.windowAdded.connect(apply);
