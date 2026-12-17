"""AIWS Hands: unit tests with fakes (no real desktop, input, screen or browser is touched).

Run: python3 -m pytest tests/test_hands.py   (needs: mcp, Pillow, websockets for every test;
tests that need a missing module are skipped)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))

from aiws import paths  # noqa: E402
from aiws.hands import browser, guard, inputs, register, screen, ui, windows  # noqa: E402

from importlib.util import find_spec  # noqa: E402

HAVE_PIL = find_spec("PIL") is not None
HAVE_WS = find_spec("websockets") is not None
HAVE_MCP = find_spec("mcp") is not None


class Sandbox(unittest.TestCase):
    """Every test gets its own state/config dirs; nothing in the real home is used."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        st = self.d / "state"
        cfg = self.d / "config"
        st.mkdir()
        cfg.mkdir()
        self.patches = [
            mock.patch.object(paths, "STATE", st),
            mock.patch.object(paths, "CONFIG", cfg),
            mock.patch.object(paths, "USER_SETTINGS", cfg / "settings.json"),
            mock.patch.object(paths, "SYSTEM_SETTINGS", self.d / "none.json"),
            mock.patch.object(paths, "USER_HOME", self.d / "home"),
            mock.patch.object(guard, "STOP_FLAG", st / "hands-stopped"),
            mock.patch.object(guard, "AUDIT_LOG", st / "hands.log"),
            mock.patch.object(guard, "SERVERS", st / "hands"),
        ]
        (self.d / "home").mkdir()
        for p in self.patches:
            p.start()
        screen.last_shot = None

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def set_setting(self, key, value):
        from aiws import settings
        settings.set(key, value)


# ---- guard ------------------------------------------------------------------------

class GuardTests(Sandbox):
    def test_defaults_allow_everything(self):
        for cap in (None, *guard.CAPS):
            guard.check(cap)

    def test_switches(self):
        self.set_setting("hands.input", False)
        with self.assertRaises(guard.Blocked) as e:
            guard.check("input")
        self.assertIn("hands.input", str(e.exception))
        guard.check("screen")
        self.set_setting("hands.enabled", False)
        with self.assertRaises(guard.Blocked):
            guard.check("screen")

    def test_kill_switch_blocks_and_resume(self):
        with mock.patch.object(guard, "release_keys"), mock.patch("subprocess.run"):
            guard.stop_everything("test")
        self.assertTrue(guard.stopped())
        with self.assertRaises(guard.Blocked) as e:
            guard.check(None)
        self.assertIn("STOPPED", str(e.exception))
        guard.resume()
        guard.check(None)
        kinds = [x["tool"] for x in guard.tail()]
        self.assertEqual(kinds, ["kill-switch", "resume"])

    def test_stop_signals_other_servers(self):
        guard.SERVERS.mkdir(parents=True)
        # the handler writes with os.write: the signal can land while print('ready') is still
        # inside stdout's buffer (a busy machine), and a print in the handler then fails
        child = subprocess.Popen([sys.executable, "-c", "import os,signal,time\n"
                                  "signal.signal(signal.SIGUSR1, lambda *a: (os.write(1, b'got\\n'), os._exit(0)))\n"
                                  "print('ready', flush=True)\ntime.sleep(10)"], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "ready")
            (guard.SERVERS / f"{child.pid}.json").write_text(json.dumps({"in_control": True}))
            with mock.patch.object(guard, "release_keys"), mock.patch("subprocess.run"):
                n = guard.stop_everything()
            self.assertEqual(n, 1)
            self.assertEqual(child.stdout.readline().strip(), "got")
        finally:
            child.kill()
            child.wait()

    def test_run_is_cancelled_by_kill_switch(self):
        result = {}

        def go():
            result["r"] = guard.run(["sleep", "30"], timeout=60)
        t = threading.Thread(target=go)
        t.start()
        for _ in range(50):
            if guard._procs:
                break
            threading.Event().wait(0.05)
        guard.STOP_FLAG.write_text("{}")
        guard.cancel_all()
        t.join(10)
        self.assertFalse(t.is_alive())
        rc, _out, err = result["r"]
        self.assertLess(rc, 0)
        self.assertIn("kill switch", err)

    def test_run_timeout(self):
        rc, _o, err = guard.run(["sleep", "5"], timeout=0.3)
        self.assertEqual(rc, 124)
        self.assertIn("timed out", err)

    def test_audit_truncates_and_is_private(self):
        guard.audit("type_text", {"text": "x" * 1000}, True, 5, client="claude-code")
        e = guard.tail(1)[0]
        self.assertEqual(e["tool"], "type_text")
        self.assertLess(len(e["args"]["text"]), 400)
        self.assertEqual(guard.AUDIT_LOG.stat().st_mode & 0o777, 0o600)

    def test_summary_and_indicator_state(self):
        self.assertFalse(guard.summary()["in_control"])
        with mock.patch("shutil.which", return_value=None):      # no gdbus: no real notification
            ind = guard.Indicator(client="opencode")
            ind.touch("mouse_click")
        s = guard.summary()
        self.assertTrue(s["in_control"])
        self.assertEqual(s["in_control_by"], ["opencode"])
        self.assertEqual(s["last_tool"], "mouse_click")
        ind.release()
        self.assertFalse(guard.summary()["in_control"])
        ind.shutdown()
        self.assertEqual(guard.summary()["servers"], 0)

    def test_dead_server_state_is_cleaned(self):
        guard.SERVERS.mkdir(parents=True)
        (guard.SERVERS / "999999999.json").write_text(json.dumps({"in_control": True, "last": 9e12}))
        self.assertFalse(guard.summary()["in_control"])
        self.assertFalse((guard.SERVERS / "999999999.json").exists())

    def test_status_json_has_hands_chip(self):
        from aiws import status
        chip = status._hands()
        self.assertIn("in_control", chip)
        self.assertTrue(chip["installed"])


# ---- input --------------------------------------------------------------------------

class InputTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.calls = []

        def fake_run(argv, **kw):
            self.calls.append((argv, kw))
            return 0, "", ""
        self.p = [mock.patch.object(guard, "run", side_effect=fake_run),
                  mock.patch.object(inputs, "socket_path", return_value="/run/aiws-hands/u/ydotool.sock"),
                  mock.patch.object(inputs.shutil, "which", return_value="/usr/bin/ydotool"),
                  mock.patch.object(inputs, "_origin", return_value=(0, 0)),
                  mock.patch.object(inputs.time, "sleep")]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        super().tearDown()

    def argv(self, i=-1):
        return self.calls[i][0]

    def test_parse_combo(self):
        self.assertEqual(inputs.parse_combo("ctrl+shift+t"), [29, 42, 20])
        self.assertEqual(inputs.parse_combo("Alt+F4"), [56, 62])
        self.assertEqual(inputs.parse_combo("super"), [125])
        self.assertEqual(inputs.parse_combo("ctrl++"), [29, 42, 13])
        with self.assertRaises(ValueError):
            inputs.parse_combo("ctrl+nosuchkey")

    def test_key_sequence(self):
        inputs.key("ctrl+a Delete")
        self.assertEqual(self.argv()[:4], ["ydotool", "key", "--key-delay", "12"])
        self.assertEqual(self.argv()[4:], ["29:1", "30:1", "30:0", "29:0", "111:1", "111:0"])
        self.assertEqual(self.calls[-1][1]["env"]["YDOTOOL_SOCKET"], "/run/aiws-hands/u/ydotool.sock")

    def test_type_ascii_uses_ydotool_type_in_chunks(self):
        inputs.type_text("a" * 450)
        types = [c[0] for c in self.calls if c[0][1] == "type"]
        self.assertEqual(len(types), 3)
        self.assertEqual(types[0][-2], "--")

    def test_type_unicode_pastes(self):
        with mock.patch.object(inputs, "clipboard_set") as cs, mock.patch.object(inputs, "clipboard_get",
                                                                                return_value="old"):
            r = inputs.type_text("Grüße 👋")
        self.assertIn("pasted", r)
        self.assertEqual(cs.call_args_list[0].args[0], "Grüße 👋")
        self.assertEqual(cs.call_args_list[-1].args[0], "old")
        self.assertIn("29:1", self.argv())     # ctrl+v

    def test_click_maps_screenshot_pixels(self):
        screen.last_shot = screen.Shot(ox=100, oy=50, k=2.0, width=800, height=600)
        r = inputs.click(10, 20)
        self.assertIn("screen 120,90", r)
        move = next(c[0] for c in self.calls if c[0][1] == "mousemove")
        self.assertEqual(move[-4:], ["-x", "120", "-y", "90"])
        self.assertEqual(self.argv()[-1], "0xc0")

    def test_click_screen_space_and_buttons(self):
        screen.last_shot = screen.Shot(ox=100, oy=50, k=2.0)
        inputs.click(10, 20, button="right", count=2, space="screen")
        self.assertEqual(self.argv()[-1], "0xc1")
        self.assertIn("2", self.argv())
        move = next(c[0] for c in self.calls if c[0][1] == "mousemove")
        self.assertEqual(move[-4:], ["-x", "10", "-y", "20"])

    def test_browser_screenshot_poisons_image_space(self):
        screen.last_shot = screen.Shot(k=0)
        with self.assertRaises(ValueError):
            inputs.click(10, 10)

    def test_input_blocked_when_switched_off(self):
        self.set_setting("hands.input", False)
        with self.assertRaises(guard.Blocked):
            inputs.key("enter")
        self.assertEqual(self.calls, [])

    def test_no_daemon(self):
        with mock.patch.object(inputs, "socket_path", return_value=""):
            with self.assertRaises(RuntimeError) as e:
                inputs.key("enter")
        self.assertIn("aiws hands setup", str(e.exception))

    def test_scroll_and_drag(self):
        inputs.scroll("down", 2)
        self.assertEqual(self.argv()[1:], ["mousemove", "--wheel", "-x", "0", "-y", "-2"])
        inputs.drag(0, 0, 50, 50, space="screen")
        clicks = [c[0][-1] for c in self.calls if c[0][1] == "click"]
        self.assertEqual(clicks[-2:], ["0x40", "0x80"])


# ---- screen ------------------------------------------------------------------------------

@unittest.skipUnless(HAVE_PIL, "Pillow missing")
class ScreenTests(Sandbox):
    def test_region_parse(self):
        self.assertEqual(screen.parse_region("10,20,300,200"), (10, 20, 300, 200))
        self.assertEqual(screen.parse_region("10 20 300x200"), (10, 20, 300, 200))
        with self.assertRaises(ValueError):
            screen.parse_region("1,2,3")

    def test_encode_downscales_and_maps(self):
        from PIL import Image
        img = Image.new("RGB", (3840, 2160), "white")
        data, fmt, m = screen.encode(img, screen.Shot(0, 0, 0.5, 3840, 2160))
        self.assertEqual(fmt, "png")
        self.assertLessEqual(max(m.width, m.height), 1568)
        self.assertLessEqual(m.width * m.height, 1_150_000 + 2000)
        # a point at the right edge of the encoded image is the right edge of the 1920-wide desktop
        self.assertAlmostEqual(m.to_screen(m.width, 0)[0], 1920, delta=2)
        self.assertTrue(data.startswith(b"\x89PNG"))

    def test_capture_kde_hidpi_region(self):
        from PIL import Image

        class FakeWB:
            def screens(self):
                return [{"name": "eDP-1", "x": 0, "y": 0, "w": 1280, "h": 800, "scale": 2}]

            def active(self):
                return windows.Window("w1", "t", "a", x=100, y=100, w=400, h=300, screen="eDP-1")

        def fake_run(argv, **kw):
            Image.new("RGB", (2560, 1600), "blue").save(argv[-1])
            return 0, "", ""
        with mock.patch.object(windows, "backend", return_value=FakeWB()), \
                mock.patch.object(screen.desktop, "current", return_value="kde"), \
                mock.patch.object(screen.shutil, "which", return_value="/usr/bin/spectacle"), \
                mock.patch.object(guard, "run", side_effect=fake_run) as r:
            img, shot = screen.capture("screen", "100,100,400,300")
        self.assertEqual(r.call_args.args[0][:4], ["spectacle", "-b", "-n", "-f"])
        self.assertEqual(img.size, (800, 600))          # physical pixels of a logical 400x300 region
        self.assertEqual(shot.to_screen(0, 0), (100, 100))
        self.assertEqual(shot.to_screen(800, 600), (500, 400))

    def test_ocr_tsv_mapping(self):
        tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
               "5\t1\t1\t1\t1\t1\t20\t40\t60\t20\t95\tHello\n"
               "5\t1\t1\t1\t1\t2\t90\t40\t70\t20\t95\tworld\n"
               "5\t1\t1\t1\t2\t1\t20\t100\t50\t20\t95\tSave\n")
        out = screen.format_tsv(tsv, screen.Shot(ox=1000, oy=0, k=0.5), up=2)
        self.assertEqual(out.splitlines(), ["[1005,10,35,5] Hello world", "[1005,25,12,5] Save"])


# ---- windows ---------------------------------------------------------------------------------

class FakeKWin:
    def __init__(self, answers):
        self.bodies = []
        self.answers = answers

    def eval(self, body, timeout=5):
        self.bodies.append(body)
        for key, val in self.answers.items():
            if key in body:
                return val
        return "ok"


WIN_A = {"id": "{aaa}", "title": "Inbox — Zen Browser", "app": "zen", "pid": 4242, "x": 0, "y": 0, "w": 1200,
         "h": 800, "client": [0, 30, 1200, 770], "desktop": "Desktop 1", "screen": "eDP-1", "active": True,
         "minimized": False}
WIN_B = {**WIN_A, "id": "{bbb}", "title": "~ : fish — Konsole", "app": "konsole", "pid": 77, "active": False}


class WindowTests(Sandbox):
    def kwin(self):
        return windows.KWinBackend(FakeKWin({"windowList().filter": [WIN_A, WIN_B],
                                             "workspace.activeWindow; out": WIN_A,
                                             "workspace.screens": [{"name": "eDP-1", "x": 0, "y": 0, "w": 1920,
                                                                    "h": 1080, "scale": 1.25}]}))

    def test_list_and_resolve(self):
        b = self.kwin()
        ws = b.list()
        self.assertEqual([w.app for w in ws], ["zen", "konsole"])
        self.assertIn("ACTIVE", ws[0].line())
        self.assertEqual(windows.resolve("active", b).id, "{aaa}")
        self.assertEqual(windows.resolve("konsole", b).id, "{bbb}")
        self.assertEqual(windows.resolve("inbox", b).id, "{aaa}")
        self.assertEqual(windows.resolve("{bbb}", b).app, "konsole")
        with self.assertRaises(LookupError):
            windows.resolve("gimp", b)

    def test_actions_send_js(self):
        b = self.kwin()
        b.focus("{bbb}")
        b.move("{bbb}", 10, 20)
        b.resize("{bbb}", 800, 600)
        b.close("{bbb}")
        bodies = b.k.bodies
        self.assertIn('aiwsFind("{bbb}")', bodies[0])
        self.assertIn("workspace.activeWindow = w", bodies[0])
        self.assertIn("q.x = 10; q.y = 20", bodies[1])
        self.assertIn("q.width = 800; q.height = 600", bodies[2])
        self.assertIn("closeWindow()", bodies[3])

    def test_action_on_missing_window_raises(self):
        b = windows.KWinBackend(FakeKWin({"aiwsFind": "no such window"}))
        with self.assertRaises(RuntimeError):
            b.close("{zzz}")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_generated_kwin_scripts_parse(self):
        b = self.kwin()
        b.list(), b.active(), b.screens(), b.focus("x"), b.move("x", 1, 2), b.resize("x", 3, 4), b.close("x")
        for i, body in enumerate(b.k.bodies):
            f = self.d / f"s{i}.js"
            f.write_text(windows.compose_js(body, ":1.42", f"t{i}"))
            r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_hyprland(self):
        clients = [{"address": "0x1", "title": "Vivaldi", "class": "vivaldi-stable", "pid": 5, "at": [10, 20],
                    "size": [800, 600], "workspace": {"id": 1, "name": "1"}, "monitor": 0, "floating": False,
                    "mapped": True, "hidden": False}]
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            if argv[:3] == ["hyprctl", "-j", "clients"]:
                return 0, json.dumps(clients), ""
            if argv[:3] == ["hyprctl", "-j", "activewindow"]:
                return 0, json.dumps(clients[0]), ""
            if argv[:3] == ["hyprctl", "-j", "monitors"]:
                return 0, json.dumps([{"name": "DP-1", "x": 0, "y": 0, "width": 2560, "height": 1440,
                                       "scale": 2.0, "transform": 0}]), ""
            return 0, "ok", ""
        with mock.patch.object(windows.shutil, "which", return_value="/usr/bin/hyprctl"):
            h = windows.HyprBackend(run=run)
        ws = h.list()
        self.assertEqual(ws[0].id, "0x1")
        self.assertTrue(ws[0].active)
        self.assertEqual(h.screens()[0]["w"], 1280)
        h.move("0x1", 5, 6)
        self.assertEqual(calls[-2], ["hyprctl", "dispatch", "setfloating", "address:0x1"])
        self.assertEqual(calls[-1], ["hyprctl", "dispatch", "movewindowpixel", "exact 5 6,address:0x1"])
        h.focus("0x1")
        self.assertEqual(calls[-1], ["hyprctl", "dispatch", "focuswindow", "address:0x1"])


# ---- AT-SPI (fake tree) ---------------------------------------------------------------------------

class FakeNode(ui.Node):
    def __init__(self, role, name="", kids=(), states=("showing", "visible", "enabled"), ifs=(), box=None,
                 actions=(), text="", pid=0, editable_ok=True):
        self.role, self.name, self.description = role, name, ""
        self._kids, self._states, self._ifs = list(kids), set(states), set(ifs)
        self._box, self._actions, self._text, self._pid = box, list(actions), text, pid
        self.done, self.editable_ok, self.focused = [], editable_ok, False

    def states(self): return self._states
    def interfaces(self): return self._ifs
    def children(self): return self._kids
    def extents(self, rel): return self._box if rel else None
    def actions(self): return self._actions
    def do_action(self, i): self.done.append(self._actions[i]); return True
    def text(self): return self._text
    def value(self): return ""
    def pid(self): return self._pid
    def focus(self): self.focused = True; return True

    def set_text(self, s):
        if self.editable_ok:
            self._text = s
        return self.editable_ok


def fake_desktop():
    search = FakeNode("entry", "Search", ifs=("Text", "EditableText", "Component"), box=(100, 10, 300, 30),
                      states=("showing", "visible", "enabled", "editable", "focusable"))
    send = FakeNode("push button", "Send", ifs=("Action", "Component"), box=(500, 600, 80, 30), actions=("press",))
    pic = FakeNode("image", "Logo", ifs=("Component",), box=(10, 10, 50, 50))
    hidden = FakeNode("push button", "Hidden", states=("enabled",), actions=("press",))
    doc = FakeNode("document web", "Inbox", ifs=("Text",), text="3 new messages",
                   kids=[FakeNode("panel", kids=[FakeNode("filler", kids=[send, pic])]), hidden])
    frame = FakeNode("frame", "Inbox — Zen Browser", kids=[search, doc], pid=4242,
                     states=("showing", "visible", "enabled", "active"))
    app = FakeNode("application", "Zen", kids=[frame], pid=4242)
    other = FakeNode("application", "Konsole", pid=77, kids=[FakeNode("frame", "~ : fish — Konsole", pid=77)])
    return FakeNode("desktop frame", "main", kids=[other, app]), dict(search=search, send=send, pic=pic, frame=frame)


class UITests(Sandbox):
    def test_find_window_by_kwin_window(self):
        root, n = fake_desktop()
        w = windows.Window(**WIN_A)
        top, app = ui.find_window(root, "active", w)
        self.assertIs(top, n["frame"])
        self.assertEqual(app, "Zen")
        top, _ = ui.find_window(root, "konsole")
        self.assertEqual(top.name, "~ : fish — Konsole")
        top, _ = ui.find_window(root, "")
        self.assertIs(top, n["frame"])

    def test_read_folds_containers_and_offsets(self):
        root, n = fake_desktop()
        out = ui.read(n["frame"], offset=(1000, 30))
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("[e") and "frame 'Inbox — Zen Browser'" in lines[0])
        self.assertTrue(any("push button 'Send' @1500,630 80x30" in ln and "actions=press" in ln for ln in lines))
        self.assertTrue(any("text='3 new messages'" in ln for ln in lines))
        self.assertFalse(any("panel" in ln or "filler" in ln for ln in lines))   # folded away
        self.assertFalse(any("Hidden" in ln for ln in lines))                     # not showing
        self.assertTrue(any("{editable}" in ln for ln in lines))

    def test_query_and_limits(self):
        root, n = fake_desktop()
        out = ui.read(n["frame"], query="send")
        self.assertEqual(len(out.splitlines()), 1)
        out = ui.read(n["frame"], max_nodes=2)
        self.assertIn("stopped at 2 elements", out)

    def ids(self, out):
        import re
        return {m.group(2): m.group(1) for m in re.finditer(r"\[(e\d+)\] [^']*'([^']*)'", out)}

    def test_click_uses_action(self):
        root, n = fake_desktop()
        ids = self.ids(ui.read(n["frame"], offset=(0, 0)))
        r = ui.click(ids["Send"])
        self.assertIn("did 'press'", r)
        self.assertEqual(n["send"].done, ["press"])

    def test_click_falls_back_to_centre(self):
        root, n = fake_desktop()
        ids = self.ids(ui.read(n["frame"], offset=(1000, 30)))
        with mock.patch.object(inputs, "click") as c:
            r = ui.click(ids["Logo"])
        c.assert_called_once_with(1035, 65, space="screen")
        self.assertIn("1035,65", r)

    def test_set_text(self):
        root, n = fake_desktop()
        ids = self.ids(ui.read(n["frame"]))
        self.assertIn("text set", ui.set_text(ids["Search"], "opensuse"))
        self.assertEqual(n["search"]._text, "opensuse")
        n["search"].editable_ok = False
        with mock.patch.object(inputs, "key") as k, mock.patch.object(inputs, "type_text") as t:
            r = ui.set_text(ids["Search"], "tumbleweed")
        k.assert_called_once_with("ctrl+a")
        t.assert_called_once_with("tumbleweed")
        self.assertIn("typed", r)

    def test_unknown_element(self):
        with self.assertRaises(LookupError):
            ui.click("e999999")


# ---- browser ------------------------------------------------------------------------------------

class BrowserLauncherTests(Sandbox):
    def test_add_flag(self):
        f = "--remote-debugging-port=9223"
        self.assertEqual(browser.add_flag("/usr/bin/vivaldi-stable %U", f), f"/usr/bin/vivaldi-stable {f} %U")
        self.assertEqual(
            browser.add_flag("/usr/bin/flatpak run --branch=stable --arch=x86_64 --command=launch-script.sh "
                             "--file-forwarding app.zen_browser.zen @@u %u @@", f),
            "/usr/bin/flatpak run --branch=stable --arch=x86_64 --command=launch-script.sh --file-forwarding "
            f"app.zen_browser.zen {f} @@u %u @@")
        self.assertEqual(browser.add_flag('env MOZ_X=1 "/opt/zen/zen" --new-window', f),
                         f'env MOZ_X=1 "/opt/zen/zen" {f} --new-window')
        self.assertEqual(browser.add_flag(f"zen {f}", f), f"zen {f}")

    def test_enable_disable_flatpak_zen(self):
        sysapps = self.d / "flatpak" / "applications"
        sysapps.mkdir(parents=True)
        (sysapps / "app.zen_browser.zen.desktop").write_text(
            "[Desktop Entry]\nName=Zen\nExec=/usr/bin/flatpak run --command=launch-script.sh app.zen_browser.zen %u\n"
            "[Desktop Action new-window]\nExec=/usr/bin/flatpak run app.zen_browser.zen --new-window\n")
        userapps = self.d / "userapps"
        with mock.patch.object(browser, "APPS", userapps), \
                mock.patch.object(browser, "_app_dirs", return_value=[sysapps]):
            msg = browser.enable("zen")
            self.assertIn("127.0.0.1:9223", msg)
            text = (userapps / "app.zen_browser.zen.desktop").read_text()
            self.assertEqual(text.count("--remote-debugging-port=9223"), 2)
            self.assertIn("X-AIWS-Override=true", text)
            browser.enable("zen")                       # idempotent
            self.assertEqual((userapps / "app.zen_browser.zen.desktop").read_text().count("9223"), 3)
            self.assertIn("zen", json.loads((paths.STATE / "hands-browsers.json").read_text()))
            browser.disable("zen")
            self.assertFalse((userapps / "app.zen_browser.zen.desktop").exists())
            self.assertTrue((sysapps / "app.zen_browser.zen.desktop").exists())

    def test_disable_keeps_users_own_override(self):
        userapps = self.d / "userapps"
        userapps.mkdir()
        (userapps / "vivaldi-stable.desktop").write_text("[Desktop Entry]\nName=My Vivaldi\nExec=vivaldi-stable --x %U\n")
        with mock.patch.object(browser, "APPS", userapps), mock.patch.object(browser, "_app_dirs", return_value=[]):
            browser.enable("vivaldi")
            self.assertIn("--remote-debugging-port=9222", (userapps / "vivaldi-stable.desktop").read_text())
            browser.disable("vivaldi")
            self.assertEqual((userapps / "vivaldi-stable.desktop").read_text(),
                             "[Desktop Entry]\nName=My Vivaldi\nExec=vivaldi-stable --x %U\n")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_page_scripts_parse(self):
        for js in (browser.JS_TEXT, browser.JS_HTML, browser.JS_INTERACTIVE, browser.js_click('a[href="/x"]'),
                   browser.js_type("#q", 'say "hi"\n', True), "document.title", "const a = 1; return a + 1"):
            f = self.d / "p.js"
            f.write_text(browser.wrap_js(js))
            r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{js[:40]}: {r.stderr}")


@unittest.skipUnless(HAVE_WS, "websockets missing")
class BrowserProtocolTests(Sandbox):
    """CDP and BiDi clients against tiny fake servers on 127.0.0.1."""

    def serve_ws(self, handler):
        from websockets.sync.server import serve
        srv = serve(handler, "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return srv.socket.getsockname()[1]

    def test_cdp(self):
        seen = []

        def handler(ws):
            for raw in ws:
                m = json.loads(raw)
                seen.append(m)
                ws.send(json.dumps({"method": "Page.frameNavigated", "params": {}}))   # an event first
                if m["method"] == "Runtime.evaluate":
                    ws.send(json.dumps({"id": m["id"], "result": {"result": {"type": "string",
                                                                            "value": json.dumps("Example")}}}))
                else:
                    ws.send(json.dumps({"id": m["id"], "result": {}}))
        port = self.serve_ws(handler)
        c = browser.CDP(1)
        tab = {"id": "T1", "title": "x", "url": "https://example.com", "ws": f"ws://127.0.0.1:{port}/devtools/page/T1"}
        self.assertEqual(c.evaluate(tab, "document.title"), "Example")
        self.assertTrue(seen[0]["params"]["awaitPromise"])
        self.assertIn("document.title", seen[0]["params"]["expression"])
        c.navigate(tab, "https://opensuse.org")
        self.assertEqual(seen[-1], {"id": 1, "method": "Page.navigate", "params": {"url": "https://opensuse.org"}})

    def test_bidi(self):
        log = []

        def handler(ws):
            for raw in ws:
                m = json.loads(raw)
                log.append(m["method"])
                res = {}
                if m["method"] == "browsingContext.getTree":
                    res = {"contexts": [{"context": "C1", "url": "https://a.example", "children": []},
                                        {"context": "C2", "url": "https://b.example", "children": []}]}
                elif m["method"] == "script.evaluate":
                    ctx = m["params"]["target"]["context"]
                    val = {"t": "A", "v": False} if ctx == "C1" else {"t": "B", "v": True}
                    res = {"type": "success", "result": {"type": "string", "value": json.dumps(val)}}
                ws.send(json.dumps({"type": "success", "id": m["id"], "result": res}))
        port = self.serve_ws(handler)
        b = browser.BiDi(port)
        tabs = b.tabs()
        self.assertEqual([t["id"] for t in tabs], ["C2", "C1"])     # the visible tab first
        self.assertEqual(tabs[0]["title"], "B")
        self.assertEqual(log[0], "session.new")
        self.assertEqual(log[-1], "session.end")
        self.assertIs(browser.pick_tab(type("C", (), {"tabs": lambda self: tabs})(), "a.example"), tabs[1])


# ---- registration --------------------------------------------------------------------------------

class RegisterTests(Sandbox):
    def setUp(self):
        super().setUp()
        self.cfg = self.d / "xdg"
        self.p2 = [mock.patch.object(register, "CONFIG_HOME", self.cfg),
                   mock.patch.object(register, "_command", return_value="/usr/bin/aiws"),
                   mock.patch.object(register, "_installed", return_value=True)]
        for p in self.p2:
            p.start()
        self.home = paths.USER_HOME

    def tearDown(self):
        for p in self.p2:
            p.stop()
        super().tearDown()

    def test_opencode_merges_with_ollama_provider(self):
        f = self.cfg / "opencode" / "opencode.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"$schema": "https://opencode.ai/config.json", "theme": "x",
                                 "provider": {"ollama": {"models": {"qwen3:4b": {}}}},
                                 "mcp": {"other": {"type": "local", "command": ["x"]}}}))
        self.assertIn("added", register.register(["opencode"], quiet=True)["opencode"])
        d = json.loads(f.read_text())
        self.assertEqual(d["mcp"]["aiws-hands"], {"type": "local", "command": ["/usr/bin/aiws", "hands", "serve"],
                                                  "enabled": True})
        self.assertIn("other", d["mcp"])
        self.assertEqual(d["provider"]["ollama"]["models"], {"qwen3:4b": {}})
        self.assertEqual(d["theme"], "x")
        self.assertIn("already", register.register(["opencode"], quiet=True)["opencode"])
        register.register(["opencode"], remove=True, quiet=True)
        self.assertNotIn("aiws-hands", json.loads(f.read_text())["mcp"])

    def test_jsonc_is_never_clobbered(self):
        f = self.home / ".gemini" / "settings.json"
        f.parent.mkdir(parents=True)
        f.write_text('{ // my comment\n "theme": "x" }')
        self.assertIn("skipped", register.register(["gemini"], quiet=True)["gemini"])
        self.assertIn("my comment", f.read_text())

    def test_json_agents(self):
        res = register.register(["gemini", "qwen", "copilot", "cursor-agent"], quiet=True)
        self.assertTrue(all(v.startswith("added") for v in res.values()), res)
        g = json.loads((self.home / ".gemini" / "settings.json").read_text())
        self.assertEqual(g["mcpServers"]["aiws-hands"]["args"], ["hands", "serve"])
        c = json.loads((self.home / ".copilot" / "mcp-config.json").read_text())
        self.assertEqual(c["mcpServers"]["aiws-hands"]["type"], "local")
        self.assertEqual(c["mcpServers"]["aiws-hands"]["tools"], ["*"])
        reg = register.registered()
        self.assertTrue(reg["gemini"] and reg["qwen"] and reg["copilot"] and reg["cursor-agent"])

    def test_toml_agents_append_and_remove(self):
        import tomllib
        f = self.home / ".codex" / "config.toml"
        f.parent.mkdir(parents=True)
        f.write_text('model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "x"\n')
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(f.parent), "GROK_HOME": str(self.home / ".grok")}):
            res = register.register(["codex", "grok"], quiet=True)
            self.assertTrue(res["codex"].startswith("added") and res["grok"].startswith("added"), res)
            d = tomllib.loads(f.read_text())
            self.assertEqual(d["mcp_servers"]["aiws-hands"]["args"], ["hands", "serve"])
            self.assertEqual(d["mcp_servers"]["aiws-hands"]["tool_timeout_sec"], 900)
            self.assertEqual(d["model"], "gpt-5")
            g = tomllib.loads((self.home / ".grok" / "config.toml").read_text())
            self.assertEqual(set(g["mcp_servers"]["aiws-hands"]), {"command", "args"})
            self.assertIn("already", register.register(["codex"], quiet=True)["codex"])
            register.register(["codex"], remove=True, quiet=True)
            d = tomllib.loads(f.read_text())
            self.assertNotIn("aiws-hands", d["mcp_servers"])
            self.assertIn("other", d["mcp_servers"])

    def test_claude_uses_its_cli(self):
        with mock.patch.object(register.util, "which", return_value="/home/u/.local/bin/claude"), \
                mock.patch.object(register.subprocess, "run",
                                  return_value=subprocess.CompletedProcess([], 0, "", "")) as r:
            res = register.register(["claude"], quiet=True)
        self.assertIn("added", res["claude"])
        self.assertEqual(r.call_args.args[0], ["/home/u/.local/bin/claude", "mcp", "add", "--scope", "user",
                                               "aiws-hands", "--", "/usr/bin/aiws", "hands", "serve"])
        (self.home / ".claude.json").write_text(json.dumps({"mcpServers": {"aiws-hands": {}}}))
        with mock.patch.object(register.util, "which", return_value="/x/claude"):
            self.assertIn("already", register.register(["claude"], quiet=True)["claude"])

    def test_not_installed_skipped(self):
        with mock.patch.object(register, "_installed", return_value=False):
            res = register.register(["codex"], quiet=True)
        self.assertEqual(res["codex"], "not installed")


# ---- system tools ------------------------------------------------------------------------------------

class SystemTests(Sandbox):
    def test_run_and_root_gate(self):
        from aiws.hands import system
        self.assertTrue(system.run("echo hi").startswith("exit=0\n--- stdout ---\nhi"))
        self.set_setting("hands.root", False)
        with self.assertRaises(guard.Blocked):
            system.run("id", as_root=True)

    def test_files(self):
        from aiws.hands import system
        p = self.d / "a" / "b.txt"
        system.write_file(str(p), "one\n")
        system.write_file(str(p), "two\n", append=True)
        self.assertEqual(system.read_file(str(p)), "one\ntwo\n")
        self.assertIn("truncated", system.read_file(str(p), max_bytes=3))
        self.assertEqual(system.read_file(str(p), offset=4), "two\n")

    def test_aiws_refuses_interactive(self):
        from aiws.hands import system
        self.assertIn("interactive", system.aiws("monitor"))
        self.assertIn("interactive", system.aiws("models run qwen3:4b"))
        self.assertIn("interactive", system.aiws("agent claude"))


# ---- server glue, in process (fake capture / fake AT-SPI / fake KWin) ----------------------------------

@unittest.skipUnless(HAVE_MCP and HAVE_PIL, "mcp SDK or Pillow missing")
class ServerGlueTests(Sandbox):
    def call(self, name, args):
        from aiws.hands import server
        res = asyncio.run(server.mcp.call_tool(name, args))
        return res[0] if isinstance(res, tuple) else res

    def test_screenshot_returns_image_and_mapping(self):
        from PIL import Image
        img = Image.new("RGB", (2560, 1600), "red")
        with mock.patch.object(screen, "capture", return_value=(img, screen.Shot(0, 0, 0.5, 2560, 1600))):
            content = self.call("screenshot", {"target": "screen"})
        kinds = [c.type for c in content]
        self.assertEqual(kinds, ["image", "text"])
        self.assertEqual(content[0].mimeType, "image/png")
        self.assertIn("Screen point", content[1].text)
        self.assertIsNotNone(screen.last_shot)
        self.assertEqual(guard.tail(1)[0]["tool"], "screenshot")

    def test_read_ui_then_click_element(self):
        root, n = fake_desktop()
        kw = windows.KWinBackend(FakeKWin({"windowList().filter": [WIN_A, WIN_B], "workspace.activeWindow; out": WIN_A}))
        with mock.patch.object(ui, "desktop_root", return_value=root), \
                mock.patch.object(windows, "backend", return_value=kw):
            text = self.call("read_ui", {})[0].text
            self.assertIn("Zen · window 'Inbox — Zen Browser' · 0,0 1200x800", text)
            eid = next(ln.split("]")[0].strip("[ ") for ln in text.splitlines() if "'Send'" in ln)
            self.assertIn("@500,630", text)                 # window-relative + KWin content-area offset
            out = self.call("click_element", {"element_id": eid})[0].text
        self.assertIn("did 'press'", out)

    def test_switched_off_tool_reports_error(self):
        from mcp.server.fastmcp.exceptions import ToolError
        self.set_setting("hands.screen", False)
        with self.assertRaises(ToolError) as e:
            self.call("list_windows", {})
        self.assertIn("hands.screen", str(e.exception))


# ---- MCP protocol: a real client talks to `aiws hands serve` over stdio --------------------------------

@unittest.skipUnless(HAVE_MCP, "mcp SDK missing")
class MCPProtocolTests(unittest.TestCase):
    EXPECTED = {"screenshot", "ocr", "list_windows", "active_window", "read_ui", "focus_window", "move_window",
                "resize_window", "close_window", "type_text", "key", "mouse_move", "mouse_click", "mouse_scroll",
                "mouse_drag", "click_element", "set_text", "clipboard_get", "clipboard_set", "open", "notify",
                "browser_tabs", "browser_read", "browser_navigate", "browser_eval", "browser_click",
                "browser_type", "browser_screenshot", "run", "read_file", "write_file", "system_status",
                "aiws", "hands_status"}

    def test_list_and_call(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        # a sealed-off environment: no session bus, no display, no real home
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(d), "XDG_CONFIG_HOME": str(d / "c"),
               "XDG_STATE_HOME": str(d / "s"), "XDG_CACHE_HOME": str(d / "k"), "XDG_DATA_HOME": str(d / "data"),
               "PYTHONPATH": str(SRC), "OLLAMA_HOST_URL": "http://127.0.0.1:9"}
        params = StdioServerParameters(command=sys.executable, args=["-m", "aiws", "hands", "serve"], env=env)
        out = {}

        async def go():
            async with stdio_client(params) as (r, w):
                async with ClientSession(r, w) as s:
                    init = await s.initialize()
                    out["instructions"] = init.instructions or ""
                    out["tools"] = {t.name: t for t in (await s.list_tools()).tools}
                    out["status"] = await s.call_tool("system_status", {})
                    out["run"] = await s.call_tool("run", {"command": "echo mcp-ok"})
                    (d / "s" / "aiws").mkdir(parents=True, exist_ok=True)
                    (d / "s" / "aiws" / "hands-stopped").write_text("{}")
                    out["blocked"] = await s.call_tool("run", {"command": "echo nope"})
                    out["hstatus"] = await s.call_tool("hands_status", {})
        asyncio.run(asyncio.wait_for(go(), 90))
        tools = out["tools"]
        self.assertEqual(set(tools), self.EXPECTED)
        self.assertIn("Meta+Ctrl+Esc", out["instructions"])
        self.assertTrue(tools["screenshot"].annotations.readOnlyHint)
        self.assertTrue(tools["run"].annotations.destructiveHint)
        self.assertIn("command", tools["run"].inputSchema["properties"])
        self.assertFalse(out["status"].isError, out["status"])
        snap = json.loads(out["status"].content[0].text)
        self.assertIn("hands", snap)
        self.assertIn("in_control", snap["hands"])
        self.assertFalse(out["run"].isError)
        self.assertIn("mcp-ok", out["run"].content[0].text)
        self.assertTrue(out["blocked"].isError)
        self.assertIn("STOPPED", out["blocked"].content[0].text)
        self.assertFalse(out["hstatus"].isError)
        self.assertIn("STOPPED by the kill switch", out["hstatus"].content[0].text)
        log = [json.loads(ln) for ln in (d / "s" / "aiws" / "hands.log").read_text().splitlines()]
        self.assertEqual([e["tool"] for e in log], ["system_status", "run", "run", "hands_status"])
        self.assertEqual([e["ok"] for e in log], [True, True, False, True])


if __name__ == "__main__":
    unittest.main()
