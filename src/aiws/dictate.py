"""`aiws dictate`: push-to-talk dictation, fully offline (whisper.cpp).

  aiws dictate            press once: listening (notification); press again: the
                          words are typed where the cursor is   (Meta+Shift+D)
  aiws dictate --cancel   stop listening, type nothing
  aiws dictate --model    download the speech model now (normally on first use)

Audio: PipeWire (pw-record, 16 kHz mono) -> aiws-whisper-cli (package
aiws-whisper-cpp) -> typed through the input daemon AIWS Hands uses (ydotool), or
pasted from the clipboard for text ydotool cannot type. Recordings stop by
themselves after dictation.max_seconds and are deleted after use. Nothing leaves
the machine.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

from . import paths, settings, util

WHISPER = "aiws-whisper-cli"
MODELS = {   # name -> (size, sha256) from huggingface.co/ggerganov/whisper.cpp (Git LFS pointers)
    "base.en": (147964211, "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002"),
    "base": (147951465, "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe"),
    "small.en": (487614201, "c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d"),
}
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-{name}.bin"
NOISE = re.compile(r"\[(BLANK_AUDIO|MUSIC|NOISE|SILENCE|INAUDIBLE)[^\]]*\]|\((music|silence|inaudible)[^)]*\)", re.I)


def _run_dir() -> Path:
    d = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "aiws-dictate"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


PID, WAV, NID = (lambda: _run_dir() / "recorder.pid"), (lambda: _run_dir() / "speech.wav"), (lambda: _run_dir() / "nid")


def model_name() -> str:
    m = str(settings.get("dictation.model", "base.en") or "base.en")
    return m if m in MODELS else "base.en"


def model_path() -> Path:
    return paths.SHARE / "whisper" / f"ggml-{model_name()}.bin"


def ensure_model(quiet: bool = False) -> Path | None:
    p = model_path()
    size, sha = MODELS[model_name()]
    if p.is_file() and p.stat().st_size == size:
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    part = p.with_suffix(".part")
    _notify("Downloading the speech model", f"{model_name()}, {size // 2**20} MB, once. Dictation is ready "
            "when this finishes.", icon="download")
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(MODEL_URL.format(name=model_name()), timeout=60) as r, open(part, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                h.update(b)
                f.write(b)
    except OSError as e:
        part.unlink(missing_ok=True)
        _notify("Speech model download failed", str(e), icon="dialog-error")
        return None
    if h.hexdigest() != sha:
        part.unlink(missing_ok=True)
        _notify("Speech model rejected", "The download did not match its published checksum.", icon="dialog-error")
        return None
    os.replace(part, p)
    _notify("Dictation is ready", "Press Meta+Shift+D, speak, press it again.", icon="audio-input-microphone")
    return p


# ---- notifications (one bubble, replaced as the state changes) ------------------

def _notify(title: str, body: str = "", icon: str = "audio-input-microphone", persistent: bool = False) -> None:
    if not shutil.which("notify-send"):
        return
    try:
        old = NID().read_text().strip()
    except OSError:
        old = ""
    argv = ["notify-send", "-a", "AIWS Dictation", "-i", icon, "-p"]
    if old.isdigit():
        argv += ["-r", old]
    if persistent:
        argv += ["-u", "critical"]
    try:
        out = subprocess.run(argv + [title, body], capture_output=True, text=True, timeout=5).stdout.strip()
        if out.isdigit():
            NID().write_text(out)
    except (OSError, subprocess.SubprocessError):
        pass


def _close_notification() -> None:
    try:
        nid = NID().read_text().strip()
    except OSError:
        return
    if nid.isdigit() and shutil.which("gdbus"):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                        "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.CloseNotification",
                        nid], capture_output=True, timeout=3, check=False)
    NID().unlink(missing_ok=True)


# ---- recording --------------------------------------------------------------------

def recording_pid() -> int | None:
    try:
        pid = int(PID().read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def start() -> int:
    if not shutil.which(WHISPER):
        util.die("dictation needs the aiws-whisper-cpp package (sudo zypper in aiws-whisper-cpp)")
    if not model_path().is_file():
        ensure_model()
        return 0                        # the next press starts listening
    rec = shutil.which("pw-record") or shutil.which("arecord")
    if not rec:
        util.die("no audio recorder: zypper in pipewire-tools")
    WAV().unlink(missing_ok=True)
    limit = str(int(settings.get("dictation.max_seconds", 120) or 120))
    argv = (["pw-record", "--rate", "16000", "--channels", "1", "--format", "s16", str(WAV())]
            if rec.endswith("pw-record") else ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", str(WAV())])
    p = subprocess.Popen(["timeout", "-s", "INT", limit, *argv], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    PID().write_text(str(p.pid))
    _notify("Listening…", "Press Meta+Shift+D again to type what you said.", persistent=True)
    return 0


def _stop_recorder(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGINT)
    except OSError:
        pass
    for _ in range(30):
        try:
            os.kill(pid, 0)
        except OSError:
            break
        time.sleep(0.1)
    PID().unlink(missing_ok=True)


def transcribe(wav: Path) -> str:
    lang = str(settings.get("dictation.language", "auto" if not model_name().endswith(".en") else "en") or "en")
    threads = str(max(1, min(4, os.cpu_count() or 2)))
    r = subprocess.run([WHISPER, "-m", str(model_path()), "-f", str(wav), "-l", lang, "-t", threads, "-nt", "-np"],
                       capture_output=True, text=True, timeout=600)
    text = NOISE.sub("", r.stdout)
    return re.sub(r"\s+", " ", text).strip()


def type_text(text: str) -> str:
    """Type it where the cursor is; returns how ('typed' / 'pasted' / 'clipboard')."""
    from .look import copy_text
    sock = ""
    try:
        from .hands import inputs
        sock = inputs.socket_path()
    except Exception:  # noqa: BLE001 - Hands is optional
        pass
    if sock and shutil.which("ydotool"):
        env = {**os.environ, "YDOTOOL_SOCKET": sock}
        if text.isascii():
            if subprocess.run(["ydotool", "type", "--key-delay", "4", "--", text], env=env,
                              capture_output=True, timeout=120).returncode == 0:
                return "typed"
        elif copy_text(text):
            time.sleep(0.15)       # ctrl+v (29 = ctrl, 47 = v)
            if subprocess.run(["ydotool", "key", "29:1", "47:1", "47:0", "29:0"], env=env,
                              capture_output=True, timeout=10).returncode == 0:
                return "pasted"
    return "clipboard" if copy_text(text) else ""


def stop(cancel: bool = False) -> int:
    pid = recording_pid()
    if pid is None:
        PID().unlink(missing_ok=True)
        return 0
    _stop_recorder(pid)
    wav = WAV()
    if cancel or not wav.exists() or wav.stat().st_size < 16000:      # < 0.5 s of audio
        wav.unlink(missing_ok=True)
        _close_notification()
        return 0
    _notify("Transcribing…", "", icon="view-refresh", persistent=True)
    try:
        text = transcribe(wav)
    finally:
        wav.unlink(missing_ok=True)
    if not text:
        _notify("Nothing heard", "Check the microphone (System Settings > Sound).", icon="audio-input-microphone-muted")
        return 1
    how = type_text(text)
    if how == "clipboard":
        _notify("Copied", f"Paste with Ctrl+V: {text[:150]}", icon="edit-paste")
    elif how:
        _close_notification()
    else:
        _notify("Could not type", text[:200], icon="dialog-warning")
        print(text)
    return 0


def main(argv: list[str]) -> int:
    if "--model" in argv:
        return 0 if ensure_model() else 1
    if "--cancel" in argv:
        return stop(cancel=True)
    if "--stop" in argv:
        return stop()
    if "--start" in argv:
        return start() if recording_pid() is None else 0
    return stop() if recording_pid() is not None else start()
