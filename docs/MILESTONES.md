# Milestones

Checkboxes are for humans and agents. Do not mark done unless the command output exists.

## 0. Folder and assets

- [x] `~/Documents/OpenSUSE-AI` created
- [x] Wallpaper `assets/wallpaper.jpg`
- [x] Start icon `assets/start-icon.png`
- [x] Plan, repo map, this checklist
- [x] Tumbleweed lab container `aiws-tw` (python, snapper, kiwi)
- [ ] `./scripts/bootstrap-cachyos.sh` (qemu; needs your sudo)
- [x] Minimal VM qcow2 in `vendor/isos/`
- [x] `./scripts/clone-repos.sh` run (vendor/ populated: kernel, kernel-source, kiwi-descriptions, kiwi-examples, Strata)

## 1. Lab

- [ ] QEMU installed and a Tumbleweed (or KIWI) VM boots
- [ ] VM disk is Btrfs; snapper can `create` / `list`
- [ ] SSH or virtio serial into the VM

## 2. KIWI image

- [ ] `kiwi/` description copied from Tumbleweed JeOS or desktop
- [ ] Package list includes compositor, Kitty, btop, snapper, polkit
- [ ] User + `ai-ops` group + autologin
- [ ] Wallpaper and start icon installed in the image
- [ ] ISO builds
- [ ] ISO boots in QEMU (stock kernel)

## 3. UI

- [ ] Hyprland (or Plasma) session on the ISO
- [ ] Wallpaper is the Grow openSUSE image
- [ ] Left: pinned transparent terminal
- [ ] Right: pinned btop (or equivalent)
- [ ] Start / launcher uses `start-icon.png`

## 4. AI CLI

- [ ] Strata builds and runs in the VM
- [ ] `ai` wrapper on PATH
- [ ] Polkit rule: no password for `ai-ops` on the wrapper only
- [ ] Each mutating `ai` command creates a snapper snapshot first
- [ ] `/var/log/ai-cli/` has the command + result
- [ ] `ai undo` rolls back the last snapshot

## 5. Kernel (after 2)

- [ ] Tumbleweed `config/x86_64/default` copied and named
- [ ] One successful `kernel-default` RPM build
- [ ] RPM installs in the VM; grub still has stock kernel
- [ ] Notes on THP / PREEMPT / GPU in `docs/kernel-notes.md` (create then)

## 6. Watchdog

- [ ] `ai-heal.timer` runs `rpm -Va` (or a subset) on a schedule
- [ ] Broken file → snapshot + notification in the right panel
- [ ] Optional auto-reinstall of the owning RPM
- [ ] No kernel-space model

## v0.1 ship gate

Boot ISO → see wallpaper → terminal left, monitor right → `ai` can install a package with a snapshot → snapper can roll it back. Stock kernel still in grub.
