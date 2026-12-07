# Default apps (`aiws apps`)

One managed set of desktop apps. Every app in `data/catalog/apps.json` declares
where it comes from, and updates flow through `aiws update` and zypper.

```bash
aiws apps list            # everything, with ★ selected / ✔ installed
aiws apps status [--json] # selected apps + first-boot state
aiws apps install <id>..  # also adds it to apps.selected
aiws apps remove <id>..
aiws apps update [<id>..] # Claude Desktop + GitHub RPMs (vendor repos update with zypper dup)
```

## Sources

| Source | Apps | Install | Updates |
|---|---|---|---|
| `zypper` | Zed, Blender, Godot, Krita, GIMP, Inkscape, Kdenlive, OBS Studio, Audacity, Tiled, Pixelorama, Discover (+ Flatpak/PackageKit backends, notifier), Flatpak + Flathub, Myrlyn, opi, Gear Lever, YaST Software, Podman, Distrobox, Git LFS | `patterns-aiws` (stores Required, apps Recommended) and the ISO's add-on repo, so the installer puts them on disk **offline** | `zypper dup` |
| `vendor-repo` | Vivaldi, VS Code, Grok Bot, Grok Build | `aiws-privileged repo-add <id>`: fixed table, key downloaded over HTTPS and accepted only if it is the pinned fingerprint; only that key goes into rpm; repo file with `gpgcheck`/`repo_gpgcheck`/`pkg_gpgcheck`. Then `zypper in` | `zypper dup` (signed metadata + signed RPMs) |
| `claude-desktop` | Claude (desktop, beta) | apt's checks done by hand (`src/aiws/debrepo.py`), then unpacked to `/opt/claude-desktop` | `aiws apps update` / `aiws update`: newer version in Packages → reinstall |
| `github-rpm` | ArtCraft Launcher, Wave Terminal | latest release, sha256 checked, `zypper in` of the local RPM | `aiws apps update` compares the release with `rpm -q` |
| `flatpak` | Zen Browser, Alpaca, Blockbench (Flathub, system scope) | `aiws-privileged flatpak-install <catalog id>` | `flatpak update` in `aiws update` |
| `appimage` | LM Studio (optional, per user) | Gear Lever | Gear Lever / the app |

Proprietary apps (Vivaldi, VS Code, Claude, Grok Bot, Grok Build, LM Studio) are
never on the ISO. `aiws-apps-firstboot.service` (After/Wants
`network-online.target`, runs in the background) installs the selected
non-ISO apps from their vendors on the first boot with network. It marks
itself done (`/var/lib/aiws/apps/firstboot-done`) only when everything
succeeded; otherwise it retries on the next boot, and `aiws update` finishes
the pending ones. Progress: `aiws apps status`, `/var/log/aiws-apps.log`. The
logged-in user gets a notification through AIWS Core's event feed.

Settings: `apps.selected` (defaults = catalog `default: true`), `apps.first_boot`,
`apps.auto_update`, `apps.default_browser` (Vivaldi once), `apps.kickoff_favorites`,
`apps.options.artcraft.craft_suite` (off; on = also seed the 18 official Craft apps,
which ArtCraft Launcher then keeps updated), `apps.options.wave.disable_self_update`
(on: sets `"autoupdate:enabled": false` in `~/.config/waveterm/settings.json` once,
only if you haven't set it, so Wave updates through `aiws apps update`).

Removing a store app (Discover, Myrlyn, ...) is refused: `patterns-aiws` requires
them, so zypper would remove the pattern too.

## What was verified, and how

| App | Source of truth | Check |
|---|---|---|
| Vivaldi | `https://repo.vivaldi.com/archive/vivaldi-suse.repo` (Vivaldi's own repo file; their help page says the package sets up this repo) | baseurl `https://repo.vivaldi.com/archive/rpm/x86_64`; key `linux_signing_key.pub` = `8D1FA52AEF58A09D889DD4221256C34716BD9233` ("Vivaldi Package Composer KEY11", **expires 2027-02**); repomd.xml.asc verified; `vivaldi-stable` present |
| VS Code | code.visualstudio.com/docs/setup/linux (openSUSE section) | repo `https://packages.microsoft.com/yumrepos/vscode`, alias `code`; key `microsoft.asc` = `BC528686B50D79E339D3721CEB3E94ADBE1229CF`; repomd.xml.asc verified; package `code` |
| Claude Desktop | docs.anthropic.com/en/docs/claude-code/desktop-linux | key `31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE`. The repo has **no InRelease** (404), so `Release` + `Release.gpg` are used (InRelease too, if it appears). Signature, Packages SHA256 and newest entry (18.35363.2) verified on the real files |
| Grok Bot | grok.com/bot/download → official RPM; docs.grok.com/grok-bot/deployment ("installing the .rpm adds a signed repository") | the RPM's %post writes `baseurl=https://downloads.cursor.com/yumrepo/grok-bot`, `gpgkey=https://downloads.cursor.com/keys/anysphere.asc` (`380FF4BCDC34A4BD92A3565342A1772E62E492D6`, Anysphere). repomd.xml.asc verified; repo RPMs RSA-signed by that key (the direct-download RPM is unsigned, so the repo is used) |
| Grok Build (desktop) | grok.com/product/download → "Linux RPM (x64)" | that RPM is `cursor` (ships `/usr/bin/grok-build`); its %post writes `baseurl=https://downloads.cursor.com/yumrepo` with the same key. repomd.xml.asc verified, RPMs signed |
| ArtCraft Launcher | github.com/storytold/craft-launcher releases | `SHA256SUMS.txt` + detached `.rpm.asc` by `release-signing-key.asc` pinned to `2B76741B414AAD6CD33E631213A005C0B9D7C3ED` (the RPM itself is unsigned). Verified end to end on v0.20.7 |
| Wave Terminal | github.com/wavetermdev/waveterm releases (API) | asset `waveterm-linux-x86_64-<ver>.rpm` + the API's `digest` (sha256). No checksums file, RPM unsigned |
| Zen, Alpaca, Blockbench | Flathub appstream API | verified publishers: zen-browser.app, jeffser.com, blockbench.net |
| LM Studio | `https://lmstudio.ai/download/latest/linux/x64` → installers.lmstudio.ai | **no checksum or signature published**: optional, off by default |

## Claude Desktop on openSUSE (beta, unofficial)

Anthropic supports Debian/Ubuntu only. AIWS does what apt would do:

1. Signed `Release` (pinned key, temporary GNUPGHOME, `Valid-Until` enforced)
2. `Packages` must match the SHA256 + size in Release
3. newest `claude-desktop` (Debian version order); `.deb` must match SHA256 + size
4. `data.tar.*` unpacked with tarfile's `data` filter into `/opt/claude-desktop`
   (absolute `/usr/...` symlinks made relative, unsafe links skipped, setuid
   bits dropped: `chrome-sandbox` isn't needed, since Tumbleweed allows
   unprivileged user namespaces)
5. `/usr/local/bin/claude-desktop` (+ `ccd` when shipped), `.desktop` with fixed
   paths, icons and MIME types under `/usr/local/share`; manifest
   `/var/lib/aiws/apps/claude-desktop.json` for exact removal
6. Depends/Recommends mapped to openSUSE names (`debrepo.DEB_TO_SUSE`) and
   installed with zypper, including Cowork's `qemu-x86`, `qemu-ovmf-x86_64` and
   `virtiofsd`; the user joins `kvm` and `vhost_vsock` loads at boot

Root never trusts the user's staging: `aiws-privileged claude-desktop-install`
copies the staged files to a root-only directory and re-runs every check.
Maintainer scripts are not run (no apt repo, keyring or AppArmor profile is written).
