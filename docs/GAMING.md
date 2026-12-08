# Gaming (aiws-gaming)

OpenSUSE AIWS is ready to play out of the box, the way SteamOS is. Everything below is
on the ISO, so it installs offline from the USB stick.

| What | Notes |
|---|---|
| Steam + Proton | Steam from openSUSE non-oss; Proton (Windows games) comes with Steam: Settings > Compatibility |
| Steam Game Mode | Steam's console interface full screen in gamescope, as on a Steam Deck (Tumbleweed's `gamescope-session-steam`) |
| GameMode | CPU/GPU boost while a game runs: launch option `gamemoderun %command%` |
| MangoHud | FPS overlay: `mangohud %command%` (in Game Mode: Steam's performance overlay) |
| gamescope | upscaling (FSR/NIS), frame limits, HDR |
| Controllers | Steam Input rules (`steam-devices`): Xbox, DualShock/DualSense, Switch Pro, Steam Controller, Steam Deck |
| Graphics | Mesa Vulkan + OpenGL, 64- and 32-bit, for AMD (RADV), Intel (ANV) and NVIDIA (NVK) |
| NTSYNC | faster Windows games under Proton/Wine |
| Heroic, Lutris | GOG, Epic, Amazon; other launchers and installers. Also `protontricks`, `goverlay` |
| Kernel settings | SteamOS's: `vm.max_map_count = 2147483642`, `kernel.split_lock_mitigate = 0` |

## Game Mode

* Start: **Game Mode** in the app menu, Control Center > Gaming, or `aiws game mode`.
  The desktop logs out and Steam starts full screen.
* Back: Steam > **Power > Switch to Desktop**. You land in the desktop Game Mode was
  started from (KDE Plasma or AIWS Hyprland).
* Like SteamOS, the PC starts in Game Mode again after a restart until you switch back.
* With automatic login (the AIWS default) both switches go straight through; with a
  password the login screen comes up with the right session already picked.
* Game Mode needs a GPU with working Vulkan. Without one (a virtual machine, a missing
  driver) `aiws game mode` says so instead of starting a black screen. If Steam or gamescope
  still fail five times in a row, the session switches itself back to the desktop.

How it fits together: `gamescope-session-steam` runs `steam -gamepadui -steamos3`;
Steam's Switch to Desktop calls `steamos-session-select`, which calls AIWS's
`/usr/lib/os-session-select`, which runs `aiws game desktop`: the login manager's next
session is set (`aiws-privileged session-next`, the same path as `aiws session switch`)
and Steam closes.

## NVIDIA

NVIDIA's own driver cannot be put on the ISO. Until it is installed the open drivers run
the card (nouveau + NVK, from the ISO). On the first boot with the internet,
`aiws-gpu-driver.service` installs it the openSUSE way: `openSUSE-repos-Tumbleweed-NVIDIA`,
then the packages from NVIDIA's repository that match the card (`zypper
install-new-recommends --repo repo-non-free`; 32-bit libraries for Steam come along).
Restart once when the notification says so. Updates then come with `aiws update`.

* Turing (GTX 16 / RTX 20) and newer get the open kernel module that openSUSE signs: works
  with Secure Boot, nothing to confirm.
* Older cards need NVIDIA's closed module. With Secure Boot on, that needs a key enrolled
  by hand at boot, so AIWS keeps the open driver and `aiws game` explains it. Turn Secure
  Boot off and run `aiws game driver` to switch.
* Any time: `aiws game driver` (or Control Center > Gaming > Install NVIDIA's driver).
  Log: `/var/log/aiws/gpu-driver.log`.

AMD and Intel need nothing: their drivers are part of the system.

## Commands

```
aiws game            what is ready (GPU, driver, Vulkan, Steam, Game Mode, GameMode, ...)
aiws game mode       Steam Game Mode
aiws game desktop    back to the desktop (what Steam's Switch to Desktop runs)
aiws game driver     NVIDIA: install NVIDIA's driver now
```
