"""AIWS Shell: aiws ai / view / ws / ssh / shell, kitty + fish integration.

Everything is mocked: Ollama is a tiny local HTTP stub, `kitty @` returns
canned JSON, agents are fake scripts. No real kitty, no network, and every
per-user path points into a temp dir (the real ~/.config etc. are never touched).

Run: python3 -m pytest tests/test_aiws_shell.py
     (Textual tests run when python3-textual is importable, else they skip)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from aiws import ai, connections, kitty, paths, picker, settings, shell, view, workspaces  # noqa: E402

try:
    import textual  # noqa: F401
    HAVE_TEXTUAL = True
except ImportError:
    HAVE_TEXTUAL = False


# ---- fixtures -------------------------------------------------------------------------

class OllamaStub(BaseHTTPRequestHandler):
    """/api/version, /api/tags, /api/ps, /api/chat (streaming NDJSON)."""
    reply = ["<think>hmm, let me", " think</think>", "Use ", "`ls -S`", ".\n\n```bash\nls -lS ~\n```\n"]
    installed = ["qwen3:4b", "nomic-embed-text:latest"]
    loaded: list = []
    requests: list = []

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/version":
            return self._json({"version": "0.13.0"})
        if self.path == "/api/tags":
            return self._json({"models": [{"name": n, "size": 2_500_000_000, "details": {}} for n in self.installed]})
        if self.path == "/api/ps":
            return self._json({"models": [{"name": n, "size": 1} for n in self.loaded]})
        self._json({"error": "nope"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        OllamaStub.requests.append((self.path, body))
        if self.path != "/api/chat":
            return self._json({"error": "nope"}, 404)
        if body.get("model") not in self.installed:
            return self._json({"error": f"model '{body.get('model')}' not found"}, 404)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for chunk in self.reply:
            self.wfile.write((json.dumps({"message": {"role": "assistant", "content": chunk}, "done": False}) + "\n").encode())
            self.wfile.flush()
        self.wfile.write((json.dumps({"message": {"role": "assistant", "content": ""}, "done": True}) + "\n").encode())


def kitty_ls_fixture() -> list:
    """Shaped like `kitty @ ls` from kitty 0.43+ (tabs.py list_tabs, window.py as_dict)."""
    def win(wid, cmdline, cwd, *, active=False, at_prompt=True, last="", fg=None, title="fish", vars_=None):
        return {"id": wid, "is_focused": active, "is_active": active, "title": title, "title_overridden": False,
                "pid": 1000 + wid, "cwd": cwd, "cmdline": cmdline, "last_reported_cmdline": last,
                "last_cmd_exit_status": 0, "env": {}, "foreground_processes": fg or [{"pid": 1000 + wid,
                "cmdline": cmdline, "cwd": cwd}], "is_self": False, "at_prompt": at_prompt, "lines": 40,
                "columns": 120, "user_vars": vars_ or {}, "created_at": 0}
    pairs = {"pairs": {"one": 1, "two": {"horizontal": False, "one": 2, "two": 3, "bias": 0.6}, "bias": 0.55},
             "opts": {"split_axis": "auto"}, "class": "Splits", "all_windows": {"active_group_idx": 0}}
    tab1 = {"id": 1, "is_focused": True, "is_active": True, "title": "work", "title_overridden": True,
            "layout": "splits", "layout_state": pairs, "layout_opts": {}, "enabled_layouts": ["splits", "stack"],
            "windows": [
                win(1, ["/usr/bin/fish", "--login"], "/home/u/proj", active=True),
                win(2, ["/usr/bin/fish", "--login"], "/home/u/proj", at_prompt=False, last="htop -d 10"),
                win(3, ["aiws", "ai", "chat", "--from-window", "1"], "/home/u/proj", title="AIWS AI",
                    vars_={"aiws": "ai"}),
                win(9, ["/usr/bin/kitten", "hints", "--type", "path"], "/home/u/proj"),   # overlay over 1
            ],
            "groups": [{"id": 1, "windows": [1, 9]}, {"id": 2, "windows": [2]}, {"id": 3, "windows": [3]}],
            "active_window_history": [2, 3, 1]}
    tab2 = {"id": 2, "is_focused": False, "is_active": False, "title": "srv", "title_overridden": False,
            "layout": "stack", "layout_state": {"class": "Stack", "opts": {}, "all_windows": {}},
            "enabled_layouts": ["splits", "stack"],
            "windows": [win(4, ["/usr/bin/fish", "--login"], "/tmp", at_prompt=False, last="rm -rf build"),
                        win(5, ["/usr/bin/kitten", "ssh", "web1"], "/home/u", title="web1")],
            "groups": [{"id": 4, "windows": [4]}, {"id": 5, "windows": [5]}]}
    desk = {"id": 7, "wm_class": "aiws-desktop-shell", "is_focused": False,
            "tabs": [{"id": 3, "layout": "splits", "windows": [win(6, ["sh", "-c", "aiws banner"], "/home/u")],
                      "groups": [{"id": 6, "windows": [6]}]}]}
    return [{"id": 1, "wm_class": "kitty", "is_focused": True, "is_active": True, "tabs": [tab1, tab2]}, desk]


class Isolated(unittest.TestCase):
    """Every per-user path in a temp dir; settings from the shipped defaults only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        home = self.d / "home"
        home.mkdir()
        self.patches = [
            mock.patch.object(paths, "USER_HOME", home),
            mock.patch.object(paths, "CONFIG", home / ".config" / "aiws"),
            mock.patch.object(paths, "STATE", home / ".local" / "state" / "aiws"),
            mock.patch.object(paths, "SHARE", home / ".local" / "share" / "aiws"),
            mock.patch.object(paths, "USER_SETTINGS", home / ".config" / "aiws" / "settings.json"),
            mock.patch.object(paths, "SYSTEM_SETTINGS", self.d / "no-system-settings.json"),
            mock.patch.object(shell, "CACHE_DIR", home / ".cache" / "aiws"),
            mock.patch.object(shell, "PROMPT_CACHE", home / ".cache" / "aiws" / "prompt"),
            mock.patch.object(ai, "STATE_DIR", self.d / "run" / "aiws"),
            mock.patch.dict(os.environ, {"KITTY_LISTEN_ON": "", "KITTY_WINDOW_ID": ""}),
        ]
        for p in self.patches:
            p.start()
        self.home = home

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()


class WithOllama(Isolated):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), OllamaStub)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, {"OLLAMA_HOST_URL": self.url})
        p.start()
        self.patches.append(p)
        OllamaStub.requests = []


# ---- aiws ai ------------------------------------------------------------------------------

class ThinkFilterTest(unittest.TestCase):
    def test_split_tags(self):
        f = ai.ThinkFilter()
        out = "".join(f.feed(c) for c in ["Hi <thi", "nk>secret", " stuff</th", "ink>\nthere", " <", "b>"])
        self.assertEqual(out, "Hi there <b>")

    def test_no_tags_streams_immediately(self):
        f = ai.ThinkFilter()
        self.assertEqual(f.feed("hello"), "hello")


class ExtractTest(unittest.TestCase):
    def test_first_command(self):
        self.assertEqual(ai.first_command("```fish\nfind ~ -size +1G\n```"), "find ~ -size +1G")
        self.assertEqual(ai.first_command("$ du -sh *"), "du -sh *")
        self.assertEqual(ai.first_command("  \n`ls -la`\n"), "ls -la")

    def test_fix_line(self):
        self.assertEqual(ai.fix_line("Typo.\nFIX: git status\n"), "git status")
        self.assertEqual(ai.fix_line("FIX: none"), "")
        self.assertEqual(ai.fix_line("no marker"), "")


class LocalBackend(WithOllama):
    def test_auto_prefers_local_and_skips_embeddings(self):
        b = ai.resolve(None)
        self.assertEqual((b.kind, b.name), ("local", "qwen3:4b"))

    def test_stream_strips_thinking(self):
        text = "".join(ai.stream_local("qwen3:4b", [{"role": "user", "content": "big files?"}]))
        self.assertNotIn("think", text)
        self.assertIn("ls -lS ~", text)
        path, body = OllamaStub.requests[-1]
        self.assertEqual(path, "/api/chat")
        self.assertTrue(body["stream"])

    def test_unknown_model_error_is_readable(self):
        with self.assertRaises(RuntimeError) as cm:
            list(ai.stream_local("nope:1b", [{"role": "user", "content": "x"}]))
        self.assertIn("not found", str(cm.exception))

    def _args(self, **kw):
        a = mock.Mock(model=None, with_screen=False, last_output=False, file=None, no_stdin=True, verbose=False,
                      command_line=None, status=None, emit_fix=None, from_window=None, rest=[])
        for k, v in kw.items():
            setattr(a, k, v)
        return a

    def test_cmd_prints_one_command(self):
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            ai.cmd_cmd(self._args(), "list files by size")
        self.assertEqual(buf.getvalue().strip(), "ls -lS ~")
        sys_msg = OllamaStub.requests[-1][1]["messages"][0]["content"]
        self.assertIn("ONE", sys_msg)

    def test_fix_uses_last_command_and_emits_fix(self):
        ai.STATE_DIR.mkdir(parents=True)
        (ai.STATE_DIR / f"last-cmd-{os.getppid()}").write_text(
            json.dumps({"cmd": "gti status", "status": 127, "cwd": "/tmp"}))
        out = self.d / "fix.txt"
        with mock.patch.object(OllamaStub, "reply", ["`gti` is a typo.\nFIX: git status\n"]), \
                mock.patch("sys.stdout", io.StringIO()):
            ai.cmd_fix(self._args(emit_fix=str(out)))
        self.assertEqual(out.read_text(), "git status")
        user = OllamaStub.requests[-1][1]["messages"][1]["content"]
        self.assertIn("gti status", user)
        self.assertIn("127", user)

    def test_ask_with_file_and_history(self):
        f = self.d / "notes.md"
        f.write_text("# hello\nworld")
        with mock.patch("sys.stdout", io.StringIO()):
            ai.cmd_ask(self._args(file=[str(f)]), "summarize")
        user = OllamaStub.requests[-1][1]["messages"][1]["content"]
        self.assertIn("world", user)
        hist = (paths.SHARE / "ai" / "history.jsonl").read_text().splitlines()
        self.assertEqual(json.loads(hist[-1])["backend"], "local: qwen3:4b")

    def test_main_parses_flags_after_verb(self):
        a = self._args(rest=["fix", "--status", "2", "--command-line", "make"])
        with mock.patch.object(ai, "cmd_fix", return_value=0) as fx:
            ai.main(a)
        self.assertEqual((fx.call_args[0][0].status, fx.call_args[0][0].command_line), (2, "make"))

    def test_short_flags_in_questions_are_text(self):
        a = self._args(rest=["what", "does", "rm", "-f", "do"])
        with mock.patch.object(ai, "cmd_ask", return_value=0) as ask:
            ai.main(a)
        self.assertEqual(ask.call_args[0][1], "what does rm -f do")




class AgentBackend(Isolated):
    def setUp(self):
        super().setUp()
        self.bin = self.d / "bin"
        self.bin.mkdir()
        fake = self.bin / "claude"
        fake.write_text("#!/bin/sh\n[ \"$1\" = -p ] || { echo 'bad flags' >&2; exit 2; }\n"
                        "echo 'progress noise' >&2\nprintf 'agent says: %s\\n' \"$2\" | head -c 60\n")
        fake.chmod(0o755)
        p = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}",
                                         "OLLAMA_HOST_URL": "http://127.0.0.1:9"})
        p.start()
        self.patches.append(p)

    def test_print_mode_table_covers_catalog_ids(self):
        cat = json.loads((ROOT / "data" / "catalog" / "agents.json").read_text())["agents"]
        ids = {a["id"] for a in cat}
        self.assertTrue(set(ai.PRINT_MODE) <= ids, set(ai.PRINT_MODE) - ids)

    def test_agent_stream(self):
        b = ai.resolve("agent:claude")
        self.assertEqual(b.kind, "agent")
        text = "".join(ai.stream(b, [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}]))
        self.assertTrue(text.startswith("agent says: S"))

    def test_auto_falls_back_to_agent_without_ollama(self):
        settings.set("agents.default", "claude")
        b = ai.resolve(None)
        self.assertEqual((b.kind, b.name), ("agent", "claude"))

    def test_agent_failure_raises_with_stderr(self):
        (self.bin / "claude").write_text("#!/bin/sh\necho 'not logged in' >&2\nexit 3\n")
        with self.assertRaises(RuntimeError) as cm:
            list(ai.stream_agent("claude", [{"role": "user", "content": "x"}]))
        self.assertIn("not logged in", str(cm.exception))

    def test_transcript_multi_turn(self):
        t = ai.transcript([{"role": "system", "content": "S"}, {"role": "user", "content": "a"},
                           {"role": "assistant", "content": "b"}, {"role": "user", "content": "c"}])
        self.assertIn("User: a", t)
        self.assertIn("Assistant: b", t)
        self.assertTrue(t.endswith("User: c"))


# ---- kitty remote control ---------------------------------------------------------------------

class FakeKitty:
    def __init__(self, ls=None, text="out"):
        self.calls = []
        self.ls_data = ls if ls is not None else kitty_ls_fixture()
        self.text = text

    def __call__(self, args, *, input=None, timeout=5):
        self.calls.append(list(args))
        if args[0] == "ls":
            return subprocess.CompletedProcess(args, 0, json.dumps(self.ls_data), "")
        if args[0] == "get-text":
            return subprocess.CompletedProcess(args, 0, self.text, "")
        return subprocess.CompletedProcess(args, 0, "", "")


class KittyMixin:
    def kitty_on(self, fake=None):
        self.fake = fake or FakeKitty()
        for p in (mock.patch.dict(os.environ, {"KITTY_LISTEN_ON": "unix:/run/user/1000/kitty-42",
                                               "KITTY_WINDOW_ID": "1"}),
                  mock.patch.object(kitty, "binary", return_value="/usr/bin/kitty"),
                  mock.patch.object(kitty, "rc", self.fake)):
            p.start()
            self.patches.append(p)


class KittyTest(KittyMixin, Isolated):
    def test_launch_splits_next_to_this_window(self):
        self.kitty_on()
        kitty.launch(["aiws", "view", "--here", "/x"], cwd="/tmp", title="t", var={"aiws": "view"})
        args = self.fake.calls[-1]
        self.assertEqual(args[:3], ["launch", "--type=window", "--location=vsplit"])
        self.assertIn("--self", args)
        self.assertIn("--next-to=id:1", args)
        self.assertEqual(args[args.index("--") + 1:], ["aiws", "view", "--here", "/x"])

    def test_launch_tab(self):
        self.kitty_on()
        kitty.launch(["kitten", "ssh", "h"], location="tab")
        self.assertIn("--type=tab", self.fake.calls[-1])
        self.assertFalse(any(a.startswith("--location") for a in self.fake.calls[-1]))

    def test_get_text_matches_this_window(self):
        self.kitty_on(FakeKitty(text="\x1b[31merror\x1b[0m: boom\n"))
        self.assertEqual(ai.last_output(), "error: boom\n")
        self.assertEqual(self.fake.calls[-1], ["get-text", "--extent=last_non_empty_output", "--match", "id:1"])

    def test_unavailable_outside_kitty(self):
        self.assertFalse(kitty.available())
        self.assertEqual(ai.last_output(), "")

    def test_conf_is_socket_only_in_runtime_dir(self):
        self.assertIn("allow_remote_control socket-only", kitty.CONF)
        self.assertIn("listen_on unix:${XDG_RUNTIME_DIR}/kitty-{kitty_pid}", kitty.CONF)
        for key in ("ctrl+shift+a", "ctrl+shift+y", "ctrl+shift+w", "ctrl+shift+s"):
            self.assertEqual(sum(1 for ln in kitty.CONF.splitlines() if ln.startswith(f"map {key} ")), 1, key)
        self.assertIn("@active-kitty-window-id", kitty.CONF)


# ---- workspaces ------------------------------------------------------------------------------------

class WorkspaceTest(KittyMixin, Isolated):
    def test_session_text_from_ls(self):
        text = workspaces.session_text([kitty_ls_fixture()[0]])
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("# AIWS workspace"))
        self.assertIn("new_tab work", lines)
        self.assertIn("layout splits", lines)
        self.assertIn("enabled_layouts splits,stack", lines)
        sls = [ln for ln in lines if ln.startswith("set_layout_state ")]
        self.assertEqual(json.loads(sls[0][len("set_layout_state "):])["pairs"]["two"]["bias"], 0.6)
        self.assertIn("cd /home/u/proj", lines)
        launches = [ln for ln in lines if ln.startswith("launch ")]
        self.assertEqual(len(launches), 5)        # windows 1-5: the hints overlay (9) is skipped
        self.assertIn("kitty-unserialize-data={\"id\": 1}", launches[0])
        self.assertIn("\"cmd_at_shell_startup\": \"htop -d 10\"", launches[1])
        self.assertTrue(launches[2].endswith("aiws ai chat"))                  # stale --from-window dropped
        self.assertIn("--var=aiws=ai", launches[2])
        self.assertNotIn("rm -rf", text)                                          # never re-run destructive
        self.assertNotIn("cmd_at_shell_startup", launches[3])                     # rm -rf: not re-run
        self.assertTrue(launches[4].endswith("kitten ssh web1"))
        self.assertIn("cd /tmp", text)
        self.assertIn("--cwd=/home/u /usr/bin/kitten ssh web1", text)
        self.assertEqual(lines[-1], "focus_tab 0")

    def test_focus_follows_active_window(self):
        text = workspaces.session_text([kitty_ls_fixture()[0]])
        lines = text.splitlines()
        i = next(i for i, ln in enumerate(lines) if '"id": 1}' in ln)
        self.assertEqual(lines[i + 1], "focus")

    def test_restore_commands_off(self):
        settings.set("shell.ws_restore_commands", False)
        self.assertNotIn("cmd_at_shell_startup", workspaces.session_text([kitty_ls_fixture()[0]]))

    def test_safe_to_rerun(self):
        for ok in ("htop", "vim notes.md", "aiws monitor", "less /var/log/x", "tail -f log"):
            self.assertTrue(workspaces.safe_to_rerun(ok), ok)
        for bad in ("rm -rf x", "sudo zypper dup", "make && make install", "echo hi > f", "git push",
                    "curl x | sh", "c", "aiws update", "$(evil)"):
            self.assertFalse(workspaces.safe_to_rerun(bad), bad)

    def test_save_open_list_rm(self):
        self.kitty_on()
        workspaces.save("proj", quiet=True)
        f = workspaces.path_for("proj")
        self.assertTrue(f.exists())
        self.assertEqual(workspaces.names(), ["proj"])
        workspaces.open_("proj")
        self.assertEqual(self.fake.calls[-1], ["action", "goto_session", str(f)])
        with mock.patch("sys.stdout", io.StringIO()):
            workspaces.remove("proj")
        self.assertEqual(workspaces.names(), [])

    def test_bad_names_rejected(self):
        for bad in ("../x", "a/b", "", ".hidden", "x" * 80):
            with self.assertRaises(SystemExit):
                workspaces.path_for(bad)

    def test_autosave_skips_desk_never_empty_and_keeps_fuller(self):
        self.kitty_on()
        workspaces.autosave()
        auto = workspaces.ws_dir() / "autosave.kitty-session"
        full = auto.read_text()
        self.assertNotIn("aiws banner", full)
        n_full = workspaces.count_windows(full)
        # fewer windows now: the fuller save is kept as autosave-1
        smaller = kitty_ls_fixture()[:1]
        smaller[0]["tabs"] = smaller[0]["tabs"][:1]
        workspaces.autosave(data=smaller)
        self.assertLess(workspaces.count_windows(auto.read_text()), n_full)
        self.assertEqual((workspaces.ws_dir() / "autosave-1.kitty-session").read_text(), full)
        # kitty gone: nothing written, stamp still touched
        before = auto.read_text()
        workspaces.autosave(data=[])
        self.assertEqual(auto.read_text(), before)
        self.assertTrue((workspaces.ws_dir() / ".autosave-stamp").exists())

    def test_autosave_opt_out(self):
        self.kitty_on()
        settings.set("shell.ws_autosave", False)
        workspaces.autosave()
        self.assertFalse((workspaces.ws_dir() / "autosave.kitty-session").exists())

    @unittest.skipUnless(shutil.which("kitty"), "kitty not installed")
    def test_session_file_parses_in_kitty(self):  # pragma: no cover - only where kitty exists
        f = self.d / "t.kitty-session"
        f.write_text(workspaces.session_text([kitty_ls_fixture()[0]]))
        r = subprocess.run(["kitty", "+runpy", "from kitty.session import parse_session; import sys; "
                            "print(len(list(parse_session(open(sys.argv[-1]).read(), None))))", str(f)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)


# ---- view / edit ----------------------------------------------------------------------------------

class ViewTest(KittyMixin, Isolated):
    def test_kinds(self):
        (self.d / "a.md").write_text("# x")
        (self.d / "a.py").write_text("print(1)")
        (self.d / "a.png").write_bytes(b"\x89PNG\r\n")
        (self.d / "doc").write_bytes(b"%PDF-1.7 ...")
        (self.d / "blob").write_bytes(b"\x00\x01\x02")
        k = {n: view.kind(self.d / n) for n in ("a.md", "a.py", "a.png", "doc", "blob")}
        self.assertEqual(k, {"a.md": "markdown", "a.py": "text", "a.png": "image", "doc": "pdf", "blob": "binary"})
        self.assertEqual(view.kind(self.d), "dir")

    def test_view_opens_split_with_absolute_path(self):
        self.kitty_on()
        (self.d / "a.md").write_text("# x")
        with mock.patch("os.getcwd", return_value=str(self.d)):
            view.view(str(self.d / "a.md"))
        args = self.fake.calls[-1]
        self.assertEqual(args[args.index("--") + 1:], ["aiws", "view", "--here", str((self.d / "a.md").resolve())])
        self.assertIn("--location=vsplit", args)

    def test_url_goes_to_browser_unless_term(self):
        with mock.patch.object(view, "open_external", return_value=0) as oe:
            view.view("https://example.org")
        oe.assert_called_once_with("https://example.org")
        self.kitty_on()
        view.view("https://example.org", term=True)
        self.assertIn("--term", self.fake.calls[-1])

    def test_here_without_kitty_renders_inline(self):
        (self.d / "a.py").write_text("x = 1\n")
        with mock.patch.object(view, "show_code", return_value=0) as sc:
            view.view(str(self.d / "a.py"))
        sc.assert_called_once()

    def test_edit_split_uses_editor(self):
        self.kitty_on()
        with mock.patch.dict(os.environ, {"EDITOR": "micro -x", "VISUAL": ""}):
            view.edit(str(self.d / "new.txt"))
        args = self.fake.calls[-1]
        self.assertEqual(args[args.index("--") + 1:], ["micro", "-x", str((self.d / "new.txt").resolve())])

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext missing")
    def test_pdf_text(self):
        # smallest valid PDF with the text "AIWS"
        pdf = (b"%PDF-1.1\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
               b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
               b"4 0 obj<</Length 36>>stream\nBT /F1 24 Tf 20 100 Td (AIWS) Tj ET\nendstream endobj\n"
               b"5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
        (self.d / "t.pdf").write_bytes(pdf)
        with mock.patch.object(view, "_less", return_value=0) as less:
            view.show_pdf(self.d / "t.pdf")
        self.assertIn("AIWS", less.call_args[0][0])


# ---- connections --------------------------------------------------------------------------------

class SshTest(KittyMixin, Isolated):
    def setUp(self):
        super().setUp()
        ssh = self.home / ".ssh"
        (ssh / "conf.d").mkdir(parents=True)
        (ssh / "config").write_text("Host web1 web2\n  User me\nHost *.internal !bad\n  User x\n"
                                    "Include conf.d/*.conf\nHost=db # comment\n")
        (ssh / "conf.d" / "a.conf").write_text("Host nas\n  HostName 10.0.0.2\nHost *\n  ServerAliveInterval 30\n")

    def test_config_hosts_with_include(self):
        self.assertEqual(connections.config_hosts(), ["web1", "web2", "nas", "db"])

    def test_recent_first(self):
        connections.remember("me@lab")
        connections.remember("nas")
        self.assertEqual(connections.hosts()[:3], ["nas", "me@lab", "web1"])

    def test_connect_opens_tab_with_kitten_ssh(self):
        self.kitty_on()
        with mock.patch("shutil.which", side_effect=lambda c: f"/usr/bin/{c}" if c in ("kitten", "kitty") else None):
            connections.connect("web1")
        args = self.fake.calls[-1]
        self.assertIn("--type=tab", args)
        self.assertEqual(args[args.index("--") + 1:], ["/usr/bin/kitten", "ssh", "web1"])

    def test_durable_puts_options_before_host(self):
        with mock.patch.dict(os.environ, {"KITTY_WINDOW_ID": "1"}), \
                mock.patch("shutil.which", side_effect=lambda c: "/usr/bin/kitten" if c == "kitten" else None):
            argv = connections.ssh_argv("web1", durable=True)
        self.assertEqual(argv[:4], ["/usr/bin/kitten", "ssh", "-t", "web1"])
        self.assertIn("tmux new-session -A -s aiws", argv[4])

    def test_rejects_injection(self):
        for bad in ("-oProxyCommand=x", "a b", "h;rm", ""):
            with self.assertRaises(SystemExit):
                connections.connect(bad)


class PickerTest(unittest.TestCase):
    def test_fzf_allow_new_returns_query_when_nothing_matches(self):
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, "me@newhost\n", "")):
            self.assertEqual(picker._fzf(["a"], "› ", True, ""), "me@newhost")
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "we\nweb1\n", "")):
            self.assertEqual(picker._fzf(["web1"], "› ", True, ""), "web1")
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 130, "", "")):
            self.assertIsNone(picker._fzf(["web1"], "› ", True, ""))

    def test_numbered(self):
        with mock.patch("builtins.input", return_value="2"), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(picker._numbered(["a", "b"], "› ", False), "b")


# ---- shell: prompt cache, completions, login shell -------------------------------------------------------

class ShellTest(WithOllama):
    def test_prompt_cache_format(self):
        shell.write_prompt_cache("claude", ["qwen3:4b"])          # the agent's name: off by default
        self.assertEqual(shell.PROMPT_CACHE.read_text(), "\t●\tqwen3:4b\n")
        settings.set("shell.prompt_agent", True)
        shell.write_prompt_cache("claude", ["qwen3:4b"])
        self.assertEqual(shell.PROMPT_CACHE.read_text(), "claude\t●\tqwen3:4b\n")
        settings.set("shell.prompt_agent", False)
        shell.write_prompt_cache("", {})
        self.assertEqual(shell.PROMPT_CACHE.read_text(), "\t\t\n")

    def test_prompt_refresh_reads_ollama_ps(self):
        OllamaStub.loaded = ["qwen3:4b"]
        settings.set("agents.default", "opencode")
        settings.set("shell.prompt_agent", True)
        shell.prompt_refresh()
        settings.set("shell.prompt_agent", False)
        OllamaStub.loaded = []
        self.assertEqual(shell.PROMPT_CACHE.read_text(), "opencode\t●\tqwen3:4b\n")

    def test_completions_cover_every_subcommand(self):
        text = shell.fish_completions()
        parser = shell._capture_parser()
        import argparse
        subs = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        for name in subs.choices:
            self.assertIn(f"-n __fish_use_subcommand -a {name} ", text, name)

    def test_shipped_completions_are_current(self):
        shipped = (ROOT / "data" / "shell" / "completions" / "aiws.fish").read_text()
        self.assertEqual(shipped, shell.fish_completions(),
                         "regenerate: PYTHONPATH=src python3 -m aiws shell completions > data/shell/completions/aiws.fish")

    def test_set_login_shell_uses_helper(self):
        with mock.patch.object(shell, "login_shell", return_value="/bin/bash"), \
                mock.patch.object(shell, "shell_path", return_value="/usr/bin/fish"), \
                mock.patch.object(shell.util, "privileged") as priv, mock.patch("sys.stdout", io.StringIO()):
            shell.set_login_shell("fish")
        self.assertEqual(priv.call_args[0][0], "set-shell")
        self.assertEqual(priv.call_args[0][2], "fish")


@unittest.skipUnless(shutil.which("fish"), "fish not installed")
class FishFiles(unittest.TestCase):
    def test_syntax(self):
        for f in ("aiws.fish", "completions/aiws.fish"):
            r = subprocess.run(["fish", "-n", str(ROOT / "data" / "shell" / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_loads_and_binds(self):
        with tempfile.TemporaryDirectory() as h:
            env = {**os.environ, "HOME": h, "XDG_CONFIG_HOME": f"{h}/.config", "XDG_CACHE_HOME": f"{h}/.cache",
                   "XDG_DATA_HOME": f"{h}/.local/share", "XDG_RUNTIME_DIR": h, "PATH": f"{h}:/usr/bin:/bin"}
            Path(h, "aiws").write_text("#!/bin/sh\nexit 0\n")
            Path(h, "aiws").chmod(0o755)
            Path(h, ".cache/aiws").mkdir(parents=True)
            Path(h, ".cache/aiws/prompt").write_text("claude\t●\tqwen3:4b\n")
            src = str(ROOT / "data" / "shell" / "aiws.fish").replace("'", "\\'")
            script = (f"source '{src}'; bind alt-a; abbr --show; "
                      "echo SEG=(fish_right_prompt | string replace -ra '\\e\\[[0-9;]*m' '')")
            r = subprocess.run(["fish", "--no-config", "-i", "-c", script], capture_output=True, text=True,
                               env=env, timeout=20)
        self.assertIn("__aiws_ask_line", r.stdout)
        self.assertIn("abbr -a -- cx 'aiws agent run claude'", r.stdout)
        self.assertIn("SEG=claude ●", r.stdout)


class BashFile(unittest.TestCase):
    def test_syntax(self):
        r = subprocess.run(["bash", "-n", str(ROOT / "data" / "shell" / "aiws.bash")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


# ---- theme + keys integration ----------------------------------------------------------------------------

class ThemeKeys(Isolated):
    def test_kitty_file_has_shell_block_and_login_shell(self):
        from aiws import theme
        with mock.patch.object(theme, "CFG", self.d / "cfg"), \
                mock.patch.object(shell, "login_shell", return_value="/usr/bin/fish"):
            theme.apply_terminals(theme.palette())
        conf = (self.d / "cfg" / "kitty" / "aiws-geeko.conf").read_text()
        self.assertIn("shell /usr/bin/fish --login", conf)
        self.assertIn("allow_remote_control socket-only", conf)
        self.assertIn("map ctrl+shift+a launch", conf)
        self.assertIn("map alt+enter launch", conf)             # the pane keys are still there

    def test_kitty_keys_opt_out(self):
        from aiws import theme
        settings.set("shell.kitty_keys", False)
        with mock.patch.object(theme, "CFG", self.d / "cfg"):
            theme.apply_terminals(theme.palette())
        self.assertNotIn("allow_remote_control", (self.d / "cfg" / "kitty" / "aiws-geeko.conf").read_text())

    def test_cheat_sheet_lists_aiws_shell_keys(self):
        from aiws import keys
        with mock.patch.object(keys, "_state", return_value={"tiling": False}), \
                mock.patch.object(keys, "aiws_hotkeys", return_value=[]):
            sheet = keys.sheet(200)
        self.assertIn("AIWS Shell", sheet)
        for k in ("Ctrl + Shift + A", "Ctrl + Shift + E", "Ctrl + Shift + W", "Ctrl + Shift + S", "Alt + A"):
            self.assertIn(k, sheet)
        # docs-only rows: never registered as KDE global shortcuts
        with mock.patch.object(keys, "_layout", return_value="us"):
            want = keys.desired(apps={}, tiling=False)
        self.assertFalse(any(v in ("Ctrl+Shift+A", "Alt+A") for vals in want.values() for v in vals))

    def test_console_never_activates_a_second_yakuake(self):
        """org.kde.yakuake is D-Bus activatable: nothing calls it before yakuake owns the name,
        and properties are read as properties (Properties.Get), not as slots."""
        from aiws import keys
        calls, owned, seen = [], iter([False, False, True]), {"owned": False}

        def fake_qdbus(*args, timeout=5):
            calls.append((args, seen["owned"]))
            if args[2] == "org.freedesktop.DBus.NameHasOwner":
                seen["owned"] = next(owned, True)
                return "true" if seen["owned"] else "false"
            return "true" if args[2] == "org.freedesktop.DBus.Properties.Get" else ""

        with mock.patch.object(keys, "console_backend", return_value="yakuake"), \
                mock.patch.object(keys, "_qdbus", side_effect=fake_qdbus), \
                mock.patch.object(keys.subprocess, "call", return_value=1), \
                mock.patch.object(keys.subprocess, "Popen") as popen, \
                mock.patch.object(keys.time, "sleep"):
            self.assertEqual(keys.console(), 0)
        popen.assert_called_once()                          # pgrep found none: started once
        yak = [(a, ok) for a, ok in calls if a[0] == "org.kde.yakuake"]
        self.assertEqual([a[2:] for a, _ in yak],
                         [("org.freedesktop.DBus.Properties.Get", "org.qtproject.Qt.QWidget", "visible")])
        self.assertTrue(all(ok for _, ok in yak))
        src = (Path(keys.__file__)).read_text()
        self.assertNotIn('"org.kde.KWin.VirtualDesktopManager.count"', src)


# ---- Textual: chat panel + directory tree --------------------------------------------------------------------

@unittest.skipUnless(HAVE_TEXTUAL, "python3-textual not installed")
class ChatTui(KittyMixin, WithOllama):
    def test_chat_streams_saves_and_copies(self):
        from aiws.tui import chat
        copied = []

        async def run():
            app = chat.ChatApp()
            with mock.patch.object(chat, "copy_text", side_effect=lambda a, t: copied.append(t) or "test"):
                async with app.run_test(size=(100, 40)) as pilot:
                    await pilot.pause(0.3)
                    app.query_one("#ask").value = "biggest files?"
                    await pilot.press("enter")
                    for _ in range(50):
                        await pilot.pause(0.1)
                        if not app.busy and len(app.messages) >= 2:
                            break
                    await pilot.press("ctrl+y")
                    await pilot.pause(0.1)
                    return app

        app = asyncio.run(run())
        self.assertEqual([m["role"] for m in app.messages], ["user", "assistant"])
        self.assertNotIn("think", app.messages[1]["content"])
        self.assertEqual(copied, ["ls -lS ~"])
        saved = json.loads(chat.chat_file().read_text())
        self.assertEqual(saved["backend"], "local:qwen3:4b")
        self.assertEqual(len(saved["messages"]), 2)

    def test_chat_is_seeded_from_the_origin_window(self):
        from aiws.tui import chat

        self.kitty_on(FakeKitty(text="make: *** [all] Error 2\n"))

        async def run():
            app = chat.ChatApp(from_window="5")
            async with app.run_test(size=(100, 30)) as pilot:
                for _ in range(20):
                    await pilot.pause(0.1)
                    if app.context:
                        break
                return app

        app = asyncio.run(run())
        self.assertIn("Error 2", app.context)
        self.assertIn("window 5", app.context_label)


@unittest.skipUnless(HAVE_TEXTUAL, "python3-textual not installed")
class FilesTui(Isolated):
    def test_enter_opens_file(self):
        from aiws.tui import files
        (self.d / "proj").mkdir()
        (self.d / "proj" / "readme.md").write_text("# hi")
        opened = []

        async def run():
            app = files.FilesApp(str(self.d / "proj"))
            with mock.patch.object(files.FilesApp, "open_file", lambda s, p: opened.append(p)):
                async with app.run_test(size=(80, 20)) as pilot:
                    await pilot.pause(0.3)
                    await pilot.press("down", "enter")
                    await pilot.pause(0.2)

        asyncio.run(run())
        self.assertEqual([p.name for p in opened], ["readme.md"])


if __name__ == "__main__":
    unittest.main()
