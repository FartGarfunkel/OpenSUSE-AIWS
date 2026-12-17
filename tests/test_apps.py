"""Default apps (aiws apps): catalog, Claude Desktop's apt verification on
synthetic data, version order, GitHub release parsing, and the argument
checks in aiws-privileged. No network, no root.

Run: python3 -m pytest tests/  (or python3 tests/test_apps.py)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("AIWS_HOME", str(ROOT))
from aiws import apps, debrepo  # noqa: E402

HELPER = ROOT / "system" / "libexec" / "aiws-privileged"
GPG = shutil.which("gpg") or shutil.which("gpg2")


# ---- catalog ---------------------------------------------------------------------

class Catalog(unittest.TestCase):
    raw = apps.load_raw()
    defaults = json.loads((ROOT / "data" / "settings-default.json").read_text())

    def test_valid(self):
        self.assertEqual(apps.validate(self.raw), [])

    def test_categories_match(self):
        self.assertEqual(tuple(self.raw["categories"]), apps.CATEGORIES)

    def test_selected_defaults_follow_catalog(self):
        self.assertEqual(sorted(self.defaults["apps"]["selected"]),
                         sorted(a["id"] for a in self.raw["apps"] if a["default"]))
        self.assertTrue(self.defaults["apps"]["first_boot"])

    def test_agents_defaults(self):
        self.assertEqual(self.defaults["agents"]["default"], "opencode")
        self.assertEqual(self.defaults["agents"]["preinstall"], ["opencode", "claude", "grok"])
        ids = {a["id"] for a in json.loads((ROOT / "data/catalog/agents.json").read_text())["agents"]}
        self.assertTrue(set(self.defaults["agents"]["preinstall"]) <= ids)

    def test_artcraft_menu_lists_every_craft_app(self):
        menu = (ROOT / "data/menus/aiws-artcraft.menu").read_text()
        art = next(a for a in self.raw["apps"] if a["id"] == "artcraft")
        for d in art["desktop"] + [x.get("desktop", f"ai.storyteller.{x['package']}.desktop") for x in art["suite"]]:
            self.assertIn(f"<Filename>{d}</Filename>", menu)
        self.assertIn("<Directory>aiws-artcraft.directory</Directory>", menu)
        self.assertTrue((ROOT / "data/menus/aiws-artcraft.directory").is_file())

    def test_requested_apps_present(self):
        by = {a["id"]: a for a in self.raw["apps"]}
        self.assertEqual(by["zen"]["flatpak"], "app.zen_browser.zen")
        self.assertEqual(by["zen"]["category"], "browser")
        self.assertTrue(by["zen"]["default"])
        self.assertEqual(by["wave"]["github"]["repo"], "wavetermdev/waveterm")
        self.assertTrue(by["wave"]["default"])
        self.assertEqual(by["artcraft"]["github"]["repo"], "storytold/craft-launcher")
        self.assertTrue(by["artcraft"]["options"]["craft_suite"])     # the suite ships by default
        self.assertFalse(by["lmstudio"]["default"])
        self.assertIn("unofficial", by["claude-desktop"]["note"])

    def test_wave_is_not_the_terminal(self):
        self.assertEqual(self.defaults["desktop"]["terminal"], "auto")

    def test_bad_entries_rejected(self):
        bad = {"apps": [
            {"id": "X", "name": "x", "category": "nope", "source": "zypper", "default": True},
            {"id": "p", "name": "p", "category": "ai", "source": "zypper", "default": True,
             "proprietary": True, "packages": ["p"]},
            {"id": "r", "name": "r", "category": "ai", "source": "vendor-repo", "default": True,
             "repo": "evil", "packages": ["r"]},
            {"id": "g", "name": "g", "category": "dev", "source": "github-rpm", "default": True,
             "packages": ["g"], "github": {"repo": "a/b", "resolve": "redirect", "asset": "^g\\.rpm$"}},
            {"id": "f", "name": "f", "category": "ai", "source": "flatpak", "default": True, "flatpak": "nodots"},
            {"id": "u", "name": "u", "category": "ai", "source": "appimage", "default": False, "url": "http://x"},
        ]}
        errs = "\n".join(apps.validate(bad))
        for frag in ("X: bad id", "category 'nope'", "p: proprietary", "r: repo 'evil'",
                     "g: github.asset needs", "g: redirect resolution needs", "f: needs a flatpak",
                     "u: AppImages are per user", "u: needs an https url"):
            self.assertIn(frag, errs)


class NeverOnTheIso(unittest.TestCase):
    """Proprietary apps must never be copied onto the ISO; zypper defaults must be."""

    raw = apps.load_raw()

    def iso_pkgs(self):
        text = (ROOT / "iso" / "remaster-dvd.sh").read_text()
        m = re.search(r'EXTRA_PKGS="([^"]*)"', text)
        return set(m.group(1).split())

    def pattern_pkgs(self):
        spec = (ROOT / "packaging" / "aiws.spec").read_text()
        block = spec.split("%package -n patterns-aiws", 1)[1].split("%description -n patterns-aiws", 1)[0]
        names = set()
        for line in block.splitlines():
            if line.startswith(("Requires:", "Recommends:")):
                names |= set(re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*", line.split(":", 1)[1]))
        return names

    def test_proprietary_not_on_iso(self):
        on_iso = self.iso_pkgs() | self.pattern_pkgs()
        for a in self.raw["apps"]:
            if a.get("proprietary"):
                self.assertNotEqual(a["source"], "zypper", a["id"])
                for p in a.get("packages", []):
                    self.assertNotIn(p, on_iso, f"{a['id']}: {p} would end up on the ISO")

    def test_zypper_defaults_on_iso_and_in_pattern(self):
        iso, pat = self.iso_pkgs(), self.pattern_pkgs()
        for a in self.raw["apps"]:
            if a["source"] == "zypper" and a["default"]:
                for p in a["packages"]:
                    self.assertIn(p, iso, f"{p} missing from EXTRA_PKGS")
                    self.assertIn(p, pat, f"{p} missing from patterns-aiws")


# ---- versions ----------------------------------------------------------------------

class Versions(unittest.TestCase):
    def test_deb_order(self):
        cases = [("1.0", "1.0", 0), ("1.0", "1.1", -1), ("1.0~rc1", "1.0", -1), ("1:0.1", "2.0", 1),
                 ("1.0-1", "1.0-2", -1), ("18.35363.2", "18.19841.1", 1), ("6.28899.6", "18.19841.1", -1),
                 ("1.0a", "1.0", 1), ("1.0+b1", "1.0", 1), ("1.0.0", "1.0", 1), ("2.9939.4", "2.110.1", 1)]
        for a, b, want in cases:
            got = debrepo.deb_version_cmp(a, b)
            self.assertEqual((got > 0) - (got < 0), want, f"{a} vs {b}")

    def test_rpm_order(self):
        cases = [("0.20.7", "0.20.7", 0), ("0.20.7", "0.20.10", -1), ("0.14.5", "0.14.4", 1),
                 ("1.0~rc1", "1.0", -1), ("1.0a", "1.0", 1), ("1.0", "1.0.1", -1), ("2.0", "10.0", -1),
                 ("1.0^git1", "1.0", 1), ("1.0^git1", "1.0.1", -1)]
        for a, b, want in cases:
            self.assertEqual(apps.rpmvercmp(a, b), want, f"{a} vs {b}")

    def test_newest_entry(self):
        entries = [{"Package": "claude-desktop", "Architecture": "amd64", "Version": v,
                    "Filename": f"pool/main/c/claude-desktop/claude-desktop_{v}_amd64.deb",
                    "SHA256": "a" * 64, "Size": "1"} for v in ("5.11492.5", "18.35363.2", "18.19841.1")]
        entries.append(dict(entries[0], Package="other", Version="99"))
        entries.append(dict(entries[0], Architecture="arm64", Version="99"))
        self.assertEqual(debrepo.newest(entries)["Version"], "18.35363.2")

    def test_newest_rejects_path_tricks(self):
        e = {"Package": "claude-desktop", "Architecture": "amd64", "Version": "1",
             "Filename": "../../etc/passwd.deb", "SHA256": "a" * 64, "Size": "1"}
        with self.assertRaises(debrepo.VerifyError):
            debrepo.newest([e])


# ---- Release / Packages ---------------------------------------------------------------

def release_text(packages: bytes, valid_until: str = "Sun, 03 Jan 2100 23:12:02 UTC", suite="stable"):
    h = hashlib.sha256(packages).hexdigest()
    return (f"Origin: Anthropic\nLabel: Anthropic\nSuite: {suite}\nCodename: {suite}\n"
            f"Date: Fri, 04 Dec 2026 23:12:02 +0000\nValid-Until: {valid_until}\n"
            f"Architectures: amd64 arm64\nComponents: main\nSHA256:\n"
            f" {h} {len(packages)} main/binary-amd64/Packages\n"
            f" {'0' * 64} 9 main/binary-amd64/Packages.gz\n")


class ReleaseParsing(unittest.TestCase):
    pk = b"Package: claude-desktop\nVersion: 1\n"

    def test_parse_and_check(self):
        rel = debrepo.parse_release(release_text(self.pk))
        debrepo.check_release(rel, now=time.time())
        debrepo.check_index(rel, "main/binary-amd64/Packages", self.pk)

    def test_tampered_packages(self):
        rel = debrepo.parse_release(release_text(self.pk))
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_index(rel, "main/binary-amd64/Packages", self.pk + b"X")
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_index(rel, "main/binary-i386/Packages", self.pk)

    def test_expired_and_wrong_suite(self):
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_release(debrepo.parse_release(release_text(self.pk, "Mon, 01 Jan 2001 00:00:00 UTC")))
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_release(debrepo.parse_release(release_text(self.pk, suite="unstable")))

    def test_deb822_continuations(self):
        p = debrepo.parse_deb822("A: 1\nDescription: x\n more\n\nA: 2\n")
        self.assertEqual(p, [{"A": "1", "Description": "x\nmore"}, {"A": "2"}])
        with self.assertRaises(debrepo.VerifyError):
            debrepo.parse_deb822(" orphan\n")

    def test_gpg_status(self):
        fp = debrepo.FINGERPRINT
        ok = f"[GNUPG:] GOODSIG BAA929FF1A7ECACE x\n[GNUPG:] VALIDSIG SUBKEY 2026-12-04 1 0 4 0 1 10 00 {fp}\n"
        debrepo.check_gpg_status(ok, fp)
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_gpg_status(ok.replace(fp, "F" * 40), fp)
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_gpg_status("[GNUPG:] BADSIG BAA929FF1A7ECACE x\n" + ok, fp)
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_gpg_status("[GNUPG:] NEWSIG\n", fp)


# ---- synthetic .deb + signed repo -------------------------------------------------------

def _tar(entries, mode):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as t:
        for name, kind, data, perm in entries:
            ti = tarfile.TarInfo(name)
            ti.mode = perm
            if kind == "dir":
                ti.type = tarfile.DIRTYPE
                t.addfile(ti)
            elif kind == "sym":
                ti.type = tarfile.SYMTYPE
                ti.linkname = data
                t.addfile(ti)
            else:
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


def _ar(members):
    out = b"!<arch>\n"
    for name, data in members:
        hdr = f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}".encode() + b"`\n"
        out += hdr + data + (b"\n" if len(data) % 2 else b"")
    return out


CONTROL = """Package: claude-desktop
Version: 2.0.1
Architecture: amd64
Maintainer: Test <t@example.invalid>
Depends: libgtk-3-0, libnss3, kde-cli-tools | trash-cli, libc6 (>= 2.34), xdg-desktop-portal-gtk | xdg-desktop-portal-kde
Recommends: libasound2t64 | libasound2, gnome-keyring | plasma-workspace, qemu-system-x86, ovmf, virtiofsd, made-up-thing
Description: test
"""


def make_deb(path: Path, version="2.0.1"):
    ctl = _tar([("./control", "file", CONTROL.replace("2.0.1", version).encode(), 0o644)], "w:gz")
    data = _tar([
        ("./usr", "dir", None, 0o755), ("./usr/bin", "dir", None, 0o755),
        ("./usr/lib/claude-desktop", "dir", None, 0o755),
        ("./usr/lib/claude-desktop/claude-desktop", "file", b"#!/bin/sh\necho hi\n", 0o755),
        ("./usr/lib/claude-desktop/chrome-sandbox", "file", b"\0ELF", 0o4755),
        ("./usr/bin/claude-desktop", "sym", "/usr/lib/claude-desktop/claude-desktop", 0o777),
        ("./usr/bin/evil", "sym", "../../../../etc/shadow", 0o777),
        ("./usr/share/applications/claude-desktop.desktop", "file",
         b"[Desktop Entry]\nName=Claude\nExec=/usr/bin/claude-desktop %U\n"
         b"TryExec=/usr/lib/claude-desktop/claude-desktop\nIcon=claude-desktop\nType=Application\n", 0o644),
        ("./usr/share/icons/hicolor/256x256/apps/claude-desktop.png", "file", b"PNG", 0o644),
        ("./usr/lib/claude-desktop/resources/linux-mime/com.anthropic.Claude.xml", "file", b"<mime/>", 0o644),
    ], "w:xz")
    path.write_bytes(_ar([("debian-binary", b"2.0\n"), ("control.tar.gz", ctl), ("data.tar.xz", data)]))
    return path


class Deb(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_control_and_members(self):
        deb = make_deb(self.tmp / "x.deb")
        with open(deb, "rb") as f:
            self.assertEqual(list(debrepo.ar_members(f)), ["debian-binary", "control.tar.gz", "data.tar.xz"])
        ctl = debrepo.deb_control(deb)
        self.assertEqual((ctl["Package"], ctl["Version"]), ("claude-desktop", "2.0.1"))

    def test_not_a_deb(self):
        (self.tmp / "y.deb").write_bytes(b"PK\x03\x04 zip")
        with self.assertRaises(debrepo.VerifyError):
            debrepo.deb_control(self.tmp / "y.deb")

    def test_extract_is_safe(self):
        deb = make_deb(self.tmp / "x.deb")
        dest = self.tmp / "out"
        debrepo.extract_data(deb, dest)
        link = dest / "usr/bin/claude-desktop"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), "../lib/claude-desktop/claude-desktop")
        self.assertTrue(link.resolve().is_file())
        self.assertFalse((dest / "usr/bin/evil").exists() or (dest / "usr/bin/evil").is_symlink())
        self.assertFalse(os.stat(dest / "usr/lib/claude-desktop/chrome-sandbox").st_mode & 0o4000)

    def test_dependency_mapping(self):
        ctl = debrepo.parse_deb822(CONTROL)[0]
        need, unknown = debrepo.map_relations(ctl["Depends"])
        self.assertEqual(need, ["libgtk-3-0", "mozilla-nss", "kde-cli-tools6", "glibc", "xdg-desktop-portal-gtk"])
        self.assertEqual(unknown, [])
        rec, unknown = debrepo.map_relations(ctl["Recommends"], lambda n: n == "plasma6-workspace")
        self.assertEqual(rec, ["libasound2", "plasma6-workspace", "qemu-x86", "qemu-ovmf-x86_64", "virtiofsd"])
        self.assertEqual(unknown, ["made-up-thing"])

    def test_desktop_rewrite(self):
        out = debrepo.rewrite_desktop("[Desktop Entry]\nExec=/usr/bin/claude-desktop %U\n"
                                      "TryExec=/usr/lib/claude-desktop/claude-desktop\nIcon=claude-desktop\n"
                                      "Name=/usr/bin/not-touched\n", Path("/opt/claude-desktop"))
        self.assertIn("Exec=/usr/local/bin/claude-desktop %U", out)
        self.assertIn("TryExec=/opt/claude-desktop/usr/lib/claude-desktop/claude-desktop", out)
        self.assertIn("Icon=claude-desktop", out)
        self.assertIn("Name=/usr/bin/not-touched", out)


@unittest.skipUnless(GPG, "gpg not installed")
class SignedRepo(unittest.TestCase):
    """End to end on synthetic data: throw-away key, signed Release, Packages, .deb."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.home = cls.tmp / "gnupg"
        cls.home.mkdir(mode=0o700)
        g = [GPG, "--homedir", str(cls.home), "--batch", "--pinentry-mode", "loopback", "--passphrase", ""]
        subprocess.run(g + ["--quick-gen-key", "AIWS Test <test@example.invalid>", "ed25519", "sign", "1d"],
                       check=True, capture_output=True)
        out = subprocess.run(g + ["--with-colons", "--list-keys"], check=True, capture_output=True, text=True).stdout
        cls.fpr = re.search(r"^fpr:::::::::([0-9A-F]{40}):", out, re.M).group(1)
        cls.key = subprocess.run(g + ["--armor", "--export", cls.fpr], check=True, capture_output=True).stdout
        cls.g = g

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def sign(self, data: bytes, *, clear=False) -> bytes:
        return subprocess.run(self.g + (["--clearsign"] if clear else ["--detach-sign", "--armor"]),
                              input=data, check=True, capture_output=True).stdout

    def stage(self, *, inrelease=False, version="2.0.1", tamper_deb=False):
        st = Path(tempfile.mkdtemp(dir=self.tmp, prefix="claude-desktop."))
        deb = make_deb(st / "claude-desktop.deb", version)
        body = deb.read_bytes()
        fn = f"pool/main/c/claude-desktop/claude-desktop_{version}_amd64.deb"
        pk = (f"Package: claude-desktop\nVersion: 1.0.0\nArchitecture: amd64\nFilename: pool/old.deb\n"
              f"Size: 1\nSHA256: {'b' * 64}\n\n"
              f"Package: claude-desktop\nVersion: {version}\nArchitecture: amd64\nFilename: {fn}\n"
              f"Size: {len(body)}\nSHA256: {hashlib.sha256(body).hexdigest()}\n").encode()
        (st / "Packages").write_bytes(pk)
        rel = release_text(pk).encode()
        if inrelease:
            (st / "InRelease").write_bytes(self.sign(rel, clear=True))
        else:
            (st / "Release").write_bytes(rel)
            (st / "Release.gpg").write_bytes(self.sign(rel))
        (st / "key.asc").write_bytes(self.key)
        if tamper_deb:
            deb.write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
        return st

    def test_detached_and_inline(self):
        for inline in (False, True):
            e = debrepo.verify_index(self.stage(inrelease=inline), fingerprint=self.fpr)
            self.assertEqual(e["Version"], "2.0.1")

    def test_wrong_pin(self):
        with self.assertRaises(debrepo.VerifyError):
            debrepo.verify_index(self.stage(), fingerprint=debrepo.FINGERPRINT)

    def test_tampered_release(self):
        st = self.stage()
        (st / "Release").write_bytes((st / "Release").read_bytes().replace(b"Anthropic", b"Evil", 1))
        with self.assertRaises(debrepo.VerifyError):
            debrepo.verify_index(st, fingerprint=self.fpr)

    def test_tampered_deb(self):
        st = self.stage(tamper_deb=True)
        e = debrepo.verify_index(st, fingerprint=self.fpr)
        with self.assertRaises(debrepo.VerifyError):
            debrepo.check_deb(st / "claude-desktop.deb", e)

    def test_install_and_remove(self):
        st = self.stage()
        prefix, local, manifest = self.tmp / "opt" / "claude-desktop", self.tmp / "local", self.tmp / "m.json"
        rec = debrepo.install_root(st, prefix=prefix, local=local, manifest=manifest, deps=False,
                                   fingerprint=self.fpr)
        self.assertEqual(rec["version"], "2.0.1")
        self.assertIn("libgtk-3-0", rec["depends"])
        self.assertIn("qemu-x86", rec["recommends"])
        b = local / "bin" / "claude-desktop"
        self.assertTrue(b.is_symlink() and b.resolve().name == "claude-desktop" and b.resolve().is_file())
        desk = (local / "share/applications/claude-desktop.desktop").read_text()
        self.assertIn(f"Exec={debrepo.LOCAL}/bin/claude-desktop %U", desk)
        self.assertIn(f"TryExec={prefix}/usr/lib/claude-desktop/claude-desktop", desk)
        self.assertTrue((local / "share/icons/hicolor/256x256/apps/claude-desktop.png").is_symlink())
        self.assertTrue((local / "share/mime/packages/com.anthropic.Claude.xml").is_symlink())
        self.assertEqual(json.loads(manifest.read_text())["desktop"], ["claude-desktop.desktop"])
        # update in place: newer version replaces the tree, links stay valid
        rec2 = debrepo.install_root(self.stage(version="2.1.0"), prefix=prefix, local=local,
                                    manifest=manifest, deps=False, fingerprint=self.fpr)
        self.assertEqual(rec2["version"], "2.1.0")
        self.assertTrue(b.resolve().is_file())
        self.assertFalse(prefix.with_name("claude-desktop.old").exists())
        debrepo.remove_root(prefix=prefix, local=local, manifest=manifest)
        self.assertFalse(prefix.exists() or b.is_symlink() or manifest.exists())
        self.assertFalse((local / "share/applications/claude-desktop.desktop").exists())

    def test_staged_symlink_refused(self):
        st = self.stage()
        real = st / "claude-desktop.deb"
        moved = self.tmp / "elsewhere.deb"
        real.rename(moved)
        real.symlink_to(moved)
        with self.assertRaises(debrepo.VerifyError):
            debrepo.install_root(st, prefix=self.tmp / "o2", local=self.tmp / "l2",
                                 manifest=self.tmp / "m2.json", deps=False, fingerprint=self.fpr)

    def test_detached_file_signature(self):
        f = self.tmp / "pkg.rpm"
        f.write_bytes(b"rpm-bytes" * 1000)
        sig = self.sign(f.read_bytes())
        debrepo.gpg_verify(f, self.key, signature=sig, fingerprint=self.fpr)
        f.write_bytes(b"other")
        with self.assertRaises(debrepo.VerifyError):
            debrepo.gpg_verify(f, self.key, signature=sig, fingerprint=self.fpr)


# ---- GitHub releases, favourites, seeding ----------------------------------------------------

class GitHub(unittest.TestCase):
    sums = ("39a67ca98b43fe975483591927e242ce345a40aef660a9f2f7ca39186f8c5b1e  artcraft-launcher-0.20.7-linux-x86_64.rpm\n"
            "d420db73ea130e5ef06c5cbc5e7ce664cafccd055face26a8edd1e4a6a1ccc35  artcraft-launcher-0.20.7-linux-x86_64.rpm.asc\n"
            "d70f5bee3dbc967e1a35c0891e2d148da7813d0eb1b197a45a1e56bda14a8471  artcraft-launcher-0.20.7-linux-aarch64.rpm\n"
            "garbage line\n")

    def test_sums_and_asset(self):
        s = apps.parse_sums(self.sums)
        self.assertEqual(len(s), 3)
        spec = apps.get("artcraft").github
        self.assertEqual(apps.pick_asset(sorted(s), spec["asset"]),
                         ("artcraft-launcher-0.20.7-linux-x86_64.rpm", "0.20.7"))

    def test_tag(self):
        self.assertEqual(apps.tag_from_location("https://github.com/storytold/craft-launcher/releases/tag/v0.20.7"),
                         "v0.20.7")
        for bad in ("https://github.com/x/y/releases", "https://github.com/x/y/releases/tag/a;rm"):
            with self.assertRaises(ValueError):
                apps.tag_from_location(bad)

    def test_api_digest(self):
        spec = apps.get("wave").github
        rel = {"tag_name": "v0.14.5", "draft": False, "prerelease": False, "assets": [
            {"name": "waveterm-linux-x86_64-0.14.5.AppImage", "digest": "sha256:" + "1" * 64,
             "browser_download_url": "https://github.com/wavetermdev/waveterm/releases/download/v0.14.5/a"},
            {"name": "waveterm-linux-x86_64-0.14.5.rpm", "size": 126606637,
             "digest": "sha256:fea2046df8deb8c19ade09f22a3e3faa392b000d60c30b8849e2fb18f27a21d0",
             "browser_download_url": "https://github.com/wavetermdev/waveterm/releases/download/v0.14.5/"
                                     "waveterm-linux-x86_64-0.14.5.rpm"}]}
        hit = apps.api_pick(rel, spec["asset"])
        self.assertEqual((hit["version"], hit["sha256"][:8]), ("0.14.5", "fea2046d"))
        no_digest = json.loads(json.dumps(rel))
        no_digest["assets"][1]["digest"] = None
        self.assertIsNone(apps.api_pick(no_digest, spec["asset"]))
        self.assertIsNone(apps.api_pick(dict(rel, prerelease=True), spec["asset"]))
        off_site = json.loads(json.dumps(rel))
        off_site["assets"][1]["browser_download_url"] = "https://evil.example/w.rpm"
        self.assertIsNone(apps.api_pick(off_site, spec["asset"]))


class UserBits(unittest.TestCase):
    def test_favorites(self):
        have = {"org.kde.discover.desktop", "myrlyn-user.desktop", "myrlyn-sudo.desktop", "dev.zed.Zed.desktop",
                "code.desktop", "claude-desktop.desktop", "org.kde.konsole.desktop", "kitty.desktop",
                "org.kde.dolphin.desktop", "vivaldi-stable.desktop"}
        self.assertEqual(apps.favorites_plan(have), [
            "preferred://browser", "org.kde.discover.desktop", "myrlyn-sudo.desktop", "dev.zed.Zed.desktop",
            "code.desktop", "claude-desktop.desktop", "org.kde.konsole.desktop", "org.kde.dolphin.desktop"])
        self.assertIn("kitty.desktop", apps.favorites_plan(have, "kitty"))
        self.assertEqual(apps.favorites_plan(set()), ["preferred://browser"])

    def test_artcraft_ron(self):
        self.assertIn("auto_update:true", apps.seed_artcraft_ron(None))
        self.assertIsNone(apps.seed_artcraft_ron('{"settings": "(auto_update:true,notify:true)"}'))
        self.assertEqual(apps.seed_artcraft_ron('{"settings": "(auto_update:false)"}'),
                         '{"settings": "(auto_update:true)"}')
        self.assertEqual(apps.seed_artcraft_ron('{\n "settings": "(notify:true)",\n}'),
                         '{\n "settings": "(auto_update:true,notify:true)",\n}')


# ---- aiws-privileged argument checks --------------------------------------------------------

class Privileged(unittest.TestCase):
    """Runs the helper's own validator block in bash (the helper itself needs root)."""

    block = re.search(r"# >>> validators.*?\n(.*?)# <<< validators", HELPER.read_text(), re.S).group(1)

    def check(self, call: str) -> bool:
        r = subprocess.run(["bash", "-c", f'AIWS_HOME="$1"; {self.block}\n{call}', "x", str(ROOT)],
                           capture_output=True, text=True)
        return r.returncode == 0

    def test_local_rpm_paths(self):
        ok = ["/var/cache/aiws/apps/waveterm-linux-x86_64-0.14.5.rpm",
              "/var/cache/aiws/apps/artcraft-launcher-0.20.7-linux-x86_64.rpm"]
        bad = ["/var/cache/aiws/apps/../../../etc/x.rpm", "/var/cache/aiws/apps/sub/x.rpm", "/tmp/x.rpm",
               "/var/cache/aiws/apps/x.deb", "/var/cache/aiws/apps/.hidden.rpm", "/var/cache/aiws/apps/a..b.rpm",
               "/var/cache/aiws/apps/x.rpm\n/etc/passwd", "relative.rpm", ""]
        for p in ok:
            self.assertTrue(self.check(f"valid_local_rpm {json.dumps(p)}"), p)
        for p in bad:
            self.assertFalse(self.check(f"valid_local_rpm {json.dumps(p)}"), p)

    def test_other_validators(self):
        self.assertTrue(self.check("valid_sha256 " + "a" * 64))
        self.assertFalse(self.check("valid_sha256 " + "A" * 64))
        self.assertFalse(self.check("valid_sha256 abc"))
        self.assertTrue(self.check("valid_claude_stage /var/cache/aiws/apps/claude-desktop.k3j_x9"))
        self.assertFalse(self.check("valid_claude_stage /var/cache/aiws/apps/claude-desktop.x/../../etc"))
        self.assertFalse(self.check("valid_claude_stage /home/u/claude-desktop.x"))
        self.assertTrue(self.check("valid_flatpak_id app.zen_browser.zen"))
        self.assertFalse(self.check("valid_flatpak_id 'x; rm -rf /'"))
        self.assertFalse(self.check("valid_pkg -rf"))

    def test_repo_table(self):
        for rid in apps.REPO_IDS:
            self.assertTrue(self.check(f"repo_row {rid}"), rid)
        self.assertFalse(self.check("repo_row https://evil.example/repo"))
        ids = set(re.findall(r"^\s{4}([a-z0-9-]+)\)\s+echo ", self.block, re.M))
        self.assertEqual(ids, set(apps.REPO_IDS))
        for line in re.findall(r'echo "([^"]+)"', self.block):
            alias, name, base, key, fpr = line.split("|")
            self.assertTrue(base.startswith("https://") and key.startswith("https://"), line)
            self.assertRegex(fpr, r"^[0-9A-F]{40}$")

    def test_local_rpms(self):
        # GitHub-release RPMs: locked against Tumbleweed's weakremover list; repo apps never
        r = subprocess.run(["bash", "-c", f'AIWS_HOME="$1"; {self.block}\ncatalog_local_rpms', "x", str(ROOT)],
                           capture_output=True, text=True)
        names = set(r.stdout.split())
        self.assertTrue({"waveterm", "artcraft-launcher", "cadcraft", "photocraft"} <= names, names)
        self.assertFalse(names & {"code", "vivaldi-stable", "cursor", "blender", "glibc"}, names)

    def test_catalog_membership(self):
        self.assertTrue(self.check("catalog_has rpm waveterm"))
        self.assertTrue(self.check("catalog_has rpm photocraft"))      # Craft suite option
        self.assertFalse(self.check("catalog_has rpm glibc"))
        self.assertTrue(self.check("catalog_has flatpak app.zen_browser.zen"))
        self.assertFalse(self.check("catalog_has flatpak org.evil.App"))


class Units(unittest.TestCase):
    def test_firstboot_unit(self):
        u = (ROOT / "system/systemd/aiws-apps-firstboot.service").read_text()
        self.assertIn("After=network-online.target", u)
        self.assertIn("Wants=network-online.target", u)
        self.assertIn("ConditionPathExists=!/var/lib/aiws/apps/firstboot-done", u)
        self.assertIn(str(apps.FIRSTBOOT_DONE), u)
        self.assertIn("enable aiws-apps-firstboot.service", (ROOT / "system/presets/90-aiws.preset").read_text())


class RpmImportWaits(unittest.TestCase):
    """aiws-privileged rpm_import: waits while another package job holds rpm's lock (first boot
    once lost VS Code's key to that), fails at once on anything else."""

    def run_import(self, fails_with: str, times: int) -> subprocess.CompletedProcess:
        text = HELPER.read_text()
        fn = re.search(r"^rpm_import\(\) \{.*?^\}", text, re.S | re.M).group(0)
        with tempfile.TemporaryDirectory() as t:
            fake = Path(t) / "rpm"
            fake.write_text(f"""#!/bin/bash
n=$(cat {t}/n 2>/dev/null || echo 0); echo $((n+1)) > {t}/n
if (( n < {times} )); then echo "{fails_with}" >&2; exit 1; fi
exit 0
""")
            fake.chmod(0o755)
            r = subprocess.run(["bash", "-c", fn + "\nrpm_import key.asc; echo rc=$?; cat " + t + "/n"],
                               capture_output=True, text=True,
                               env={"PATH": f"{t}:/usr/bin:/bin", "AIWS_LOCK_POLL": "0"})
        return r

    def test_waits_for_the_lock(self):
        r = self.run_import("error: can't create transaction lock on /usr/lib/sysimage/rpm/.rpm.lock", 2)
        self.assertIn("rc=0", r.stdout)
        self.assertTrue(r.stdout.strip().endswith("3"))       # tried three times

    def test_other_errors_fail_at_once(self):
        r = self.run_import("error: key 1 import failed.", 5)
        self.assertIn("rc=1", r.stdout)
        self.assertTrue(r.stdout.strip().endswith("1"))


if __name__ == "__main__":
    unittest.main()
