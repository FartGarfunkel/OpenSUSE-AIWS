#!/usr/bin/python3
"""Type text / send keys into the try-iso VM through the QEMU monitor.

  vm/vmtype.py text 'some command'     type it (no Enter)
  vm/vmtype.py keys alt-spc ret        send key combos
  vm/vmtype.py hmp 'hostfwd_add tcp:127.0.0.1:2223-:22'
  vm/vmtype.py click 1274 876 [W H]    left-click at screen pixel (screen 1600x900 by default)
"""
import os
import socket
import sys
import time

SOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run-iso", "monitor.sock")
SPECIAL = {" ": "spc", "-": "minus", "=": "equal", "/": "slash", ".": "dot", ",": "comma", ";": "semicolon",
           "'": "apostrophe", "`": "grave_accent", "\\": "backslash", "[": "bracket_left", "]": "bracket_right",
           "\n": "ret", "\t": "tab"}
SHIFTED = {"_": "minus", "+": "equal", "?": "slash", ">": "dot", "<": "comma", ":": "semicolon", '"': "apostrophe",
           "~": "grave_accent", "|": "backslash", "{": "bracket_left", "}": "bracket_right", "!": "1", "@": "2",
           "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0"}


def hmp(cmds):
    s = socket.socket(socket.AF_UNIX)
    s.connect(SOCK)
    time.sleep(0.2)
    s.recv(65536)
    out = b""
    for c in cmds:
        s.sendall((c + "\n").encode())
        time.sleep(0.04)
    time.sleep(0.3)
    s.setblocking(False)
    try:
        out = s.recv(65536)
    except BlockingIOError:
        pass
    s.close()
    return out.decode(errors="replace")


def key_for(ch):
    if ch.isalpha():
        return ("shift-" + ch.lower()) if ch.isupper() else ch
    if ch.isdigit():
        return ch
    if ch in SPECIAL:
        return SPECIAL[ch]
    if ch in SHIFTED:
        return "shift-" + SHIFTED[ch]
    raise SystemExit(f"cannot type {ch!r}")


if __name__ == "__main__":
    mode, args = sys.argv[1], sys.argv[2:]
    if mode == "text":
        hmp([f"sendkey {key_for(c)}" for c in " ".join(args)])
    elif mode == "keys":
        hmp([f"sendkey {k}" for k in args])
    elif mode == "click":
        # usb-tablet is absolute: HMP mouse_move takes 0..0x7fff on both axes
        x, y = int(args[0]), int(args[1])
        w, h = (int(args[2]), int(args[3])) if len(args) >= 4 else (1600, 900)
        ax, ay = x * 0x7FFF // w, y * 0x7FFF // h
        hmp([f"mouse_move {ax} {ay}", "mouse_button 1", "mouse_button 0"])
    elif mode == "hmp":
        print(hmp(args))
