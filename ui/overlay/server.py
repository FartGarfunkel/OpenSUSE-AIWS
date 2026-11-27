#!/usr/bin/env python3
"""Serve the Geeko overlay HTML and /api/stats on 127.0.0.1:7682."""
from __future__ import annotations

import json
import os
import pwd
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)

_last_cpu = None
_last_io = None
_last_net = None
_last_t = 0.0


def _cpu_snap():
    rows = []
    for line in Path("/proc/stat").read_text().splitlines():
        if not line.startswith("cpu"):
            break
        p = line.split()
        nums = list(map(int, p[1:]))
        user, nice, sys, idle = nums[0], nums[1], nums[2], nums[3]
        iow = nums[4] if len(nums) > 4 else 0
        total = sum(nums)
        rows.append((user + nice, sys, iow, idle, total))
    return rows


def _io_snap():
    r = w = 0
    for line in Path("/proc/diskstats").read_text().splitlines():
        p = line.split()
        if len(p) < 14:
            continue
        name = p[2]
        if name.startswith("loop") or name.startswith("ram"):
            continue
        r += int(p[5]) * 512
        w += int(p[9]) * 512
    return r, w


def _net_snap():
    rx = tx = 0
    for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        if name.strip() == "lo":
            continue
        nums = rest.split()
        rx += int(nums[0])
        tx += int(nums[8])
    return rx, tx


def _fmt_bytes(n):
    n = max(0, n)
    if n > 1e9:
        return f"{n/1e9:.1f} GB/s"
    if n > 1e6:
        return f"{n/1e6:.0f} MB/s"
    if n > 1e3:
        return f"{n/1e3:.0f} KB/s"
    return f"{n:.0f} B/s"


def _fmt_bits(n):
    bps = max(0, n) * 8
    if bps > 1e6:
        return f"{bps/1e6:.1f} Mb/s"
    if bps > 1e3:
        return f"{bps/1e3:.0f} Kb/s"
    return f"{bps:.0f} b/s"


def _mem():
    d = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v, *_ = line.replace(":", " ").split()
        d[k] = int(v) * 1024
    total = d.get("MemTotal", 1)
    avail = d.get("MemAvailable", 0)
    cached = d.get("Cached", 0) + d.get("SReclaimable", 0)
    used = total - avail
    return {
        "used": f"{used/1e9:.1f}G",
        "cached": f"{cached/1e9:.1f}G",
        "free": f"{avail/1e9:.1f}G",
        "used_pct": round(used / total * 100),
        "cached_pct": round(cached / total * 100),
        "total_g": round(total / 1e9, 1),
    }


def _freq():
    p = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    if p.exists():
        return f"{int(p.read_text())/1e6:.2f} GHz"
    return "?"


def _cpu_name():
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()[:42]
    return "CPU"


def _procs():
    rows = []
    names = {0: "root"}
    try:
        names[os.getuid()] = pwd.getpwuid(os.getuid()).pw_name
    except Exception:
        pass
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            st = (d / "stat").read_text().split()
            cmd = (d / "comm").read_text().strip()[:22]
            uid = int((d / "status").read_text().split("Uid:")[1].split()[0])
            ut = int(st[13]) + int(st[14])
            rss = int((d / "statm").read_text().split()[1]) * 4096
            rows.append((ut, d.name, names.get(uid, str(uid)), cmd, rss))
        except Exception:
            continue
    rows.sort(reverse=True)
    out = []
    for ut, pid, user, cmd, rss in rows[:5]:
        mem = f"{rss/1e6:.0f}M" if rss < 1e9 else f"{rss/1e9:.1f}G"
        out.append({"pid": pid, "user": user, "cmd": cmd, "cpu": "—", "gpu": "0.0%", "mem": mem})
    return out


def stats():
    global _last_cpu, _last_io, _last_net, _last_t
    now = time.time()
    cur = _cpu_snap()
    io = _io_snap()
    net = _net_snap()
    cores = []
    total = 0
    if _last_cpu and _last_t:
        dt = max(0.2, now - _last_t)
        for a, b in zip(_last_cpu[1:], cur[1:]):
            dtot = b[4] - a[4] or 1
            usr = max(0, (b[0] - a[0]) / dtot * 100)
            sys = max(0, (b[1] - a[1]) / dtot * 100)
            iow = max(0, (b[2] - a[2]) / dtot * 100)
            sm = min(100, usr + sys + iow)
            cores.append({"usr": round(usr), "sys": round(sys), "io": round(iow), "sum": round(sm)})
            total += sm
        dio_r = (io[0] - _last_io[0]) / dt
        dio_w = (io[1] - _last_io[1]) / dt
        dnet_r = (net[0] - _last_net[0]) / dt
        dnet_t = (net[1] - _last_net[1]) / dt
        io_s = f"R {_fmt_bytes(dio_r)} | W {_fmt_bytes(dio_w)}"
        net_s = f"▼ {_fmt_bits(dnet_r)} ▲ {_fmt_bits(dnet_t)}"
    else:
        cores = [{"usr": 4, "sys": 1, "io": 0, "sum": 5} for _ in range(16)]
        io_s = "R 0 B/s | W 0 B/s"
        net_s = "▼ 0 b/s ▲ 0 b/s"
    while len(cores) < 16:
        cores.append({"usr": 0, "sys": 0, "io": 0, "sum": 0})
    cores = cores[:16]
    avg = total / max(1, len(_last_cpu) - 1) if _last_cpu else 5
    _last_cpu, _last_io, _last_net, _last_t = cur, io, net, now
    load = " ".join(Path("/proc/loadavg").read_text().split()[:3])
    nproc = sum(1 for p in Path("/proc").iterdir() if p.name.isdigit())
    return {
        "cpu_name": _cpu_name(),
        "freq": _freq(),
        "load": load,
        "tasks": nproc,
        "running": Path("/proc/loadavg").read_text().split()[3].split("/")[0],
        "cores": cores,
        "avg": round(avg, 1),
        "mem": _mem(),
        "io": io_s,
        "net": net_s,
        "gpu": {"name": "VirtIO GPU", "util_lbl": "n/a | virtio-gpu"},
        "procs": _procs(),
    }


class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path.startswith("/api/exec"):
            n = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(n).decode("utf-8", "replace")
            try:
                cmd = json.loads(raw).get("cmd", "")
            except Exception:
                cmd = ""
            import subprocess
            try:
                p = subprocess.run(
                    ["bash", "-lc", cmd],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    cwd=os.environ.get("HOME") or "/",
                )
                out = (p.stdout or "") + (p.stderr or "")
                if not out.strip():
                    out = f"(exit {p.returncode})"
            except Exception as e:
                out = str(e)
            body = out.encode("utf-8", "replace")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_GET(self):
        if self.path.startswith("/api/stats"):
            body = json.dumps(stats()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path in ("/", "/index.html"):
            self.path = "/index.html"
        return SimpleHTTPRequestHandler.do_GET(self)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    httpd = ThreadingHTTPServer(("127.0.0.1", 7682), Handler)
    httpd.serve_forever()
