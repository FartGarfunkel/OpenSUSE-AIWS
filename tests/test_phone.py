"""aiws phone: KDE Connect firewall wiring and the Messages (RCS) app window. No network, no root."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("AIWS_HOME", str(ROOT))
from aiws import phone  # noqa: E402


class Phone(unittest.TestCase):
    def test_messages_app_window(self):
        calls = []
        orig_b, orig_p = phone._app_browser, phone.subprocess.Popen
        try:
            phone._app_browser = lambda: ["vivaldi"]
            phone.subprocess.Popen = lambda cmd, **kw: calls.append(cmd)
            phone.open_web()
            phone._app_browser = lambda: None
            phone.open_web()
        finally:
            phone._app_browser, phone.subprocess.Popen = orig_b, orig_p
        self.assertEqual(calls[0][:2], ["vivaldi", "--app=https://messages.google.com/web/conversations"])
        self.assertEqual(calls[1], ["xdg-open", phone.MESSAGES_URL])

    def test_desktop_file(self):
        d = (ROOT / "data" / "phone" / "aiws-messages.desktop").read_text()
        self.assertIn("Exec=aiws phone messages", d)
        self.assertIn("StartupWMClass=aiws-messages", d)

    def test_firewall_wiring(self):
        helper = (ROOT / "system" / "libexec" / "aiws-privileged").read_text()
        self.assertRegex(helper, r"kdeconnect-firewall\)(.|\n)*--add-service=kdeconnect")
        self.assertIn("kdeconnect-firewall", (ROOT / "system" / "libexec" / "aiws-firstboot").read_text())
        spec = (ROOT / "packaging" / "aiws.spec").read_text()
        self.assertIn("%triggerin -- kdeconnect-kde", spec)
        self.assertTrue(re.search(r"Recommends:\s+\(kdeconnect-kde if", spec))


class Kept(unittest.TestCase):
    """phonemsg: RCS chats kept from the phone's message notifications."""

    def setUp(self):
        import tempfile
        from aiws import phonemsg
        self.pm = phonemsg
        self.tmp = tempfile.TemporaryDirectory()
        self.con = phonemsg.connect(Path(self.tmp.name) / "m.sqlite")

    def tearDown(self):
        self.con.close()
        self.tmp.cleanup()

    def n(self, text, title="Alex", iid="k1", pid="7", reply="r1", app="Messages", group=False):
        return {"appName": app, "title": title, "text": text, "internalId": iid, "publicId": pid,
                "replyId": reply, "isGroupConversation": group}

    def bodies(self, title="Alex"):
        return [m["body"] for m in self.pm.rcs_messages(self.con, self.pm.conv_key("dev", title))]

    def test_new_lines(self):
        nl = self.pm.new_lines
        self.assertEqual(nl([], ["a"]), ["a"])
        self.assertEqual(nl(["a", "b"], ["a", "b", "c"]), ["c"])
        self.assertEqual(nl(["a", "b"], ["b", "c"]), ["c"])          # older lines trimmed
        self.assertEqual(nl(["a", "ok"], ["a", "ok", "ok"]), ["ok"])   # the same text twice
        self.assertEqual(nl(["a", "b"], ["a", "b"]), [])                # re-sent (reconnect)
        self.assertEqual(nl(["a", "b"], ["x", "y"]), ["x", "y"])

    def test_keep_update_reconnect(self):
        self.assertEqual(self.pm.keep_notification(self.con, "dev", self.n("hi")), 1)
        self.assertEqual(self.pm.keep_notification(self.con, "dev", self.n("hi\nare you there?")), 1)
        self.assertEqual(self.pm.keep_notification(self.con, "dev", self.n("hi\nare you there?")), 0)
        self.assertEqual(self.bodies(), ["hi", "are you there?"])
        c = self.pm.rcs_conversations(self.con)[0]
        self.assertTrue(c["can_reply_rcs"])
        self.assertEqual(c["unread"], 2)
        self.pm.notification_gone(self.con, "dev", "7")
        self.assertFalse(self.pm.rcs_conversations(self.con)[0]["can_reply_rcs"])
        self.pm.mark_read(self.con, c["key"])
        self.assertEqual(self.pm.rcs_conversations(self.con)[0]["unread"], 0)

    def test_other_apps_ignored(self):
        self.assertEqual(self.pm.keep_notification(self.con, "dev", self.n("mail", app="Outlook")), 0)
        self.assertEqual(self.pm.rcs_conversations(self.con), [])

    def test_own_reply_not_incoming(self):
        self.pm.keep_notification(self.con, "dev", self.n("hi"))
        key = self.pm.conv_key("dev", "Alex")
        self.pm.add_outgoing(self.con, key, "on my way", "rcs-reply")
        self.pm.keep_notification(self.con, "dev", self.n("hi\nYou: on my way"))
        msgs = self.pm.rcs_messages(self.con, key)
        self.assertEqual([(m["incoming"], m["body"]) for m in msgs], [(True, "hi"), (False, "on my way")])

    def test_group_sender(self):
        self.pm.keep_notification(self.con, "dev", self.n("Sam: dinner at 7?", title="Family", group=True))
        m = self.pm.rcs_messages(self.con, self.pm.conv_key("dev", "Family"))[0]
        self.assertEqual((m["sender"], m["body"]), ("Sam", "dinner at 7?"))

    def test_store_private(self):
        self.assertEqual(os.stat(Path(self.tmp.name) / "m.sqlite").st_mode & 0o077, 0)

    def test_contacts_and_numbers(self):
        import tempfile
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "kdeconnect-dev"
            d.mkdir()
            (d / "1.vcf").write_text("BEGIN:VCARD\nVERSION:2.1\nFN:Alex Doe\nTEL;CELL:+1 (555) 010-2030\nEND:VCARD\n")
            c = self.pm.contacts("dev", base=Path(t))
            self.assertEqual(c, {"Alex Doe": ["+1 (555) 010-2030"]})
        self.assertEqual(self.pm.normalize_number("+1 (555) 010-2030"), "5550102030")
        self.assertEqual(self.pm.normalize_number("555-010-2030"), "5550102030")

    def test_parse_sms_struct(self):
        m = self.pm.parse_message((0, "hello", [("+15550102030",)], 1700000000000, 1, 0, 42, 9, -1, []))
        self.assertEqual((m["body"], m["addresses"], m["incoming"], m["thread"], m["read"]),
                         ("hello", ["+15550102030"], True, 42, False))

    def test_service_wired(self):
        unit = (ROOT / "system" / "systemd" / "user" / "aiws-phone.service").read_text()
        self.assertIn("ExecStart=/usr/bin/aiws phone watch", unit)
        self.assertIn("enable aiws-phone.service", (ROOT / "system" / "presets" / "90-aiws-user.preset").read_text())


class MessagesApp(unittest.TestCase):
    def test_kwin_script_actions(self):
        from unittest import mock
        seen = []
        with mock.patch.object(phone, "_kwin_js", lambda js: seen.append(js) or ["vivaldi-messages.google.com__web_conversations-Default"]):
            self.assertEqual(phone._kwin_messages("activate"), "vivaldi-messages.google.com__web_conversations-Default")
            phone._kwin_messages("minimize")
            phone._kwin_messages("none")
        self.assertIn("workspace.activeWindow = w", seen[0])
        self.assertIn("w.minimized = true", seen[1])
        self.assertNotIn("minimized", seen[2].split("console.info")[0].replace("w.minimized = false", ""))
        for js in seen:
            self.assertIn(phone.MSG_MATCH, js)

    def test_background_only_after_use(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(phone, "MSG_USED", Path(t) / "used"), \
                    mock.patch.object(phone.subprocess, "Popen") as po:
                self.assertEqual(phone.open_messages(["--background"]), 0)
                po.assert_not_called()

    def test_launcher_names_the_window(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": t}):
                phone._messages_launcher("chromium-messages.google.com__web_conversations-Default")
                text = (Path(t) / "applications" / "aiws-messages.desktop").read_text()
        self.assertIn("StartupWMClass=chromium-messages.google.com__web_conversations-Default", text)
        self.assertIn("Exec=aiws phone messages", text)


class PromptAndIcons(unittest.TestCase):
    def test_prompt_has_no_agent_by_default(self):
        import tempfile
        from unittest import mock
        from aiws import shell
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(shell, "CACHE_DIR", Path(t)), mock.patch.object(shell, "PROMPT_CACHE", Path(t) / "prompt"):
                shell.write_prompt_cache("opencode", ["qwen3:4b"])
                self.assertEqual((Path(t) / "prompt").read_text(), "\t●\tqwen3:4b\n")

    def test_store_icons_retry_only_over_the_fallback(self):
        import tempfile
        from unittest import mock
        from aiws import theme
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(theme, "DATA_HOME", Path(t)):
                for cur, want in (("breeze-dark", True), ("breeze", True), ("Papirus-Dark", False)):
                    with mock.patch.object(theme, "current_icons", lambda c=cur: c):
                        self.assertEqual(theme.store_icons_pending(), want, cur)
                d = Path(t) / "icons" / "Breeze-openSUSE Dark Icons"
                d.mkdir(parents=True)
                (d / "index.theme").write_text("[Icon Theme]\n")
                with mock.patch.object(theme, "current_icons", lambda: "breeze-dark"):
                    self.assertFalse(theme.store_icons_pending())


if __name__ == "__main__":
    unittest.main()
