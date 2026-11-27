# AIWS Core (Android AICore shape)

Privileged **userspace** system service. Apps request inference; they do not own model weights.
The kernel supplies cgroups, PSI, GPU drivers. No LLM in kernel space.

## What it does

| AICore pillar | AIWS Core |
|---|---|
| Single-instance residency | One Ollama + one `aiws-backend` mux (11434). Clients: grok, claude, augure, strata, Zed |
| Memory watchdog | `aiws-inference.slice` `MemoryMax`, PSI, systemd-oomd, zram. Evict models before Plasma OOMs |
| Hardware orchestration | `performance` governor when available, `aiws-detect-accel`, later sched-ext |
| Self-repair | snapper last-good, restart failed units, `rpm -V` + `zypper in -f` of broken packages |

## Surfaces

- systemd: `aiws-core.service` (always on)
- status API: `http://127.0.0.1:11433/status` (JSON). Browsers get a live HTML board at `/`.
- Desktop Shell: right column is Strata Monitor on top, `aiws-core-monitor` below it.
- CLI: `aiws-core status|monitor|heal|evict`
- slice: `aiws-inference.slice` (ollama, aiws-backend)

## RAM budget

Desktop reserve = max(3.5 GiB, min(8 GiB, 25% of RAM)). The rest is `MemoryMax` on the inference slice.
8 GiB VM ≈ 3.5 GiB desktop + 4.5 GiB models. 46 GiB host ≈ 8 GiB desktop + 38 GiB models.

## Unattended repair (nobody at the keyboard)

Core is a **system** unit (`multi-user.target`). It starts at boot whether login succeeds or not.

Ladder, no prompt:

1. Restart the mux / plasmashell / **SDDM** (covers “stuck on the login screen”).
2. Reinstall missing critical binaries (`plasmashell`, `kwin_wayland`, `sddm`, `systemd`, …).
3. If the graphical stack is still dead **120s after Core starts**, after **3** repair attempts, `snapper rollback` to the last-good snapshot and reboot.

A `just-rolled` stamp blocks a second automatic rollback on the next boot (no reboot loop). Grub still lists older snapshots (`grub2-snapper-plugin`) if Core itself never starts (kernel panic, emergency shell).

Disable auto-reboot revert with `AIWS_CORE_AUTO_ROLLBACK=0` on the service.

## Non-goals

LLM weights in a `.ko`. Replacing grok/claude. Writing BPF schedulers in v1 (schedcp is a later plugin).
