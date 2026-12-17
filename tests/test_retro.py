"""AIWS Retro (src/aiws/retro.py, retro_art.py): the retro desktop on Plasma.

- colours: presets and any colour; a dark phosphor is lifted to stay readable; amber
  phosphor gets a different warning colour
- every generated SVG parses; every Kvantum element its config names is drawn
- file types map to the retro icons
- the environment manager: Plasma's look is saved before Retro's goes in, and put back
  exactly (keys that were absent are removed again); what you change inside Retro stays
  with Retro; a second Plasma login does nothing
- the launcher index reads .desktop files the way Plasma does
- the session switcher knows the third desktop
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import pathlib
import re
import sys
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
import xml.dom.minidom as minidom

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_T = tempfile.mkdtemp()
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(aiws_test_env.ROOT, _v.lower())

from aiws import retro, retro_art as art, session  # noqa: E402


class Colours(unittest.TestCase):
    def test_norm(self):
        self.assertEqual(art.norm("green"), "#33ff66")
        self.assertEqual(art.norm("AMBER"), "#ffb000")
        self.assertEqual(art.norm("#0F8"), "#00ff88")
        self.assertEqual(art.norm("255,176,0"), "#ffb000")
        for bad in ("", "nope", "#12345", "300,0,0", "#gggggg"):
            with self.assertRaises(ValueError):
                art.norm(bad)

    def test_palette(self):
        p = art.palette("green")
        u = p["ui"]
        self.assertEqual(p["id"], "aiws-retro")
        self.assertEqual(u["fg"], "#33ff66")
        self.assertLess(art.luma(u["bg0"]), 0.05)              # near black
        self.assertNotEqual(u["selection"], u["fg"])           # lists: a lit bar, not inverse
        self.assertEqual(p["terminal"]["font"], art.FONT)
        dark = art.palette("#0000ff")["ui"]["fg"]
        self.assertGreater(art.luma(dark), art.luma("#0000ff"))  # lifted toward white
        self.assertNotEqual(art.palette("amber")["ui"]["neutral"], art.palette("amber")["ui"]["fg"])

    def test_kde_colors(self):
        text = art.kde_colors(art.palette("amber"))
        for group in ("[Colors:View]", "[Colors:Window]", "[Colors:Selection]", "[WM]", "[General]"):
            self.assertIn(group, text)
        self.assertIn("ColorScheme=AIWSRetro", text)
        self.assertIn("ForegroundNormal=255,176,0", text)


class Artwork(unittest.TestCase):
    def test_svgs_parse(self):
        p = art.palette("green")
        svgs = {**{f"aurorae/{k}": v for k, v in art.aurorae(p).items() if k.endswith(".svg")},
                **{f"style/{k}": v for k, v in art.plasma_style().items() if k.endswith(".svg")},
                **{f"icon/{k}": v for k, v in art.RETRO_ICONS.items()},
                "kvantum": art.kvantum(p)[f"{art.KVANTUM}/{art.KVANTUM}.svg"],
                "wallpaper": art.wallpaper_svg(p, 640, 360)}
        for name, svg in svgs.items():
            with self.subTest(name=name):
                minidom.parseString(svg)
        minidom.parseString(art.fontconfig())

    def test_aurorae(self):
        files = art.aurorae(art.palette())
        for f in ("decoration.svg", "close.svg", "minimize.svg", "maximize.svg", "restore.svg",
                  "metadata.desktop", f"{art.AURORAE}rc"):
            self.assertIn(f, files)
        deco = files["decoration.svg"]
        for piece in ("topleft", "top", "topright", "left", "center", "right", "bottomleft", "bottom", "bottomright"):
            self.assertIn(f'id="decoration-{piece}"', deco)
            self.assertIn(f'id="decoration-inactive-{piece}"', deco)
        self.assertIn('id="decoration-maximized-center"', deco)
        for state in ("active", "inactive", "hover", "pressed"):
            self.assertIn(f'id="{state}-center"', files["close.svg"])
        rc = files[f"{art.AURORAE}rc"]
        # Aurorae clamps the side borders to 4..6 px at the "Normal" border size
        self.assertIn(f"BorderLeft={art.BORDER}", rc)
        self.assertTrue(4 <= art.BORDER <= 6)

    def test_kvantum_elements_exist(self):
        files = art.kvantum(art.palette())
        conf, svg = files[f"{art.KVANTUM}/{art.KVANTUM}.kvconfig"], files[f"{art.KVANTUM}/{art.KVANTUM}.svg"]
        ids = set(re.findall(r'id="([^"]+)"', svg))
        frames = set(re.findall(r"^frame\.element=(\S+)", conf, re.M))
        interiors = set(re.findall(r"^interior\.element=(\S+)", conf, re.M))
        for el in frames - {"focus"}:
            self.assertIn(f"{el}-normal-top", ids, el) if f"{el}-normal-top" in ids else \
                self.assertTrue(any(i.startswith(f"{el}-") and i.endswith("-top") for i in ids), el)
        self.assertIn("focus-top", ids)
        for el in interiors:
            self.assertTrue(any(i == f"{el}-normal" or i.startswith(f"{el}-") for i in ids), el)
        for el in ("checkbox-normal", "checkbox-checked-normal", "radio-checked-normal", "arrow-down-normal",
                   "menuitem-pressed", "itemview-toggled"):
            self.assertIn(el, ids)

    def test_plasma_style(self):
        files = art.plasma_style()
        self.assertIn('"Id": "aiws-retro"', files["metadata.json"])
        self.assertIn("[BlurBehindEffect]\nenabled=false", files["plasmarc"])
        for f in ("dialogs/background.svg", "widgets/panel-background.svg", "widgets/tasks.svg",
                  "widgets/tooltip.svg", "widgets/lineedit.svg", "widgets/viewitem.svg"):
            self.assertIn("current-color-scheme", files[f])

    def test_mime_icons(self):
        cases = {"image-png.svg": "picture", "video-mp4": "movie", "audio-x-flac": "sound",
                 "application-pdf": "pdf", "text-x-python": "code", "text-plain": "text",
                 "application-x-compressed-tar": "archive", "application-zip": "archive",
                 "application-x-shellscript": "program", "inode-directory": "folder",
                 "libreoffice-writer": "document", "application-x-whatever": "file"}
        for name, kind in cases.items():
            self.assertEqual(art.mime_icon(name), f"aiws-retro-{kind}", name)
            self.assertIn(art.mime_icon(name), art.RETRO_ICONS)
        self.assertIn("FollowsColorScheme=true", art.icon_index())


@unittest.skipUnless(shutil.which("glslangValidator"), "glslangValidator (package glslang-devel/glslang) not installed")
class ShadersCompile(unittest.TestCase):
    """Every CRT shader compiles. 1.4.0 shipped a name clash (the uniform paperGrain and a
    function paperGrain()) that KWin's string checks could not see: the effect then tried to
    compile on every frame and the desktop ran at a frame every few seconds."""

    STUB = ("uniform float destinationReferenceLuminance;\n"
            "vec4 sourceEncodingToNitsInDestinationColorspace(vec4 c) { return c; }\n"
            "vec4 nitsToDestinationEncoding(vec4 c) { return c; }\n")

    def test_every_shader_compiles(self):
        shaders = sorted((ROOT / "packaging" / "kwin-aiws-retro" / "shaders").glob("*.frag"))
        self.assertTrue(shaders)
        with tempfile.TemporaryDirectory() as t:
            for f in shaders:
                out = pathlib.Path(t) / f.name
                out.write_text(f.read_text().replace('#include "colormanagement.glsl"', self.STUB))
                r = subprocess.run(["glslangValidator", str(out)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"{f.name}:\n{r.stdout}{r.stderr}")

    def test_a_broken_shader_is_never_retried_per_frame(self):
        cpp = (ROOT / "packaging" / "kwin-aiws-retro" / "retro.cpp").read_text()
        self.assertIn("if (!m_shader && !m_shaderFailed) {", cpp)
        self.assertIn("m_shaderFailed = false;", cpp)       # only a changed setting tries again


class EnvManager(unittest.TestCase):
    """_read/_write are KDE's kreadconfig6/kwriteconfig6: an in-memory config here."""

    def setUp(self):
        self.conf = {}
        self.schemes = []
        self.saved = (retro._read, retro._write, retro._apply_scheme, retro.write_art, retro._theme_apps,
                      retro._scheme_exists)
        retro._read = lambda f, g, k: self.conf.get(retro._kid(f, g, k))
        retro._write = self._write
        retro._apply_scheme = lambda name: (self.schemes.append(name),
                                            self.conf.__setitem__(retro.SCHEME_KEY, name))
        retro.write_art = lambda p=None, force=False: []
        retro._theme_apps = lambda: None
        retro._scheme_exists = lambda name: True
        for f in (retro.ACTIVE, retro.PROFILES, retro.FONTCONF, *retro.GTK_CSS):
            f.unlink(missing_ok=True)

    def tearDown(self):
        (retro._read, retro._write, retro._apply_scheme, retro.write_art, retro._theme_apps,
         retro._scheme_exists) = self.saved

    def _write(self, f, g, k, v):
        kid = retro._kid(f, g, k)
        if v is None:
            self.conf.pop(kid, None)
        else:
            self.conf[kid] = v

    def test_round_trip(self):
        font_key = retro._kid("kdeglobals", ("General",), "font")
        deco_key = retro._kid("kwinrc", ("org.kde.kdecoration2",), "theme")
        style_key = retro._kid("plasmarc", ("Theme",), "name")
        self.conf.update({font_key: "Noto Sans,10,-1,5,400,0,0,0,0,0,0,0,0,0,0,1",
                          deco_key: "Breeze", retro.SCHEME_KEY: "AIWSGlass"})
        plasma = dict(self.conf)
        retro.env("retro")
        self.assertTrue(retro.active())
        self.assertIn(art.FONT, self.conf[font_key])
        self.assertEqual(self.conf[style_key], retro.PLASMA_STYLE)
        self.assertEqual(self.conf[retro.SCHEME_KEY], retro.SCHEME)
        self.assertTrue(retro.FONTCONF.is_file())
        css = retro.GTK_CSS[0].read_text()
        self.assertIn(art.GTK_BEGIN, css)
        # a change made inside Retro stays with Retro
        self.conf[font_key] = "VT323,12,-1,5,400,0,0,0,0,0,0,0,0,0,0,1"
        retro.env("plasma")
        self.assertFalse(retro.active())
        self.assertEqual(self.conf, plasma)                      # exactly as it was: absent keys too
        self.assertEqual(self.schemes[-1], "AIWSGlass")
        self.assertFalse(retro.FONTCONF.exists())
        self.assertNotIn(art.GTK_BEGIN, retro.GTK_CSS[0].read_text() if retro.GTK_CSS[0].exists() else "")
        retro.env("retro")
        self.assertTrue(self.conf[font_key].startswith("VT323"))
        retro.env("plasma")
        self.assertEqual(self.conf, plasma)

    def test_key_added_by_an_update(self):
        """A key a newer AIWS starts managing while Retro is already in place: Plasma's value
        is recorded before Retro first writes it, and comes back."""
        icons = retro._kid("kdeglobals", ("Icons",), "Theme")
        self.conf[icons] = "Breeze-openSUSE Dark Icons"
        real_look = retro.look
        retro.look = lambda p=None: {k: v for k, v in real_look(p).items() if k != icons}
        try:
            retro.env("retro")                          # an older AIWS: icons not managed
        finally:
            retro.look = real_look
        self.assertEqual(self.conf[icons], "Breeze-openSUSE Dark Icons")
        retro.env("retro")                              # updated AIWS, next Retro login
        self.assertEqual(self.conf[icons], art.ICON_THEME)
        retro.env("plasma")
        self.assertEqual(self.conf[icons], "Breeze-openSUSE Dark Icons")

    def test_plasma_login_is_a_no_op(self):
        self.conf["x"] = "1"
        self.assertEqual(retro.env("plasma"), [])
        self.assertEqual(self.conf, {"x": "1"})
        self.assertEqual(self.schemes, [])

    def test_gtk_block_keeps_the_rest(self):
        f = retro.GTK_CSS[0]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("@import 'colors.css';\n")
        retro._gtk(art.palette())
        retro._gtk(art.palette())                                # twice: still one block
        self.assertEqual(f.read_text().count(art.GTK_BEGIN), 1)
        retro._gtk(None)
        self.assertEqual(f.read_text(), "@import 'colors.css';\n")


class Launcher(unittest.TestCase):
    def test_menu(self):
        d = pathlib.Path(tempfile.mkdtemp())
        apps = d / "applications"
        apps.mkdir()
        (apps / "a.desktop").write_text("[Desktop Entry]\nType=Application\nName=Alpha\nName[de]=Alfa\n"
                                        "Categories=Development;IDE;\nExec=a\n")
        (apps / "b.desktop").write_text("[Desktop Entry]\nType=Application\nName=Hidden\nNoDisplay=true\nExec=b\n")
        (apps / "c.desktop").write_text("[Desktop Entry]\nType=Application\nName=Gnome Only\nOnlyShowIn=GNOME;\n")
        (apps / "d.desktop").write_text("[Desktop Entry]\nType=Application\nName=Delta\nTryExec=/nonexistent/x\n")
        (apps / "e.desktop").write_text("[Desktop Entry]\nType=Application\nName=Echo\nCategories=Game;\n"
                                        "[Desktop Action new]\nName=Not me\n")
        sub = apps / "kde4"
        sub.mkdir()
        (sub / "f.desktop").write_text("[Desktop Entry]\nType=Application\nName=Foxtrot\nCategories=Utility;\n")
        env = {k: os.environ.get(k) for k in ("XDG_DATA_DIRS", "XDG_CURRENT_DESKTOP", "LANG")}
        os.environ.update({"XDG_DATA_DIRS": str(d), "XDG_CURRENT_DESKTOP": "KDE", "LANG": "de_DE.UTF-8"})
        retro.DATA_HOME, data_home = pathlib.Path(tempfile.mkdtemp()), retro.DATA_HOME
        try:
            m = retro.menu()
        finally:
            retro.DATA_HOME = data_home
            for k, v in env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        by = {a["id"]: a for a in m["apps"]}
        self.assertEqual(set(by), {"a.desktop", "e.desktop", "kde4-f.desktop"})
        self.assertEqual(by["a.desktop"]["name"], "Alfa")
        self.assertEqual(by["a.desktop"]["section"], "DEVELOPMENT")
        self.assertEqual(by["e.desktop"]["name"], "Echo")
        self.assertEqual(by["kde4-f.desktop"]["section"], "UTILITIES")
        self.assertEqual(m["sections"], ["GAMES", "DEVELOPMENT", "UTILITIES"])
        self.assertIn("@", m["user"])
        json.dumps(m)


class Sessions(unittest.TestCase):
    def test_retro_is_a_desktop(self):
        self.assertIn("retro", session.FILES)
        self.assertEqual(session.FILES["retro"], (retro.SESSION_FILE,))
        self.assertEqual(session.KDE_BASED, ("plasma", "retro"))
        old = {k: os.environ.get(k) for k in ("XDG_CURRENT_DESKTOP", "AIWS_DESKTOP")}
        try:
            os.environ["XDG_CURRENT_DESKTOP"] = "KDE"
            os.environ["AIWS_DESKTOP"] = "retro"
            self.assertEqual(session.current(), "retro")
            os.environ.pop("AIWS_DESKTOP")
            self.assertEqual(session.current(), "plasma")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_privileged_allows_the_session(self):
        text = (ROOT / "system" / "libexec" / "aiws-privileged").read_text()
        line = next(x for x in text.splitlines() if x.strip().startswith("case $f in plasmawayland.desktop"))
        self.assertIn("aiws-retro.desktop", line)

    def test_session_files(self):
        sess = (ROOT / "data" / "retro" / "session" / "aiws-retro.desktop").read_text()
        self.assertIn("Exec=/usr/libexec/plasma-dbus-run-session-if-needed /usr/bin/startaiws-retro", sess)
        self.assertIn("DesktopNames=KDE", sess)
        start = (ROOT / "bin" / "startaiws-retro").read_text()
        self.assertIn(f"PLASMA_DEFAULT_SHELL={retro.SHELL}", start)
        self.assertIn("AIWS_DESKTOP=retro", start)
        meta = json.loads((ROOT / "data" / "retro" / "shell" / retro.SHELL / "metadata.json").read_text())
        self.assertEqual(meta["KPlugin"]["Id"], retro.SHELL)
        self.assertEqual(meta["X-Plasma-FallbackPackage"], "org.kde.plasma.desktop")
        layout = (ROOT / "data" / "retro" / "shell" / retro.SHELL / "contents" / "layout.js").read_text()
        for w in ("org.opensuse.aiws.retro.apps", "org.opensuse.aiws.retro.tasks", "org.opensuse.aiws.retro.status"):
            self.assertIn(w, layout)
            self.assertTrue((ROOT / "data" / "plasma" / "plasmoids" / w / "metadata.json").is_file())


class Packaging(unittest.TestCase):
    SPEC = (ROOT / "packaging" / "aiws.spec").read_text()

    def test_crt_effect_is_kept_matched_to_kwin(self):
        for f in ("system/libexec/aiws-retro-effect", "system/systemd/aiws-retro-effect.service",
                  "system/systemd/aiws-retro-effect-rebuild.service", "packaging/kwin6-effect-aiws-retro.spec",
                  "packaging/kwin-aiws-retro/CMakeLists.txt", "packaging/kwin-aiws-retro/shaders/retro.frag"):
            self.assertTrue((ROOT / f).is_file(), f)
        self.assertIn("aiws-retro-effect.service", self.SPEC)
        self.assertIn("cp -a packaging/kwin-aiws-retro", self.SPEC)
        self.assertIn("Recommends:     kwin6-effect-aiws-retro", self.SPEC)
        self.assertIn("enable aiws-retro-effect.service", (ROOT / "system/presets/90-aiws.preset").read_text())
        self.assertIn("aiws-retro-effect.service", (ROOT / "system/zypp/aiws-commit-plugin").read_text())
        spec = (ROOT / "packaging" / "kwin6-effect-aiws-retro.spec").read_text()
        script = (ROOT / "system" / "libexec" / "aiws-retro-effect").read_text()
        # the plugin the spec ships is the one the guard sets aside
        self.assertIn("plugins/aiws_retro.so", spec)
        self.assertIn("plugins/aiws_retro.so", script)
        self.assertIn("built-for", spec)
        self.assertNotRegex(spec, r"Requires:\s+kwin6\s*[<>=]")      # never pins KWin

    def test_screens_are_packaged(self):
        for f in ("data/retro/sddm/aiws-retro/Main.qml", "data/retro/sddm/aiws-retro/metadata.desktop",
                  "data/retro/lookandfeel/org.opensuse.aiws.retro.desktop/contents/splash/Splash.qml",
                  "data/retro/shell/org.opensuse.aiws.retro/contents/lockscreen/LockScreen.qml"):
            self.assertTrue((ROOT / f).is_file(), f)
        self.assertIn("%{_datadir}/sddm/themes/aiws-retro", self.SPEC)
        self.assertIn("%{_datadir}/plasma/look-and-feel/org.opensuse.aiws.retro.desktop", self.SPEC)
        self.assertIn("%ghost %{_datadir}/plymouth/themes/aiws-retro/*", self.SPEC)
        names = set(art.plymouth(art.palette()))
        for f in ("watermark.svg", "throbber-0001.svg", "entry.svg", "bullet.svg", "lock.svg", "aiws-retro.plymouth"):
            self.assertIn(f, names)
        touched = re.search(r"for f in (.+?); do\n  touch %\{buildroot\}%\{_datadir\}/plymouth", self.SPEC).group(1).split()
        drawn = {n.replace(".svg", ".png") for n in names}
        self.assertTrue(drawn <= set(touched), drawn - set(touched))

    def test_lock_screen_follows_kscreenlocker(self):
        qml = (ROOT / "data/retro/shell/org.opensuse.aiws.retro/contents/lockscreen/LockScreen.qml").read_text()
        for api in ("authenticator.startAuthenticating()", "authenticator.respond(", "onSucceeded", "onFailed",
                    "onPromptForSecretChanged", "Qt.quit()", "signal clearPassword()", "property string notification"):
            self.assertIn(api, qml)
        self.assertNotIn("pamTimeout", qml)        # not a kscreenlocker 6 property

    def test_login_screen(self):
        qml = (ROOT / "data/retro/sddm/aiws-retro/Main.qml").read_text()
        self.assertIn("sddm.login(", qml)
        self.assertIn("onLoginFailed", qml)
        priv = (ROOT / "system/libexec/aiws-privileged").read_text()
        block = priv[priv.index("  retro-login)"):priv.index("  retro-boot)")]
        self.assertIn("InputMethod=", block)       # no touch keyboard over the retro login


class AppIcons(unittest.TestCase):
    """Every app's icon as a phosphor line icon (aiws.retro_icons, retro_art.APP_ICONS)."""

    @staticmethod
    def picture(g, paint):
        b = bytearray(g * g * 4)
        for y in range(g):
            for x in range(g):
                c = paint(x, y)
                if c:
                    b[(y * g + x) * 4:(y * g + x) * 4 + 4] = bytes((*c, 255))
        return bytes(b)

    def test_outline_and_thin_strokes(self):
        from aiws import retro_icons as ri
        g = 12
        red, white = (200, 30, 30), (255, 255, 255)
        rgba = self.picture(g, lambda x, y: (white if x == 6 else red) if 2 <= x <= 9 and 2 <= y <= 9 else None)
        bits = ri.draw(rgba, g * 4, g)
        self.assertTrue(all(bits[2][x] for x in range(2, 10)))          # the outline
        self.assertTrue(all(bits[y][6] for y in range(2, 10)))          # the thin white stroke
        self.assertFalse(bits[5][4])                                     # flat colour stays empty
        self.assertFalse(any(bits[0]) or any(bits[11]))                  # nothing outside the shape

    def test_busy_pictures_are_simplified(self):
        from aiws import retro_icons as ri
        g = 16
        rgba = self.picture(g, lambda x, y: ((x * 97 + y * 57) % 256, (x * 31) % 256, (y * 71) % 256))
        bits = ri.draw(rgba, g * 4, g)
        inner = sum(bits[y][x] for y in range(1, g - 1) for x in range(1, g - 1))
        self.assertLessEqual(inner, 0.3 * (g - 2) ** 2)

    def test_svg_is_smooth_strokes(self):
        from aiws import retro_icons as ri
        g = 8
        bits = [[False] * g for _ in range(g)]
        for i in range(1, 7):
            bits[1][i] = bits[6][i] = bits[i][1] = bits[i][6] = True
        svg = ri.svg(bits, 32, "#33ff66")
        minidom.parseString(svg)
        self.assertIn("ColorScheme-Text", svg)
        self.assertIn("stroke-linecap:round", svg)
        self.assertNotIn("h1v1", svg)                                     # not a pixel grid
        self.assertEqual(len(ri.trace(bits)), 1)                         # one closed loop

    def test_well_known_apps_are_hand_drawn(self):
        for n in ("steam", "com.valvesoftware.Steam", "org.mozilla.firefox", "app.zen_browser.zen", "krita",
                  "org.kde.krita", "com.obsproject.Studio", "code", "dev.zed.Zed", "libreoffice-writer", "vlc"):
            self.assertIsNotNone(art.app_icon(n), n)
        for n in ("steam_icon_570", "com.jeffser.Alpaca", "something-else"):
            self.assertIsNone(art.app_icon(n), n)
        for key, svg in art.APP_ICONS.items():
            minidom.parseString(svg)
        for rx, key in art.APP_MATCH:
            self.assertIn(key, art.APP_ICONS)
            re.compile(rx)

    def test_path_icons_get_stable_names(self):
        from aiws import retro_icons as ri
        a = ri.path_name("/opt/x/icon.png")
        self.assertEqual(a, ri.path_name("/opt/x/icon.png"))
        self.assertTrue(a.startswith(ri.PREFIX))
        self.assertNotEqual(a, ri.path_name("/opt/y/icon.png"))

    def test_icon_index_lists_the_drawings(self):
        idx = art.icon_index()
        self.assertIn("gen/scalable", idx)
        self.assertIn("gen/16", idx)

    def test_quiet_svg_warnings_and_install_bursts(self):
        from aiws import retro_icons as ri
        self.assertEqual(ri.quiet_svg_rules(""), "qt.svg.warning=false")
        self.assertEqual(ri.quiet_svg_rules("kwin.*=true"), "qt.svg.warning=false;kwin.*=true")
        self.assertEqual(ri.quiet_svg_rules("qt.svg.warning=true"), "qt.svg.warning=true")   # the user's own
        unit = (ROOT / "system/systemd/user/aiws-retro-icons.service").read_text()
        self.assertIn("Environment=QT_LOGGING_RULES=qt.svg.warning=false", unit)
        self.assertIn('-newermt "60 seconds ago"', unit)        # one run after a burst of installs
        watch = (ROOT / "system/systemd/user/aiws-retro-icons.path").read_text()
        # hitting a trigger limit would stop the watching until the next login
        self.assertFalse(re.search(r"^TriggerLimit", watch, re.M))


class ColourModes(unittest.TestCase):
    def tearDown(self):
        from aiws import settings
        for k in ("retro.colors", "retro.color_strength"):
            settings.set(k, None)

    def test_default_is_the_blend(self):
        self.assertEqual(retro.colors(), "blend")
        mono, fade = retro.color_amounts()
        self.assertTrue(0 < mono < 1 and 0 < fade < 1)

    def test_strength_moves_toward_colour(self):
        from aiws import settings
        settings.set("retro.color_strength", 0)
        self.assertEqual(retro.color_amounts()[0], 1.0)
        settings.set("retro.color_strength", 100)
        self.assertEqual(retro.color_amounts()[0], 0.0)

    def test_modes(self):
        from aiws import settings
        for mode, (mono, fade) in retro.COLOR_MODES.items():
            settings.set("retro.colors", mode)
            if mode != "blend":
                self.assertEqual(retro.color_amounts(), (mono, fade))
            shader = retro.hypr_shader(0)
            self.assertIn("void main()", shader)
            self.assertEqual("tl * k" in shader, mode in ("blend", "phosphor"))
            self.assertEqual("0.075, 0.068, 0.06" in shader, mode in ("blend", "muted"))
            keys = retro.look()
            self.assertIn(retro._kid("kwinrc", ("Effect-aiws_retro",), "Fade"), keys)
        with self.assertRaises(ValueError):
            retro.set_colors("sepia")

    def test_glass_keys(self):
        from aiws import settings
        off = retro.look()
        self.assertEqual(off[retro._kid("kwinrc", ("Plugins",), "aiws-glassEnabled")], "false")
        self.assertEqual(off[retro._kid("kwinrc", ("Plugins",), "blurEnabled")], "true")    # the screensaver asks
        settings.set("retro.glass", True)
        try:
            on = retro.look()
            self.assertEqual(on[retro._kid("kwinrc", ("Plugins",), "aiws-glassEnabled")], "true")
            self.assertIn(retro._kid("kwinrc", ("Script-aiws-glass",), "activeOpacity"), on)
        finally:
            settings.set("retro.glass", None)


class DeskPanes(unittest.TestCase):
    def test_the_pane_rule_never_blocks_logout(self):
        src = (ROOT / "src" / "aiws" / "desk.py").read_text()
        rule = src[src.index("def pane_rule"):src.index("def install_kwin_script")]
        # "can't be closed" only together with the logout watch (Plasma waits for every window)
        self.assertIn("if _logout_watch_enabled():", rule)
        self.assertIn('("closeable", "false")', rule.split("if _logout_watch_enabled():")[1].split("else:")[0])
        watch = src[src.index("def logout_watch"):src.index("def install_kwin_script")]
        self.assertIn("closeWaylandWindows", watch)
        self.assertIn("logoutCancelled", watch)
        unit = (ROOT / "system" / "systemd" / "user" / "aiws-desk-logout.service").read_text()
        self.assertIn("aiws desk logout-watch", unit)
        self.assertIn("aiws-desk-logout.service", (ROOT / "system" / "presets" / "90-aiws-user.preset").read_text())
        keep = src[src.index("def keepalive"):]
        self.assertIn("LOGGING_OUT.exists()", keep)         # no respawn while logging out


class Customise(unittest.TestCase):
    def tearDown(self):
        from aiws import settings
        for k in ("retro.phosphor_apps", "retro.bar_stripe", "retro.pager", "retro.launcher_icons"):
            settings.set(k, None)

    def test_bar_stripe(self):
        on = art.plasma_style()["widgets/panel-background.svg"]
        off = art.plasma_style(stripe=False)["widgets/panel-background.svg"]
        for c in art.RAINBOW:
            self.assertIn(c, on)
            self.assertNotIn(c, off)
        minidom.parseString(off)
        from aiws import settings
        settings.set("retro.bar_stripe", False)
        self.assertEqual(retro.look()[retro._kid("kwinrc", ("Effect-aiws_retro",), "PanelMonoInset")], "0")

    def test_phosphor_apps(self):
        # none by default: every app's pictures (Steam's art, your profile picture, a store's
        # screenshots) get the paper colour like a web page's; you can still add apps
        self.assertEqual(retro.phosphor_apps(), [])
        from aiws import settings
        settings.set("retro.phosphor_apps", ["Steam ", "", "a,b"])
        self.assertEqual(retro.phosphor_apps(), ["steam"])
        self.assertEqual(retro.look()[retro._kid("kwinrc", ("Effect-aiws_retro",), "MonoClasses")], "steam")

    def test_every_app_matches_by_default(self):
        keys = retro.look()
        self.assertEqual(keys[retro._kid("kwinrc", ("Effect-aiws_retro",), "PhosphorApps")], "true")
        colour = keys[retro._kid("kwinrc", ("Effect-aiws_retro",), "ColorClasses")].split(",")
        for c in ("aiws*", "steam_app_*", "kitty"):
            self.assertIn(c, colour)
        for c in ("steam", "vlc", "org.videolan.vlc", "firefox*", "org.kde.kate"):
            self.assertNotIn(c, colour)                    # every other app matches the desktop
        from aiws import settings
        settings.set("retro.phosphor_all", False)
        try:
            self.assertEqual(retro.look()[retro._kid("kwinrc", ("Effect-aiws_retro",), "PhosphorApps")], "false")
        finally:
            settings.set("retro.phosphor_all", None)

    def test_browsers_are_web_content(self):
        web = retro.look()[retro._kid("kwinrc", ("Effect-aiws_retro",), "WebClasses")].split(",")
        for c in ("firefox*", "app.zen_browser.zen", "vivaldi*", "chrome-*"):
            self.assertIn(c, web)
        frag = (ROOT / "packaging" / "kwin-aiws-retro" / "shaders" / "retro.frag").read_text()
        self.assertIn("3: a browser", frag)                # browsers are a kind of window of their own
        self.assertIn("e-paper", frag)                      # light backgrounds turn dark

    def test_crt_zero_keeps_the_colours(self):
        # CRT 0 % turned the whole effect off at the next login: no paper colours, no phosphor apps
        with mock.patch.object(retro, "effect_installed", return_value=True), \
                mock.patch.object(retro, "crt", return_value=0):
            vals = retro.look()
        self.assertEqual(vals[retro._kid("kwinrc", ("Plugins",), "aiws_retroEnabled")], "true")
        self.assertEqual(vals[retro._kid("kwinrc", ("Effect-aiws_retro",), "Scanlines")], "0.000")

    def test_picture_viewers_are_never_measured_as_a_whole(self):
        # Gwenview: a bright photo made e-paper turn the whole viewer dark (blown-out
        # interface, inverted photo), a dark one dropped its interface to black
        viewers = retro.look()[retro._kid("kwinrc", ("Effect-aiws_retro",), "ViewerClasses")].split(",")
        for c in ("org.kde.gwenview", "org.gnome.loupe", "gimp*", "org.kde.krita", "org.kde.digikam"):
            self.assertIn(c, viewers)
        base = ROOT / "packaging" / "kwin-aiws-retro"
        frag = (base / "shaders" / "retro.frag").read_text()
        self.assertIn("where >= 2 && where != 6", frag)      # no window light, so no e-paper, no shift
        self.assertIn("KindViewer = 6", (base / "retro.h").read_text())
        self.assertIn("matches(m_viewerClasses, cls) ? KindViewer : KindApp", (base / "retro.cpp").read_text())
        self.assertIn('name="ViewerClasses"', (base / "retroconfig.kcfg").read_text())
        spec = (ROOT / "packaging" / "kwin6-effect-aiws-retro.spec").read_text()
        self.assertIn("Version:        1.4.1", spec)          # installed PCs rebuild the effect
        self.assertIn("VERSION 1.4.1", (base / "CMakeLists.txt").read_text())
        # Omarchy's plugin strip over the Plasma bar is the bar (aiws plugins)
        cpp = (base / "retro.cpp").read_text()
        self.assertIn("matches(m_barClasses, cls) && overDock(g)", cpp)
        self.assertIn('QStringLiteral("quickshell")', cpp)

    def test_browser_policies(self):
        import json as _j
        ff = _j.loads((ROOT / "system" / "browser-policies" / "firefox-policies.json").read_text())
        ids = set(ff["policies"]["ExtensionSettings"])
        self.assertEqual(ids, {"uBlock0@raymondhill.net", "{d10d0bf8-f5b5-c8b4-a8b2-2b9879e08c5d}", "addon@darkreader.org"})
        for e in ff["policies"]["ExtensionSettings"].values():
            self.assertEqual(e["installation_mode"], "normal_installed")     # yours to switch off
        cr = _j.loads((ROOT / "system" / "browser-policies" / "chromium-aiws-extensions.json").read_text())
        self.assertIn("eimadpbcbfnmbkopoojfekhnkhdbieeh", cr["ExtensionSettings"])   # Dark Reader
        spec = (ROOT / "packaging" / "aiws.spec").read_text()
        for path in ("/firefox/policies/policies.json", "/zen/policies/policies.json", "/vivaldi/policies/managed",
                     "app.zen_browser.zen.systemconfig"):
            self.assertIn(path, spec)

    def test_defaults(self):
        self.assertEqual(retro.pager(), "grid")          # the 2 x 2 grid stays the default
        self.assertFalse(retro.launcher_icons())
        self.assertTrue(retro.bar_stripe())
        with self.assertRaises(ValueError):
            retro.set_pager("spiral")

    def test_effect_always_loaded_in_retro(self):
        src = (ROOT / "src" / "aiws" / "retro.py").read_text()
        self.assertIn("on = effect_installed()               # the bar's phosphor, always", src)
        # a setting reaches the screen at once: only the tube re-reads (no KWin-wide reconfigure,
        # no wallpaper) and only changed keys are written, so a slider is followed as it moves
        live = src.split("def _effect_live()")[1].split("\ndef ")[0]
        self.assertNotIn('"/KWin", "reconfigure"', live)
        self.assertNotIn("plasma-apply-wallpaperimage", live)
        self.assertIn("_reconfigure_tube(q)", live)
        self.assertIn("have.get(key) == v", live)
        # the tube recompiles its shaders only when they can have changed (a ShaderDir)
        cpp_ = (ROOT / "packaging" / "kwin-aiws-retro" / "retro.cpp").read_text()
        self.assertIn("if (!m_shaderDir.isEmpty() || m_shaderDir != dir) {", cpp_)
        frag = (ROOT / "packaging" / "kwin-aiws-retro" / "shaders" / "retro.frag").read_text()
        self.assertIn("monoRects[64]", frag)
        qrc = (ROOT / "packaging" / "kwin-aiws-retro" / "retro.qrc.in").read_text()
        for sh in ("retro.frag", "mask.frag", "morph.frag", "hold.frag"):   # the picture mask ships too
            self.assertIn(f"shaders/{sh}", qrc)
            self.assertTrue((ROOT / "packaging" / "kwin-aiws-retro" / "shaders" / sh).is_file())
        self.assertIn("maskTex", frag)
        cpp = (ROOT / "packaging" / "kwin-aiws-retro" / "retro.cpp").read_text()
        # one rect per window, topmost first, never more than the shader holds (earlier builds
        # cut windows into a region's pieces and dropped some: parts of windows drawn wrong)
        self.assertIn("rects.size() >= MaxRects", cpp)
        self.assertIn("order.crbegin()", cpp)
        self.assertIn("static constexpr int MaxRects = 64;", (ROOT / "packaging" / "kwin-aiws-retro" / "retro.h").read_text())
        self.assertIn("return rectKind[i];", frag)
        # every build reads its own shaders (Qt keeps every loaded plugin's resources)
        self.assertIn('prefix="/effects/@AIWS_RETRO_PLUGIN@/"', qrc)
        self.assertIn("QStringLiteral(AIWS_RETRO_SHADERS)", cpp)

    def test_pictures_whole_and_glass(self):
        k = ROOT / "packaging" / "kwin-aiws-retro"
        mask = (k / "shaders" / "mask.frag").read_text()
        morph = (k / "shaders" / "morph.frag").read_text()
        frag = (k / "shaders" / "retro.frag").read_text()
        hold = (k / "shaders" / "hold.frag").read_text()
        cpp = (k / "retro.cpp").read_text()
        self.assertIn("offTint", mask)                   # phosphor text is never a picture
        self.assertIn("webRects[32]", mask)              # in browsers only a dark page stops a picture
        self.assertIn("grow == 3", morph)                # a picture fills its rectangle up to the page
        self.assertIn("now.b", hold)                     # the page survives the time hold
        self.assertIn("{m_fillReach, 3}", cpp)
        self.assertIn("maskWeb.size() < 32", cpp)        # never more than mask.frag holds
        spec = (ROOT / "packaging" / "kwin6-effect-aiws-retro.spec").read_text()
        cmake = (k / "CMakeLists.txt").read_text()
        ver = re.search(r"^Version:\s*(\S+)", spec, re.M).group(1)
        self.assertIn(f"VERSION {ver} ", cmake)          # aiws-retro-effect update compares them
        self.assertIn("AIWS_RETRO_PLUGIN", cmake)        # dev builds load without logging out
        aiws = (ROOT / "packaging" / "aiws.spec").read_text()
        self.assertIn("%{py}-linkify-it-py", aiws)       # Textual's Markdown needs it (the AI chat)

    def test_colour_mode_paper_and_always_phosphor(self):
        k = ROOT / "packaging" / "kwin-aiws-retro"
        frag = (k / "shaders" / "retro.frag").read_text()
        cpp = (k / "retro.cpp").read_text()
        # one perceptual model (Oklab) for every pixel, after e-paper / NXTPAPER
        for fn in ("vec3 toOklab(", "vec3 fromOklab(", "float colourWeight(", "vec3 paperModel(", "vec4 maskAt("):
            self.assertIn(fn, frag)
        # the tube: one curve for every pixel - whites and greys the phosphor, a colour as much of
        # itself as it has (in proportion to its chroma); no switch, no picture finder, no area:
        # noise and shading can never break into patches
        self.assertIn("return clamp(length(lab.yz) / 0.12, 0.0, 1.0);", frag)
        # every hue alike: with an amber phosphor, skin and warm colours counted as phosphor
        self.assertNotIn("away", frag.split("float colourWeight(")[1].split("}")[0])
        self.assertIn("float w = where == 4 ? 0.0 : colourWeight(toOklab(max(c, vec3(0.0))));", frag)
        for gone in ("smoothstep(0.012, 0.04, C)", "float ramp", "region, picture", "maskAt(texcoord0).a"):
            self.assertNotIn(gone, frag)
        self.assertNotIn("colourful", (k / "shaders" / "mask.frag").read_text())
        mask = (k / "shaders" / "mask.frag").read_text()
        # page in a browser: dark, a grey panel or the chrome, a light page only exactly flat
        self.assertIn("bool webPage = y < 0.15 || (grey && (y < 0.35 || dm < 1.0 / 255.0));", mask)
        self.assertIn("* smoothstep(0.015, 0.03, sat);", mask)            # grey shading alone starts nothing
        self.assertIn("picture = smoothstep(0.3, 0.7, picture);", mask)   # only a clear start fills
        self.assertIn("glDisable(GL_BLEND);", cpp)                          # mask values never blend
        # a fullscreen browser is like any page: its video follows the same ramp, phosphor whites
        self.assertNotIn("w->isFullScreen() && matches(m_webClasses, cls)", cpp)

        # the paper (Control Center > Paper): chroma soft-clipped at the paper's colour, not halved;
        # ink to a paper white the user sets; colours darker than the page; the front light's tint
        self.assertIn("float Cp = cmax * tanh(C / cmax);", frag)
        self.assertNotIn("1.0 - 0.5 * paper", frag)
        self.assertIn("ink + (white - ink) * t", frag)
        self.assertIn("float white = paperWhite + (1.0 - paperWhite) * 0.5 * contrast;", frag)
        self.assertIn("o.x -= paper * (0.85 * cn", frag)
        self.assertIn("paperTint()", frag)
        for u in ("paperWarmth", "paperWhite", "paperChroma", "paperGrain", "paperLevels"):
            self.assertIn(f'setUniform("{u}"', cpp)                       # every control reaches it
            self.assertIn(f"uniform {'int' if u == 'paperLevels' else 'float'} {u};", frag)
        # an interface pixel by pixel (colours paper, greys phosphor), a picture as a whole
        self.assertIn("c = paperModel(mix(phosphor(lu, tl, lt), c, w), w, 1.0, tl, lt);", frag)
        self.assertIn("c = paperModel(c, w, mono, tl, lt);", frag)             # picture windows
        self.assertIn("o.yz *= mix(1.0 - 0.45 * paper, 1.0, w);", frag)       # the phosphor soft too
        self.assertIn("float d = max(pow(win.y, 2.2) - SEE_THROUGH, 0.0);", frag)  # backgrounds see-through
        for gone in ("colourMode(", "realColour(", "float keep"):
            self.assertNotIn(gone, frag)
        self.assertIn("c = paperModel(phosphor(li, tl, lt), 0.0, 1.0, tl, lt);", frag)   # the taskbar paper-soft too
        # the picture controls
        self.assertIn("c = pow(max(c, vec3(0.0)), vec3(gammaPower)) * brightness;", frag)
        self.assertIn("float ink = PAPER_INK * (1.0 - contrast);", frag)
        self.assertEqual(retro.PICTURE["contrast"], (0, 100, 0))
        keys = retro.look()
        for k_ in ("Brightness", "Contrast", "Gamma", "PaperWarmth", "PaperWhite", "PaperChroma", "PaperGrain",
                   "PaperLevels"):
            self.assertTrue(any(k.endswith(k_) and "Effect-aiws_retro" in k for k in keys), k_)
        # a development build running: reconfigure it, never load aiws_retro next to it
        self.assertIn('e.startswith("aiws_retro_dev")', (ROOT / "src" / "aiws" / "retro.py").read_text())
        # a shell that outlived its session (the desk's shared tmux) asks the session itself
        self.assertIn('b"AIWS_DESKTOP=retro" in (d / "environ")', (ROOT / "src" / "aiws" / "retro.py").read_text())
        self.assertIn("update-environment \" AIWS_DESKTOP DESKTOP_SESSION\"", (ROOT / "data" / "tmux" / "aiws.conf").read_text())
        self.assertIn("kind = matches(m_webClasses, cls) ? KindWeb : KindPure;", cpp)
        self.assertIn("contentType() != ContentType::None", cpp)            # players, viewers, games say so

    def test_epaper_only_in_light_apps(self):
        k = ROOT / "packaging" / "kwin-aiws-retro"
        frag = (k / "shaders" / "retro.frag").read_text()
        cpp = (k / "retro.cpp").read_text()
        self.assertIn("shaders/winlight.frag", (k / "retro.qrc.in").read_text())
        self.assertIn("rects[64]", (k / "shaders" / "winlight.frag").read_text())
        self.assertIn("texelFetch(winLight, ivec2(hit, 0), 0)", frag)   # a QR code in a dark app stays light
        self.assertIn("smoothstep(0.5, 0.65, win.x)", frag)
        wl = (k / "shaders" / "winlight.frag").read_text()
        self.assertIn("for (int k = 1; k < 8; ++k)", wl)       # a dark theme's background, not a video's tones
        self.assertIn("bg = s / max(n, 1.0);", wl)              # the samples' mean, not a bin's centre
        self.assertIn("buildWindowLight(off, maskAll)", cpp)

    def test_opencode_retro_theme(self):
        from aiws import theme
        t = theme.opencode_theme(art.palette())["theme"]
        self.assertEqual(t["background"], "none")                 # Glass shows through
        self.assertEqual(t["markdownHeading"], art.palette()["ansi"]["yellow"])
        self.assertNotEqual(t["markdownCode"], t["markdownText"])  # replies in colour
        home = pathlib.Path(tempfile.mkdtemp())
        oc = home / "oc"
        oc.mkdir()
        (oc / "cli.json").write_text('{"theme": {"name": "system"}}')
        (oc / "tui.json").write_text('{"theme": "system"}')
        saved = {}
        old = (theme.CFG, theme.paths.USER_HOME, theme.settings.get, theme.settings.set)
        try:
            theme.CFG, theme.paths.USER_HOME = home, home
            (home / "opencode").symlink_to(oc)
            theme.settings.get = lambda k, d=None: saved.get(k, {"theme.agent_owned.opencode1": {"theme": "system"}}.get(k, d))
            theme.settings.set = lambda k, v: saved.__setitem__(k, v)
            theme.apply_agents(art.palette())
            self.assertEqual(json.loads((oc / "cli.json").read_text())["theme"], {"name": "aiws-retro"})
            self.assertTrue((oc / "themes" / "aiws-retro.json").is_file())
            # the user's own theme is never touched
            (oc / "cli.json").write_text('{"theme": {"name": "tokyonight"}}')
            theme.apply_agents(art.palette())
            self.assertEqual(json.loads((oc / "cli.json").read_text())["theme"], {"name": "tokyonight"})
        finally:
            theme.CFG, theme.paths.USER_HOME, theme.settings.get, theme.settings.set = old

    def test_split_keys_and_agent_paths(self):
        theme_src = (ROOT / "src" / "aiws" / "theme.py").read_text()
        self.assertIn("map ctrl+shift+e launch --location=vsplit", theme_src)
        self.assertIn("map ctrl+shift+o launch --location=hsplit", theme_src)
        self.assertIn("map ctrl+shift+d close_window", theme_src)
        self.assertIn("map ctrl+shift+y kitten hints", (ROOT / "src" / "aiws" / "kitty.py").read_text())
        from aiws import keys
        ui = keys._KONSOLE_UI
        self.assertIn("Ctrl+Shift+E", ui["konsoleui.rc"][1]["split-view-left-right"])
        self.assertNotIn("Ctrl+Shift+D", ui["sessionui.rc"][1]["close-session"])   # Konsole's own
        for f in ("aiws.fish", "aiws.bash"):
            sh = (ROOT / "data" / "shell" / f).read_text()
            self.assertIn(".opencode/bin", sh)          # shells opened before an agent install find it
        self.assertIn("ScrollBarPosition=2", theme_src)          # Konsole as clean as kitty
        self.assertIn('"SplitViewVisibility", "AlwaysHideSplitHeader"', theme_src)
        self.assertIn('"Toolbar mainToolBar"], "Hidden", "true"', theme_src)
        self.assertIn('Bind(("Meta+Return", "Ctrl+Alt+T"), "Terminal (kitty)"', (ROOT / "src" / "aiws" / "keys.py").read_text())
        doc = (ROOT / "data" / "applications" / "aiws-doctor.desktop").read_text()
        self.assertIn("less -R", doc)                   # the report stays open


class BrowserMenus(unittest.TestCase):
    def test_userchrome_block_in_and_out(self):
        home = pathlib.Path(tempfile.mkdtemp())
        prof = home / ".mozilla" / "firefox" / "abc.default"
        prof.mkdir(parents=True)
        (home / ".mozilla" / "firefox" / "profiles.ini").write_text("[Profile0]\nName=default\nIsRelative=1\nPath=abc.default\n")
        (prof / "chrome").mkdir()
        (prof / "chrome" / "userChrome.css").write_text("/* mine */\n#nav-bar { color: red; }\n")
        old = retro.paths.USER_HOME
        retro.paths.USER_HOME = home
        try:
            self.assertEqual(retro.firefox_profiles(), [prof])
            retro.firefox_chrome(True)
            css = (prof / "chrome" / "userChrome.css").read_text()
            self.assertIn(retro.CHROME_BEGIN, css)
            self.assertIn("--panel-border-radius: 0px", css)
            self.assertIn("/* mine */", css)                # your own rules stay
            retro.firefox_chrome(True)                       # once, not twice
            self.assertEqual((prof / "chrome" / "userChrome.css").read_text().count(retro.CHROME_BEGIN), 1)
            retro.firefox_chrome(False)
            self.assertEqual((prof / "chrome" / "userChrome.css").read_text(), "/* mine */\n#nav-bar { color: red; }\n")
        finally:
            retro.paths.USER_HOME = old
        import json as _j
        ff = _j.loads((ROOT / "system" / "browser-policies" / "firefox-policies.json").read_text())
        self.assertTrue(ff["policies"]["Preferences"]["toolkit.legacyUserProfileCustomizations.stylesheets"]["Value"])


class EveryIconEverywhere(unittest.TestCase):
    def test_outline_drawing(self):
        from aiws import retro_icons as ri
        g = 48
        b = bytearray(g * g * 4)
        for y in range(8, 40):
            for x in range(8, 40):
                i = (y * g + x) * 4
                b[i:i + 4] = bytes((255, 255, 255, 255)) if 20 <= x <= 28 and 14 <= y <= 34 else bytes((200, 60, 30, 255))
        svg = ri.outline_svg(bytes(b), g * 4, "#33ff66")
        minidom.parseString(svg)
        self.assertEqual(svg.count("Z"), 2)                 # the tile and the symbol in it
        self.assertIn("stroke-linejoin:round", svg)

    def test_tray_finds_the_app(self):
        from aiws import retro_tray as rt
        self.assertEqual(rt._exec_name('env FOO=1 "/usr/bin/artcraft-launcher" --hidden'), "artcraft-launcher")
        apps = pathlib.Path(os.environ["XDG_DATA_HOME"]) / "applications"
        apps.mkdir(parents=True, exist_ok=True)
        (apps / "ai.storyteller.artcraft-launcher.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=ArtCraft Launcher\nExec=/usr/bin/artcraft-launcher\n"
            "Icon=ai.storyteller.artcraft-launcher\n")
        self.assertEqual(rt.desktop_icon("artcraft-launcher", "ArtCraft Launcher", "artcraft-launcher"),
                         "ai.storyteller.artcraft-launcher")
        self.assertEqual(rt.desktop_icon("nothing-like-it", "", ""), rt.GENERIC)
        self.assertIn("disabledStatusNotifiers", rt.TRAY_JS)

    def test_taskbar_settings(self):
        from aiws import retro
        self.assertEqual({n: retro.bar(n) for n in retro.BAR},
                         {"position": "bottom", "size": "normal", "hide": "never", "colours": "phosphor"})
        vals = {"retro.bar_colours": "paper", "retro.bar_position": "top"}
        real = retro.settings.get
        with mock.patch.object(retro.settings, "get", side_effect=lambda k, d=None: vals.get(k, real(k, d))):
            keys = retro.look()
            self.assertEqual(keys[retro._kid("kwinrc", ("Effect-aiws_retro",), "PanelMono")], "false")
            self.assertEqual(keys[retro._kid("kwinrc", ("Effect-aiws_retro",), "PanelMonoInset")], "0")
        with self.assertRaises(ValueError):
            retro.set_bar("size", "huge")
        self.assertEqual(retro.BAR_HIDING, {"never": "none", "auto": "autohide", "dodge": "dodgewindows"})
        src = (ROOT / "src" / "aiws" / "retro.py").read_text()
        self.assertIn("p.location = %s; p.height = Math.round(gridUnit * %s); p.hiding = %s;", src)
        cc = (ROOT / "src" / "aiws" / "gui" / "control_center.py").read_text()
        self.assertIn('card("Taskbar"', cc)
        # sliders apply as they move, one job at a time (the latest value wins)
        self.assertNotIn("sliderReleased", cc.split("class RetroPage")[1].split("\nNAV = ")[0])
        self.assertIn("self._live(name, work)", cc)

    def test_desk_panels_back_in_place(self):
        js = (ROOT / "data" / "kwin" / "aiws-desk" / "contents" / "code" / "main.js").read_text()
        # a panel's strut arrives after its geometry: place again once the area settled
        self.assertIn("w.frameGeometryChanged.connect(placeAllSettled);", js)
        self.assertIn("settleSoon.interval = 400;", js)
        from aiws import desk
        self.assertIn(f'registerShortcut("{desk.PLACE_SHORTCUT}"', js)
        # aiws desk place / Put panels back: moves the windows, closes nothing
        with mock.patch.object(desk.desktop, "current", return_value="kde"), \
                mock.patch.object(desk.shutil, "which", return_value="/usr/bin/qdbus6"), \
                mock.patch.object(desk.subprocess, "call", return_value=0) as call, \
                mock.patch.object(desk, "_kill") as kill, mock.patch.object(desk, "start") as start:
            self.assertEqual(desk.place(), 0)
            kill.assert_not_called()
            start.assert_not_called()
            self.assertIn("org.kde.kglobalaccel.Component.invokeShortcut", call.call_args[0][0])
        cc = (ROOT / "src" / "aiws" / "gui" / "control_center.py").read_text()
        self.assertIn('button("Put panels back", self.place_desk', cc)
        # locked in place: a drag, a resize, maximise, minimise, fullscreen, another desktop: undone
        for undo in ("w.interactiveMoveResizeFinished.connect(function () { place(w); });",
                     "w.desktopsChanged.connect(function () { place(w); });",
                     "if (w.minimized) w.minimized = false;", "if (w.maximizeMode !== 0) w.setMaximize(false, false);",
                     "if (w.fullScreen) w.fullScreen = false;"):
            self.assertIn(undo, js)
        # the AIWS menu in AIWS Retro: panels back, reset desk, a fresh shell (a second click confirms)
        qml = (ROOT / "data" / "plasma" / "plasmoids" / "org.opensuse.aiws" / "contents" / "ui" / "RetroPanel.qml").read_text()
        for cmd in ('root.aiws("desk place"', 'root.aiws("desk reset"', 'root.aiws("desk fresh --yes"'):
            self.assertIn(cmd, qml)
        self.assertIn("if (!armed) {", qml)
        # a fresh shell: only after asking, and the work runs outside the shell it closes
        with mock.patch("sys.stdin") as stdin, mock.patch.object(desk.subprocess, "Popen") as popen, \
                mock.patch.object(desk, "reset") as reset:
            stdin.isatty.return_value = False
            with self.assertRaises(SystemExit):
                desk.fresh(yes=False)
            popen.assert_not_called()
            with mock.patch.dict(desk.os.environ, {}, clear=False):
                desk.os.environ.pop("AIWS_DESK_FRESH", None)
                self.assertEqual(desk.fresh(yes=True), 0)
            self.assertTrue(popen.call_args.kwargs["start_new_session"])
            self.assertEqual(popen.call_args.kwargs["env"]["AIWS_DESK_FRESH"], "1")
            reset.assert_not_called()

    def test_kvantum_never_falls_back_to_its_blue_default(self):
        # a piece missing from the theme is taken from Kvantum's built-in default theme, which
        # is glossy blue: the scroll bar groove's glows (a blue trail after every scroll bar
        # handle), a slider's ticks, the toolbar handle, the tear of a long tab row
        from aiws import retro, retro_art as art
        svg = art.kvantum(retro.palette())["AIWSRetro/AIWSRetro.svg"] if "AIWSRetro/AIWSRetro.svg" in \
            art.kvantum(retro.palette()) else next(v for k, v in art.kvantum(retro.palette()).items() if k.endswith(".svg"))
        for pid in ("slider-topglow-normal", "slider-bottomglow-normal", "slider-tick-normal", "toolbar-handle", "tab-tear"):
            self.assertIn(f'id="{pid}"', svg)
        self.assertGreaterEqual(retro.ART_VERSION, 6)                     # rewritten at the next login

    def test_bar_readouts_each_have_their_own_tooltip(self):
        qml = (ROOT / "data" / "plasma" / "plasmoids" / "org.opensuse.aiws.retro.status" / "contents" / "ui" /
               "main.qml").read_text()
        # one tooltip for the whole widget showed the memory on MEM, FAIL and the clock alike
        self.assertIn('toolTipMainText: ""', qml)
        self.assertIn("PlasmaCore.ToolTipArea {", qml)
        self.assertIn('tipMain: "MEMORY"', qml)
        self.assertIn('"1 FAILED SERVICE"', qml)
        self.assertIn("root.failedUnits.slice(0, 6)", qml)                 # what failed, by name
        self.assertIn("\"Couldn't open: \" + desc", qml)
        self.assertIn("sed 's/^/user /'", qml)                              # your services too
        # the tooltip WRAPS the mouse area (libplasma's ToolTipArea filters its children's clicks;
        # under or beside a hover-taking MouseArea it never saw the pointer: no tooltip at all)
        ui = ROOT / "data" / "plasma" / "plasmoids"
        for widget in ("org.opensuse.aiws.retro.status", "org.opensuse.aiws.retro.tasks"):
            src = (ui / widget / "contents" / "ui" / "main.qml").read_text()
            m = re.search(r"PlasmaCore\.ToolTipArea \{(.*?)\n( *)\}", src, re.S)
            self.assertIsNotNone(m, widget)
            self.assertIn("MouseArea {", m.group(1), widget)
        tasks = (ui / "org.opensuse.aiws.retro.tasks" / "contents" / "ui")
        # a window's hover preview: live, like the Task Manager's (the files ship with the widget)
        self.assertIn("mainItem: task.launcher || task.starting ? null : task.preview", (tasks / "main.qml").read_text())
        self.assertIn("winUuid: task.winIds.length > 0 ? String(task.winIds[0]) : \"\"", (tasks / "main.qml").read_text())
        for f in ("PreviewToolTip.qml", "LiveThumbnail.qml"):
            self.assertTrue((tasks / f).is_file(), f)

    def test_launcher_favourites_are_yours_to_arrange(self):
        qml = (ROOT / "data" / "plasma" / "plasmoids" / "org.opensuse.aiws.retro.apps" / "contents" / "ui" /
               "main.qml").read_text()
        # drag a favourite up or down; drag any app onto FAVORITES; Ctrl+Up/Down; MOVE UP/DOWN
        for piece in ("function moveFavorite(id, slot)", "function addFavorite(id)", "function dragMoved(item, x, y)",
                      "function dragDropped()", "function nudge(id, d)", "preventStealing: true",
                      "if (dragged) return", 'fixed.push(["MOVE UP", "up"])', "event.modifiers & Qt.ControlModifier",
                      "secList.indexAt(s.x, s.y + secList.contentY) === 0"):
            self.assertIn(piece, qml)
        self.assertEqual(qml.count('["ADD TO DESKTOP", "desktop"]'), 1)

    def test_your_own_font_and_accents(self):
        # every accent follows the phosphor until you pick your own; yours reach the colour
        # scheme, the widget style and the terminals' palette
        p = art.palette("#33ff66", accents={"selection": "#ff00aa", "warning": "#ff8800", "bogus": "#000000"})
        self.assertEqual(p["ui"]["selection"], "#ff00aa")
        self.assertEqual(p["ui"]["neutral"], "#ff8800")
        self.assertEqual(p["ansi"]["yellow"], "#ff8800")
        self.assertEqual(p["retro"]["accents"], {"selection": "#ff00aa", "warning": "#ff8800"})
        self.assertIn("BackgroundNormal=255,0,170", art.kde_colors(p))
        self.assertEqual(art.palette("#33ff66")["ui"]["selection"],
                         art.palette("#33ff66", accents={"selection": "not a colour"})["ui"]["selection"])
        with mock.patch.object(retro, "active", return_value=False):
            retro.set_accent("selection", "#ff00aa")
            self.assertEqual(retro.accents(), {"selection": "#ff00aa"})
            self.assertEqual(retro.accent_colours()["selection"], "#ff00aa")
            retro.set_accent("selection", "auto")
            self.assertEqual(retro.accents(), {})
            with self.assertRaises(ValueError):
                retro.set_accent("selection", "not a colour")
            with self.assertRaises(ValueError):
                retro.set_accent("nothing", "#ffffff")
            with mock.patch.object(retro, "fonts_installed", return_value=["IBM Plex Mono", "Hack"]):
                retro.set_font("hack")
                self.assertEqual(retro.font(), "Hack")                     # the installed name
                with self.assertRaises(ValueError):
                    retro.set_font("Not Installed Sans")
                retro.set_font("default")
                self.assertEqual(retro.font(), art.FONT)
        # a font change writes KDE's fonts and fontconfig's monospace too
        writes = []
        with mock.patch.object(retro, "active", return_value=True), \
                mock.patch.object(retro, "write_art"), mock.patch.object(retro, "_gtk"), \
                mock.patch.object(retro, "_apply_scheme"), mock.patch.object(retro, "_theme_apps"), \
                mock.patch.object(retro, "_live"), mock.patch.object(retro, "firefox_chrome"), \
                mock.patch.object(retro, "_fonts") as fonts, \
                mock.patch.object(retro, "_write", side_effect=lambda *a: writes.append(a)):
            retro._restyle(fonts=True)
            fonts.assert_called_once_with(True)
            self.assertTrue(any(w[0] == "kdeglobals" and w[2] == "font" for w in writes))
        cc = (ROOT / "src" / "aiws" / "gui" / "control_center.py").read_text()
        self.assertIn('setting_row("Font", ', cc)
        self.assertIn("self._accent_pick(n)", cc)

    def test_desktop_windows_never_carry_an_agents_session(self):
        # a desk restarted from an agent's shell gave every desk terminal the agent's session
        # (OPENCODE=1, its session id, AGENT, AI_AGENT) and the agent's tmux pane
        from aiws import util
        env = {"PATH": "/usr/bin", "HOME": "/home/x", "WAYLAND_DISPLAY": "wayland-1", "OPENCODE": "1",
               "OPENCODE_SESSION_ID": "ses_x", "OPENCODE_TERMINAL": "1", "CLAUDECODE": "1",
               "CLAUDE_CODE_ENTRYPOINT": "cli", "TMUX": "/run/tmux/1000/aiws,1,0", "TMUX_PANE": "%0",
               "KITTY_WINDOW_ID": "3", "KITTY_LISTEN_ON": "unix:/x", "AIWS_HOME": "/usr/lib/aiws",
               "AGENT": "1", "AI_AGENT": "opencode", "AGENTS_HOME": "/home/x/.agents"}
        with mock.patch.dict(os.environ, env, clear=True):
            out = util.desktop_env({"EXTRA": "1"})
        self.assertEqual(sorted(out), ["AGENTS_HOME", "AIWS_HOME", "EXTRA", "HOME", "PATH", "WAYLAND_DISPLAY"])
        for f in ("desk.py", "screensaver.py", "desktop.py", "keys.py"):
            self.assertIn("env=util.desktop_env()", (ROOT / "src" / "aiws" / f).read_text(), f)

    def test_screensaver(self):
        from aiws import screensaver
        self.assertEqual(screensaver.minutes(), 3)
        src = (ROOT / "src" / "aiws" / "screensaver.py").read_text()
        self.assertIn("background_opacity=0", src)           # only the characters, over the screen
        self.assertIn('("layer", "overlay")', src)            # above the bar and everything else
        # every screen its own rain - put there by a KWin script by connector name (KWin did not
        # apply a "screen" rule to a window that starts fullscreen: both rains fell on one screen)
        self.assertIn("workspace.sendClientToScreen", src)
        self.assertNotIn('("screen", str(n))', src)
        with mock.patch.object(screensaver, "outputs", return_value=["DP-3", "DP-1"]), \
                mock.patch.object(screensaver, "ensure_rule"), \
                mock.patch.object(screensaver, "_place_script") as place, \
                mock.patch.object(screensaver.subprocess, "Popen") as popen:
            screensaver._rain_everywhere()
            place.assert_called_once_with(["DP-3", "DP-1"])
            self.assertEqual([c[0][0][2] for c in popen.call_args_list],
                             ["aiws-screensaver-0", "aiws-screensaver-1"])
            self.assertEqual(popen.call_args[0][0][-1], "run")
        # and a film (an app keeping the screen on) holds it off
        self.assertIn('HasInhibition", "4"', src)
        # its settings: off, main screen only, even over a video
        with mock.patch.object(screensaver, "restart_idle"), mock.patch.object(screensaver, "stop") as stop:
            self.assertEqual(screensaver.configure(on=False), ["screensaver: off"])
            stop.assert_called_once()
            self.assertEqual(screensaver.minutes(), 0)
            screensaver.configure(on=True, where="primary", videos=True)
            self.assertEqual(screensaver.minutes(), 3)
            self.assertEqual(screensaver.screens(), 1)
            screensaver.configure(minutes_=0)
            self.assertFalse(screensaver.enabled())
            screensaver.configure(on=True)
            self.assertEqual(screensaver.minutes(), 3)
        with mock.patch.object(screensaver, "_pids", return_value=[]), \
                mock.patch.object(screensaver.shutil, "which", return_value="/usr/bin/x"), \
                mock.patch.object(screensaver, "screen_kept_on", return_value=True), \
                mock.patch.object(screensaver, "_rain_everywhere") as rain:
            screensaver.start()                               # "even while a video plays"
            rain.assert_called_once()
        with mock.patch.object(screensaver, "restart_idle"):
            screensaver.configure(where="all", videos=False)
        with mock.patch.object(screensaver, "_pids", return_value=[]), \
                mock.patch.object(screensaver.shutil, "which", return_value="/usr/bin/x"), \
                mock.patch.object(screensaver, "screen_kept_on", return_value=True), \
                mock.patch.object(screensaver, "_rain_everywhere") as rain, \
                mock.patch.object(screensaver.subprocess, "Popen") as popen:
            screensaver.start()
            rain.assert_not_called()
            self.assertEqual(popen.call_args[0][0][-1], "wait")
        for unit in ("aiws-retro-screensaver.service", "aiws-retro-tray.service"):
            self.assertTrue((ROOT / "system" / "systemd" / "user" / unit).is_file())
            self.assertIn(unit, (ROOT / "system" / "presets" / "90-aiws-user.preset").read_text())


if __name__ == "__main__":
    unittest.main()
