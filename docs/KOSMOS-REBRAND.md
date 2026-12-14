# Kosmos OS: rebrand plan (draft, December 14, 2026)

Status: **plan only**. Nothing is renamed yet. The owner wants the OS to stop feeling like
"openSUSE with a reskin" and become its own thing, built around the Kosmos engine and the
owner's games (DokuQuest, Project-Kosmos). AIWS Retro is the first piece that already feels
like that.

## Name

**Recommendation: Kosmos OS** as the product name, with **AIWS kept as the name of the
technical layer** (the `aiws` command, packages, services) for now.

- One brand across the engine, the games and the OS: "Made with Kosmos" on the game splash,
  "Kosmos OS" on the boot screen. The planet-and-ring icon already exists
  (`DokuQuest-Space/icon.png`, `splash.png`).
- "AIWS" (AI Workstation) describes what the OS does rather than naming it. It can live on as
  an edition or tagline: *Kosmos OS, the AI workstation*, and as the command people already
  type. Renaming the command later is possible (a `kosmos` alias first, see phase 3).
- "OpenSUSE" leaves the product name. Say "built on openSUSE Tumbleweed" in About and the
  README instead. openSUSE's trademark guidelines limit how other projects may use the name
  in a product name, so dropping it is also the safer choice; check the current guidelines
  before publishing the renamed ISO.
- Alternatives considered: "AIWS Kosmos" / "Kosmos AIWS OS" (two brands in one name, harder to
  say), "Kosmos Workstation" (fine, but longer and narrower than the OS will be).

## Identity

- **Logo:** the ringed planet with its moon, simplified to work at 16 px (tray, start button)
  and as a single-colour line drawing for Retro's phosphor.
- **Palette:** deep space navy (#0a0d1a-ish, the splash background), teal-blue planet
  gradient, the ring's warm gold as the accent. Retro keeps its phosphor tints; its default
  could become a "Kosmos teal" tint next to green, amber and white.
- **Type:** Inter (the splash already uses it) for the modern desktop; Retro keeps the IBM VGA
  font for chrome.
- **Voice:** short, plain, a bit of space flavour ("Welcome back, Commander" is optional; the
  approved WELCOME BACK! login stays).

## What changes, layer by layer

| Where | Today | Kosmos OS |
|---|---|---|
| Boot (Plymouth splash) | openSUSE | Planet on navy, "Kosmos OS" |
| Boot menu (GRUB/systemd-boot title) | openSUSE Tumbleweed | Kosmos OS (Tumbleweed) |
| Login (SDDM) and lock screen | AIWS themes | Same layouts, Kosmos logo and palette; Retro's stays phosphor |
| Plasma splash, wallpapers | `data/branding/wallpaper.png` | Space wallpapers drawn from the engine's look (planets, rings, starfields); a few rendered in Kosmos itself later |
| Start button / launcher icon | `start-icon*.png` | The planet |
| Control Center, welcome tour, About | "OpenSUSE AIWS" (69 files mention it) | "Kosmos OS"; About says "built on openSUSE Tumbleweed" |
| `/etc/os-release` | openSUSE Tumbleweed | Keep `ID=opensuse-tumbleweed` (zypper, YaST and tools rely on it); add `VARIANT="Kosmos OS"` / `VARIANT_ID=kosmos` and a `PRETTY_NAME` override |
| Retro desktop | "AIWS Retro" | "Kosmos Retro" (same session, new name in menus) |
| Installer ISO name, GitHub repo, package repo URL | OpenSUSE-AIWS | Phase 3 only (see risks) |

## Beyond a reskin (the "own thing" part)

Ideas that make it feel like its own OS rather than a theme, roughly in order of payoff:

1. **The engine on the desktop.** A live Kosmos-rendered wallpaper or screensaver (a slowly
   turning planet of the current game world) instead of a picture. Needs the engine to run a
   small headless/low-power mode, and the GPU guard in AIWS Core keeps it safe.
2. **A Kosmos hub.** One place for the engine, the games, their projects and builds, and the
   agents working on them (the desk's role, made around game development).
3. **Sounds:** a short boot/login sound and notification sounds in one family.
4. **Retro as the signature desktop**, with Plasma as the "classic" option.

## Phases

1. **Look and name (safe):** artwork, Plymouth, SDDM/lock/splash, wallpapers, start icon,
   display strings ("Kosmos OS") in the Control Center, welcome tour and About. Packages,
   commands, services and the repo URL stay, so updates keep working on every installed PC.
2. **Make it feel native:** the hub, sounds, the Kosmos Retro tint, the engine-rendered
   wallpaper/screensaver.
3. **Full rename (optional, later):** `kosmos` command (with `aiws` kept as an alias),
   package `Provides/Obsoletes` so `zypper dup` moves installed PCs across, new repo URL with
   the old one redirecting, new GitHub repo name, new ISO name.

## Risks and rules

- Never rename packages, services or the repo URL without the `Provides/Obsoletes` migration:
  installed PCs (including the owner's daily driver) would stop getting updates.
- Keep openSUSE's own packages, repos and IDs untouched; Kosmos OS stays a layer on
  Tumbleweed so `aiws update` / `zypper dup` keep working.
- Publishing (GitHub, the signed repo, a new ISO) only after the owner approves a tested build.
