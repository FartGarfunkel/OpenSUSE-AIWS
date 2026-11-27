# OpenSUSE AI Workstation — plan

Date: 2026-11-26. Status: bootstrap. No ISO, no kernel fork, until phase 1 is done on this machine.

## Intent

A personal Tumbleweed-based OS that feels like an AI workstation, not a locked-down desktop:

- You talk to an AI in the terminal; it can change the system.
- The desktop is always: wallpaper, a live terminal on the left, a hardware/AI monitor on the right.
- Local models run fast on this box (Strata fork).
- The system can snapshot, detect broken packages, and roll back without you typing a password every time.

Success for v0.1: a **bootable Tumbleweed ISO in QEMU** with your wallpaper, the two-pane desktop, snapper, passwordless polkit for a dedicated AI user/group, and Strata installed. The kernel is still stock Tumbleweed.

## Why this shape

Google Pixel’s on-device AI Core is a **userspace** integrity helper with a privileged API, not a model looping in the kernel. Copy that split: kernel stays boring and fast; AI watches from systemd.

Strata is MIT-licensed, already talks to Claude Code / Codex / OpenCode via `strata connect`, and vendors a pinned llama.cpp/ggml. Fork that for “faster than LM Studio” instead of inventing a runtime.

openSUSE’s kernel **development** is `SUSE/kernel-source` (configs, spec, patches). `openSUSE/kernel` is the patched tree. Tumbleweed **packages** live in OBS (`openSUSE:Factory`), not GitHub.

## Hard rules

- First bootable image uses the **stock Tumbleweed kernel**. Fork later.
- No AI in kernel space. Watchdog is a systemd user/system service.
- Btrfs + snapper on the root filesystem of the image.
- Snapshot **before** every AI-executed mutating command; keep a command log under `/var/log/ai-cli/`.
- Do not disable polkit globally. Add one rule for `unix-group:ai-ops` / the workstation user.
- Keep 50 GB+ free for kernel trees. Clones go in `vendor/`.
- Default wallpaper and start icon are the files in `assets/`. Do not replace them without asking.

## Pillars → implementation

### 1. Self-healing (userspace)

Inspired by on-device integrity (Pixel AI Core style), **not** a kernel-resident model.

- **Detect:** systemd timer runs `rpm -Va` (and optional hash list of `/usr`, `/boot`).
- **Decide:** small local model or ruleset classifies “safe to auto-fix” vs “snapshot + notify”.
- **Repair:** `snapper rollback` to last known-good, or `zypper in --force` of the broken RPM after a snapshot.
- **Never:** load LLM weights in kernel; never `rm -rf /` from the model without a snapshot that already exists.

Service sketch: `watchdog/ai-heal.service` + `ai-heal.timer` (written in a later phase).

### 2. System-wide CLI

- Strata as the local engine (`strata serve` / `strata connect`).
- A thin wrapper `ai` on PATH: reads the terminal, can run commands as the workstation user with the polkit rule.
- Adapters: local GGUF, OpenAI-compatible HTTP, and the user’s own API keys/subscriptions.
- **Full system access** on this machine only: the wrapper is in group `ai-ops`, polkit allows `org.freedesktop.systemd1` / `pkexec` without a password for that group.
- **Before `exec`:** `snapper create --description "ai $(date -Iseconds) $cmd"` then run, then log stdout/stderr to `/var/log/ai-cli/`.
- Rollback: `snapper rollback <pre-cmd-id>` bound to `ai undo`.

### 3. Workstation UI

Always-on layout (not a hidden panel):

| Region | What |
|---|---|
| Full screen | Wallpaper `assets/wallpaper.jpg` |
| Left ~40% | Permanent transparent terminal (Kitty or Alacritty, opacity ~0.7) |
| Right ~28% | Live monitor: CPU/GPU/RAM/VRAM + AI job (btop or a custom panel) |
| Bottom/corner | Start / launcher using `assets/start-icon.png` |

Compositor: **Hyprland** first (easy reserved regions). KDE Plasma widgets as a fallback if Hyprland is painful on the ISO.

Session: greetd or SDDM auto-login for the single workstation user.

### 4. High-speed local inference

- Vendor clone: `vendor/Strata`.
- Fork in this project later (`vendor/strata-aiws` or a remote).
- Gains: better batching, GPU graphs, MoE routing, hugepage-backed maps — **in userspace**.
- Kernel later: THP, scheduler hints, nvidia/amdgpu flags. That is phase 5, not phase 1.

## Phases

### Phase 0 — this folder (done when bootstrap + clones exist)

- Docs, wallpaper, icon, scripts.
- Host packages: git, kiwi, kernel build deps, QEMU.
- Clone: kernel-source (stable), openSUSE/kernel (depth 1), kiwi-descriptions, Strata.

### Phase 1 — QEMU lab

- `qemu-img` disk, Tumbleweed VM **or** boot a KIWI image.
- Confirm Btrfs + snapper work in the VM.
- Do not customize the kernel yet.

### Phase 2 — Base image (KIWI)

- New description under `kiwi/` based on Tumbleweed JeOS or desktop from `vendor/kiwi-descriptions`.
- Package set: Hyprland or Plasma, Kitty, btop, snapper, polkit, Strata deps, mesa/nvidia open, firmware.
- Installer creates the first user (wheel + ai-ops). Live USB uses `linux`. No baked-in personal account.
- Install wallpaper to `/usr/share/wallpapers/aiws/default.jpg` and icon to `/usr/share/pixmaps/aiws-start.png`.
- Polkit drop-in: passwordless for `ai-ops` on a **narrow** action list (snapper, systemctl --user, pkexec for the `ai` wrapper only).
- Output: ISO + qcow2. Boot in QEMU.

### Phase 3 — UI

- Hyprland config: no gaps hiding the terminal; `workspace` with `workspacebind`; terminal `float` + `pin` + `opacity`; monitor window `pin` on the right.
- Start button / wofi or walker using the gecko icon.
- Persist config in `/etc/xdg/aiws/` so ISO users get it on first boot.

### Phase 4 — AI CLI layer

- Package Strata into the image.
- `ai` wrapper + snapper hook + journald/file log.
- `strata connect` for existing CLIs; local GGUF path documented.
- First demo: `ai "install htop"` → snapshot → zypper → log.

### Phase 5 — Kernel (after the ISO boots)

- Work in `vendor/kernel-source` (spec, config, patches). Use `vendor/kernel` as the code tree if you patch sources.
- Start from Tumbleweed’s `config/x86_64/default`.
- Tune: PREEMPT, THP, `nr_hugepages`, CPU isolation optional, GPU modules.
- Build RPMs with the SUSE workflow (`rpm-build` / OBS `home:` project).
- Install RPMs in the VM; keep stock kernel as fallback in grub.

### Phase 6 — Watchdog

- `ai-heal.timer` hourly: `rpm -Va`, snapper list, disk space.
- On hash mismatch: snapshot (if none today), notify in the right-hand panel, optional auto `zypper in -f`.
- Never auto-rollback without a recorded last-good snapshot id.

## What is not v0.1

- Shipping a custom kernel as the only kernel.
- Training a foundation model.
- Replacing systemd.
- Disabling all authentication on a network-exposed machine.
- Claiming faster inference before the Strata fork has numbers.

## Open builder calls (locked unless you change them)

- Compositor: Hyprland first, Plasma fallback.
- Terminal: Kitty.
- Monitor: btop in a pinned terminal for v0.1; custom panel later.
- Snapshots: snapper on Btrfs root, timeline + pre-ai.
- OBS: optional until we publish RPMs; local `rpmbuild` is enough for kernel experiments.

## References

- https://github.com/openSUSE/kernel
- https://github.com/SUSE/kernel-source
- https://github.com/orgs/openSUSE/repositories
- https://code.opensuse.org/project/kiwi-descriptions
- https://github.com/OSInside/kiwi-descriptions
- https://github.com/Niko1221/Strata
- Wallpaper: Ivan Cukic, Grow openSUSE 12.3 (file in `assets/wallpaper.jpg`)
