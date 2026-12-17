"""aiws doctor: the "Errors this boot" section groups repeats, drops known-harmless
floods and stays short. Synthetic journal lines only.

Run: python3 -m pytest tests/  (or python3 tests/test_doctor.py)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("AIWS_HOME", str(ROOT))
from aiws import doctor  # noqa: E402

T0 = 1_796_841_000_000_000   # journald microseconds


def entry(ident, msg, sec):
    return json.dumps({"SYSLOG_IDENTIFIER": ident, "MESSAGE": msg, "__REALTIME_TIMESTAMP": str(T0 + sec * 1_000_000)})


class GroupErrors(unittest.TestCase):
    def test_groups_repeats_latest_first(self):
        lines = [
            entry("kernel", "snd_hda_intel 0000:12:00.6: no codecs found!", 1),
            entry("conmon", "conmon 6637826d74e20cb0f318 <error>: Failed to create container: exit status 1", 5),
            entry("conmon", "conmon 1bbae9a2d3f4f5a6b7c8 <error>: Failed to create container: exit status 1", 9),
            entry("chronyd", "Could not add source 192.168.1.1 : Already in use", 7),
        ]
        out = doctor.group_errors(lines).splitlines()
        self.assertEqual(len(out), 3)
        self.assertIn("2x conmon:", out[0])
        self.assertIn("1bbae9a2d3f4f5a6b7c8", out[0])   # the latest repeat is shown
        self.assertIn("chronyd", out[1])
        self.assertIn("kernel", out[2])

    def test_known_harmless_left_out(self):
        lines = [entry("wpa_supplicant", "nl80211: Failed to open /proc/sys/net/ipv4/conf/wlp14s0/"
                       "drop_unicast_in_l2_multicast: Read-only file system", i) for i in range(50)]
        lines += [entry("wpa_supplicant", "nl80211: Failed to set IPv6 unicast in multicast filter", i) for i in range(50)]
        lines += [entry("(sd-pam)", "pam_wtmpdb(login:session): Cannot create/open database "
                        "(/var/lib/wtmpdb/wtmp.db): unable to open database file", i) for i in range(30)]
        lines += [entry("kwin_wayland", "Input method is trying to show itself", 3)]
        lines += [entry("bootctl", "Random seed file '/boot/efi/loader/random-seed' is world accessible", 2)]
        out = doctor.group_errors(lines)
        self.assertNotIn("drop_unicast", out)
        self.assertNotIn("Cannot create/open", out)
        self.assertNotIn("Input method", out)
        self.assertIn("bootctl", out)
        self.assertIn("wpa_supplicant multicast filter (100x)", out)
        self.assertIn("pam_wtmpdb (30x)", out)

    def test_short(self):
        lines = [entry(f"app{i}", f"distinct failure {chr(97 + i)}", i) for i in range(26)]
        out = doctor.group_errors(lines).splitlines()
        self.assertEqual(len(out), doctor.ERR_GROUPS + 1)
        self.assertIn("11 more kinds", out[-1])

    def test_odd_input(self):
        lines = ["not json", "[]", json.dumps({"MESSAGE": [104, 105, 255], "_COMM": "x"}),
                 json.dumps({"MESSAGE": "   "}), json.dumps({"MESSAGE": "no time"})]
        out = doctor.group_errors(lines)
        self.assertIn("x: hi", out)
        self.assertIn("--:--:-- ", out)
        self.assertEqual(doctor.group_errors([]), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
