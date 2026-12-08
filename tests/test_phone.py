"""aiws phone: KDE Connect firewall wiring and the Messages (RCS) app window. No network, no root."""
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
            phone.open_messages()
            phone._app_browser = lambda: None
            phone.open_messages()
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


if __name__ == "__main__":
    unittest.main()
