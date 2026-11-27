# OpenSUSE AIWS

Stock **openSUSE Tumbleweed Plasma 6** turned into a daily-driver AI workstation.

Repository: [github.com/FartGarfunkel/OpenSUSE-AIWS](https://github.com/FartGarfunkel/OpenSUSE-AIWS)

The desktop is real KDE, not a kiosk or overlay. Left pane is Desktop Shell (agent TUI). Center is Strata Monitor + AIWS Core. Right side is three HUD windows (CPU, GPU, memory). Geeko green on a dark Tumbleweed theme.

![Gemma 3n E2B local session in Desktop Shell, Strata Monitor LIVE, AIWS Core, CPU/GPU/MEM HUDs](docs/screenshots/desktop-gemma-session.jpg)

Lab VM screenshots. The published ISO does not ship a personal account — the installer asks for yours.

## What you get

- Plasma 6 Wayland, Breeze-dark, gecko Start icon, stock Tumbleweed apps
- Local models through one CLI: **Grok dashboard** for local weights, official `grok` / `claude` / `augure` for subscriptions
- **Strata** (MIT) for native MoE packs (`.strata`), Ollama for GGUF, LiteRT-LM for Pixel/AICore `.litertlm`
- Passwordless `wheel` / `ai-ops`, snapper before mutating commands
- Userspace healer (`ai-heal.timer`), Btrfs snapshots — no LLM in the kernel
- Catalog of official, uncensored, and abliterated models with `strata download TAG`

## Desktop

| Pane | What it is |
|---|---|
| Desktop Shell | kitty + fish. `strata run` opens the Grok dashboard TUI (`/`, mouse, plugins, skills). |
| Strata Monitor | LIVE/IDLE, Ollama · engine · LiteRT dots, loaded weights, library |
| AIWS Core | RAM budget, PSI, services, last-good snapper snapshot |
| CPU / GPU / MEM | Exact-grid HUDs (`aiws-hud`), same geeko chrome as the mock |

Reset a wrecked shell: `reset-shell` (or `/usr/local/bin/aiws-desktop-shell`).

## Strata CLI

```bash
strata run [MODEL]          # Grok dashboard, local weights
grok | claude | augure      # subscription CLIs (own accounts)
strata download list        # installed + available
strata download TAG         # GGUF, .litertlm, or native .strata
strata stop [MODEL]         # unload from RAM
strata esp on|off           # 480 KB refusal projection on native Qwen3.8-Flash-Next
```

Inside `strata run`: `Ctrl+\` dashboard, `Ctrl+R` resume, `/` commands, `Shift+Tab` mode. Status is `cwd │ model │ bypass │ ctx`.

Local models keep **their own identity**. The CLI supplies tools, skills, and plugins. It does not add extra guardrails on abliterated weights.

### Download list

![strata download list — INSTALLED, NATIVE, LITERT-LM, UNCENSORED](docs/screenshots/desktop-download-list.jpg)

Sections:

1. **INSTALLED** — on this machine (Ollama GGUF, LiteRT, `.strata`)
2. **NATIVE** — Strata engine packs (Hy4, Qwen3.8 Flash-Next, Inkling)
3. **LITERT-LM** — Pixel/AICore names; `strata download gemma-3n-E2B` pulls `.litertlm`
4. **UNCENSORED** — official Dolphin / llama2-uncensored, `huihui_ai` Ollama tags, Hugging Face GGUF, Strata ESP + `.strata` packs
5. **GGUF MoE** / **GGUF** — rest of the Ollama library, two-column grid

![GGUF MoE and dense library grid](docs/screenshots/desktop-catalog-gguf.jpg)

Pull examples:

```bash
strata download gemma-3n-E2B                          # LiteRT, HF token
strata download qwen2.5:1.5b                          # Ollama GGUF
strata download huihui_ai/qwen3.5-abliterated:9b
strata download unbound                               # nokeep Inkling-2-Mini-Unbound v3 GGUF
strata download inkling-2-mini-abliterated            # SC117 SQ-15 .strata + vision
```

### Inkling abliterated (native Strata)

![Native .strata packs: SQ-10 / SQ-15 / SQ-20, vision shard, Kujira CHiPS](docs/screenshots/desktop-inkling-packs.jpg)

These are **`.strata` v1.1 packs**, not GGUF. Attention tensors are transplanted onto official `strata-engine/Inkling-2-Mini-Strata` checkpoints.

| Tag | Pack | Size | Card |
|---|---|---|---|
| `inkling-2-mini-abliterated` | SQ-15 (default) | 13.4 GiB | 16 GB GPU |
| `inkling-2-mini-abliterated-sq10` | SQ-10 | 9.75 GiB | 8–12 GB |
| `inkling-2-mini-abliterated-sq20` | SQ-20 | 18.0 GiB | ≥24 GB |
| `inkling-2-mini-vision` | Vision shard | 0.59 GiB | shared BF16 ViT |
| `inkling-2-mini-chips` | Kujira CHiPS SQ-20 | 18.0 GiB | ≥24 GB |

On an **RX 6950 XT (16 GB) + 46 GiB RAM**, SQ-15 is the coding fit:

```bash
strata download inkling-2-mini-abliterated
strata run inkling-2-mini-sq-15-abliterated
```

The 8 GiB QEMU lab cannot hold these packs. Test them on the 6950 XT box (VFIO guest or a real install). Keep CachyOS as the factory for ISO/USB builds.

FIT GGUF (llama.cpp/Ollama): `strata download inkling-abliterated-gguf`  
Unbound v3 (nokeep, writes code instead of stalling): `strata download unbound`

## Lab VM (this tree)

Host today is **CachyOS**. The guest is Tumbleweed Plasma 6 in QEMU (`vm/aiws.qcow2`, 8 GiB, virtio-vga, SSH `:2222`).

```bash
git clone https://github.com/FartGarfunkel/OpenSUSE-AIWS.git
cd OpenSUSE-AIWS
./scripts/clone-repos.sh          # Strata + kernel trees into vendor/
./scripts/run-vm.sh               # existing qcow2 lab
ssh -i vm/ssh/id_ed25519 -p 2222 root@127.0.0.1
```

The **Install ISO** asks for a username like stock Tumbleweed. The **Live USB** uses the `linux` live user. Lab qcow2 (not published) uses `aiws` / `aiws`. Generate a new SSH key on a real install; private keys are not in git.

noVNC: `http://127.0.0.1:6080/vnc.html?autoconnect=1&resize=scale`

## Install media for other machines

**Ready USB image:** [GitHub Releases](https://github.com/FartGarfunkel/OpenSUSE-AIWS/releases)

```bash
# check
sha256sum -c aiws-0.1.0-live-x86_64.iso.sha256
# write (replace /dev/sdX)
sudo dd if=aiws-0.1.0-live-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

If the ISO was split (GitHub 2 GiB cap): `cat aiws-*.iso.part-* > aiws-0.1.0-live-x86_64.iso`

The **Install** ISO runs stock openSUSE first-boot and **asks for a username**. Wheel / ai-ops is passwordless for system commands. Live USB uses the `linux` session user.

Rebuild and publish from the factory tree:

```bash
./scripts/build-image.sh --iso     # Live hybrid USB ISO
./scripts/build-image.sh --usb     # OEM installer ISO
./scripts/release-iso.sh           # Live ISO → GitHub Release
```

Daily-driver plan: leave CachyOS on the T-FORCE as the factory, install AIWS onto a spare disk, clone this repo there for more work.

## Layout

```
OpenSUSE-AIWS/
  README.md
  docs/                 design, host notes, screenshots
  assets/               wallpaper, gecko Start icon
  cli/                  strata, models catalog, infer, HUD glue
  ui/                   Plasma 6, kitty, HUDs, fish
  kiwi/                 Tumbleweed image description
  scripts/              clone, VM, KIWI, Strata merge
  watchdog/             AIWS Core, healer, cgroup slice
  vendor/               clones (not in git — clone-repos.sh)
```

## Locked design

1. Healer stays **userspace**. No LLM in the kernel.
2. The first user (wheel / ai-ops) is passwordless for system commands; mutating commands snapshot first (snapper). Lock screen can still use a password you set.
3. Speed comes from **Strata**, not from kernel weights. Mixtral and generic GGUF stay on llama.cpp.
4. Local models run as themselves through the Grok dashboard. Subscription CLIs stay `grok` / `claude` / `augure`.

## Docs

- [`docs/PLAN.md`](docs/PLAN.md) — design
- [`docs/HOST.md`](docs/HOST.md) — CachyOS factory host
- [`docs/REPOS.md`](docs/REPOS.md) — what to clone
- [`docs/STRATA-ENGINE.md`](docs/STRATA-ENGINE.md) — engine notes
- [`docs/AI-CORE.md`](docs/AI-CORE.md) — userspace AICore-shaped daemon
