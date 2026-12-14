#
# spec file for package aiws
#
# Copyright (c) 2026 OpenSUSE AIWS contributors
# License: MIT
#
# Build on OBS: home:FartGarfunkel:AIWS (see packaging/README.md)
#

%define pythons python3
%global py %{primary_python}

Name:           aiws
Version:        2.0.0
# the publish script passes a growing number so installed systems see every update
Release:        %{?aiws_release}%{!?aiws_release:0}
Summary:        AI workstation layer for openSUSE Tumbleweed
License:        MIT
URL:            https://github.com/FartGarfunkel/OpenSUSE-AIWS
Source0:        %{name}-%{version}.tar.gz
# Omarchy's release for aiws-omarchy (packaging/omarchy.lock; packaging/omarchy-fetch.sh)
%{!?omarchy_tag:%define omarchy_tag v4.6.0}
Source2:        omarchy-%{omarchy_tag}.tar.gz
Source1:        aiws-rpmlintrc
BuildArch:      noarch
BuildRequires:  desktop-file-utils
BuildRequires:  fdupes
BuildRequires:  python-rpm-macros
BuildRequires:  %{py}-devel
BuildRequires:  systemd-rpm-macros
BuildRequires:  fish
Requires:       %{py}-psutil
# GLib/D-Bus for KDE Connect (aiws phone: texts and RCS chats in Messages)
Requires:       %{py}-gobject
Requires:       curl
# aiws apps: vendor keys and Anthropic's signed apt index are checked with gpg
Requires:       gpg2
Requires:       git-core
Requires:       libzypp
Requires:       polkit
Requires:       sudo
Requires(post): shadow
# fish is the AIWS Shell (default login shell for new users, see %post and firstboot)
Requires:       fish
Recommends:     %{name}-tui
Recommends:     %{name}-control-center
Recommends:     ollama
Recommends:     nodejs-default
Recommends:     npm-default
Recommends:     libnotify-tools
Recommends:     kitty
# aiws look: select a screen area, read its text, ask AI about it
Recommends:     tesseract-ocr
Recommends:     tesseract-ocr-traineddata-eng
# KDE's screenshot tool (aiws look on Plasma); unconditional it pulled Plasma into GNOME installs
Recommends:     (spectacle if plasma6-workspace)
# aiws dictate: offline speech-to-text (AIWS add-on repo) + PipeWire recorder
Recommends:     aiws-whisper-cpp
Recommends:     pipewire-tools
# frosted windows for AIWS Glass (off until Glass is switched on)
# frosted glass for KWin (Plasma); unconditional it pulled KWin, and with it Plasma, into GNOME installs
Recommends:     (kwin6-effect-better-blur-dx if kwin6)
Recommends:     jetbrains-mono-fonts
Recommends:     rsvg-convert
# AIWS Shell: pickers (aiws ssh, aiws ws), aiws view --term for URLs, PDFs as text
Recommends:     fzf
Recommends:     w3m
Recommends:     poppler-tools
# Game Vibes (data/omarchy): its launcher reads JSON with jq
Recommends:     jq
Recommends:     %{name}-omarchy-apps
Recommends:     %{name}-omarchy
Requires:       zram-generator
Requires:       snapper
Requires:       power-profiles-daemon
# vendor RPMs (the Craft suite) name dependencies the Fedora way
Requires:       %{name}-compat-fedora = %{version}
%{?systemd_ordering}

%description
OpenSUSE AIWS adds an AI workstation layer to openSUSE Tumbleweed on any
desktop: one command (aiws) to install, update and launch coding agents
(Claude Code, Codex, OpenCode, Grok, Gemini, Copilot, Qwen, Crush, ...),
shared agent instructions and skills, a local model catalog matched to the
hardware (Ollama, GGUF, Strata), an optional passwordless account mode, and
AI updates that ride along with every zypper transaction.

%package compat-fedora
Summary:        Fedora package names for vendor RPMs installed by AIWS
Provides:       libxkbcommon = 1.0
Requires:       libxkbcommon0
Requires:       libxkbcommon-x11-0
Provides:       vulkan-loader = 1.0
Requires:       libvulkan1
Provides:       libglvnd-egl = 1.0
Requires:       libglvnd

%description compat-fedora
Vendor RPMs built on Fedora (the ArtCraft "Craft" suite, among others) require
packages by Fedora names such as libxkbcommon or vulkan-loader. openSUSE ships
the same libraries as libxkbcommon0 and libvulkan1. This package contains no
files: it only maps those names, so zypper can install such RPMs.

%package tui
Summary:        Terminal monitor and model manager for AIWS
Requires:       %{name} = %{version}
Requires:       %{py}-rich
Requires:       %{py}-textual
# Textual's Markdown (the AI chat's answers) turns on linkify; without it the chat stops
Requires:       %{py}-linkify-it-py

%description tui
Full-screen system + AI monitor (aiws monitor) and local model manager
(aiws models ui) for OpenSUSE AIWS.

%package control-center
Summary:        AIWS Control Center settings app
Requires:       %{name} = %{version}
Requires:       %{py}-pyside6

%description control-center
Graphical settings for OpenSUSE AIWS: agents, local models, live monitor,
updates, passwordless mode, desktop hotkeys.

%package hands
Summary:        AIWS Hands: lets your AI agents see and use the desktop (MCP server)
Requires:       %{name} = %{version}
Requires:       %{py}-mcp
Requires:       %{py}-gobject
Requires:       %{py}-atspi
Requires:       typelib-1_0-Atspi-2_0
Requires:       %{py}-Pillow
Requires:       %{py}-websockets
Requires:       ydotool
Requires:       wl-clipboard
Requires:       tesseract-ocr
Requires:       tesseract-ocr-traineddata-eng
Requires:       glib2-tools
Requires:       libnotify-tools
Requires:       xdg-utils
Requires:       (spectacle if plasma6-workspace)
Requires:       (grim if hyprland)
%{?systemd_ordering}

%description hands
An MCP server (aiws hands serve) that AIWS registers with every installed
agent (Claude Code, OpenCode incl. local Ollama models, Codex, Gemini, Grok,
...). It gives the agent screenshots, OCR, the window list, the accessibility
tree of any app, keyboard/mouse/clipboard, real browser access (DevTools or
WebDriver BiDi) and commands, as root when passwordless mode allows. Always
on: a visible "AI is using your desktop" notice, the Meta+Ctrl+Esc kill
switch (aiws hands stop), an audit log and per-capability switches.

%package hyprland
Summary:        AIWS Hyprland login session (Omarchy's Hyprland desktop for openSUSE)
License:        MIT
Requires:       %{name} = %{version}
# Every package below was checked against Tumbleweed OSS (docs/HYPRLAND.md).
Requires:       hyprland
Recommends:     hyprland-guiutils
Requires:       xdg-desktop-portal-hyprland
Recommends:     xdg-desktop-portal-gtk
Requires:       uwsm
# the Hyprland desktop next to Plasma runs on its own session bus (aiws-desktop2@.service);
# Tumbleweed's default bus is dbus-broker, so the classic daemon's dbus-run-session is not there.
# By package name: the ISO builder collects named requirements (a file path was skipped, and
# the offline installer then left the whole Hyprland desktop out)
Requires:       dbus-1-daemon
Requires:       waybar
Recommends:     mako
Recommends:     libnotify-tools
Recommends:     fuzzel
# lock screen (when a password is set): hyprlock, or swaylock when Tumbleweed's hyprlock
# cannot be installed (it lags behind its libraries now and then); never a hard Requires
Recommends:     hyprlock
Recommends:     swaylock
Recommends:     hypridle
Recommends:     hyprpicker
# title bars with min/max/close on floating windows (default/titlebars.lua)
Recommends:     hyprland-plugin-hyprbars
# terminals shared live between Plasma and Hyprland (aiws session, src/aiws/shared.py)
Requires:       tmux
Recommends:     hyprpolkitagent
Recommends:     swaybg
Recommends:     wl-clipboard
Recommends:     cliphist
Recommends:     grim
Recommends:     slurp
Recommends:     swappy
Recommends:     brightnessctl
Recommends:     playerctl
Recommends:     wireplumber
Requires:       kitty
Recommends:     jetbrains-mono-fonts
Recommends:     nerdfonts-symbolsonly-fonts
Requires:       xdg-utils
Recommends:     xdg-user-dirs
Recommends:     glib2-tools
# Whatever file manager the chosen desktop brought along.
Requires:       (dolphin or nautilus or thunar or pcmanfm-qt or nemo)
Recommends:     pavucontrol
Recommends:     NetworkManager-connection-editor
Recommends:     btop
Suggests:       blueman

%description hyprland
Adds an "AIWS Hyprland" session to the login screen next to the desktop you
installed (Plasma stays the default). It is Omarchy's Hyprland setup (key
bindings, look, window rules, waybar, mako, hyprlock, hypridle) ported to
openSUSE packages and wired into AIWS: agent, console, monitor, models and
Control Center hotkeys, the AIWS Desk on workspace 1, Geeko colours and
wallpaper, and an AIWS waybar module. Configs are copied to ~/.config/hypr/aiws
on first login and never overwritten.

%package omarchy
Summary:        Pieces of Omarchy for AIWS: its shell (bar, menu, dock) and Game Vibes
License:        MIT
Requires:       %{name} = %{version}
# Omarchy's shell runs on Quickshell: Tumbleweed's build of it (rebuilt there with Qt)
Recommends:     noctalia-qs
Recommends:     inotify-tools
# Omarchy plugins (aiws plugins): the AI Usage plugin runs ai-usagebar (upstream's signed
# build, in the AIWS repository); git (aiws requires it) clones them
Recommends:     ai-usagebar
# Game Vibes: a local Node server behind a browser app window
Recommends:     nodejs-default
Recommends:     jq

%description omarchy
Omarchy's own files, unchanged, from the release in packaging/omarchy.lock (MIT,
(c) David Heinemeier Hansson), in /usr/lib/aiws/omarchy: Game Vibes (small games, and a
studio where a coding agent makes one) and Omarchy's shell (bar, menu, dock,
notifications), which the AIWS Hyprland desktop can use instead of Waybar, and which
hosts Omarchy plugins (OmaStats, AI Usage, ...) on the AIWS Retro and Plasma bars
(aiws plugins). AIWS's replacements stand in for the commands that only work on Arch.

%package omarchy-apps
Summary:        Omarchy's own apps for AIWS: Files, Media Viewer, Plain, Omawrite and more
License:        MIT
Requires:       %{name} = %{version}
# Built for openSUSE from omacom/* (packaging/omarchy-apps/specgen.py, vm/build-omarchy-apps.sh)
# and shipped in the AIWS repo. Recommends, so any one of them can be removed.
Recommends:     omarchy-folio
Recommends:     omarchy-omaview
Recommends:     omarchy-plain
Recommends:     omarchy-omawrite
Recommends:     omarchy-signed
Recommends:     omarchy-hype
Recommends:     omarchy-omacalc
Recommends:     omarchy-omacut
Recommends:     omarchy-monologue
Recommends:     omarchy-omasnap
Recommends:     omarchy-screensaver

%description omarchy-apps
The apps Omarchy 4.x ships, built for openSUSE: Files (Folio, the file manager),
Media Viewer (Omaview), Plain (text editor), Omawrite (writing), Signed (sign PDFs),
Hype (Markdown slides), Omacalc, Omacut (video trimming), Monologue (webcam
recording) and Omasnap (screenshots with OCR, on Hyprland). They follow the AIWS
colour theme, and on the AIWS Hyprland desktop they are the default apps, as on
Omarchy; Plasma keeps its own.

%package gaming
Summary:        Gaming for AIWS, SteamOS style: Steam, Game Mode, Proton, GameMode, MangoHud
Requires:       %{name} = %{version}
# Steam (non-oss) brings its 32-bit runtime; Proton comes with Steam
Requires:       steam
Requires:       steam-devices
# Game Mode: Steam's console interface in gamescope, as on SteamOS (ChimeraOS's session)
Requires:       gamescope
Requires:       gamescope-session-steam
Requires:       gamescope-session-steam-generic
Requires:       gamemode
Requires:       gamemoded
Requires(post): shadow
Requires:       mangohud
Requires:       libvulkan1-32bit
# graphics for every GPU, 64- and 32-bit (Steam and most Windows games are 32-bit):
# AMD (RADV), Intel (ANV), NVIDIA (NVK until NVIDIA's own driver is installed,
# aiws-gpu-driver.service). Recommends, so a driver that is not wanted can go.
Recommends:     Mesa-dri-32bit
Recommends:     Mesa-libGL1-32bit
Recommends:     libvulkan_radeon
Recommends:     libvulkan_radeon-32bit
Recommends:     libvulkan_intel
Recommends:     libvulkan_intel-32bit
Recommends:     libvulkan_nouveau
Recommends:     libvulkan_nouveau-32bit
Recommends:     Mesa-vulkan-device-select
Recommends:     Mesa-vulkan-device-select-32bit
Recommends:     vulkan-tools
Recommends:     libgamemode0-32bit
Recommends:     libgamemodeauto0-32bit
Recommends:     mangohud-32bit
Recommends:     gamescope-shaders
# faster Windows games under Proton / Wine (kernel NTSYNC)
Recommends:     ntsync-autoload
Recommends:     ntsync-autoload-udev-rules
# other stores and tools: GOG / Epic / Amazon, Lutris, Proton tricks, overlay settings
Recommends:     heroic-games-launcher
Recommends:     lutris
Recommends:     protontricks
Recommends:     goverlay

%description gaming
Makes OpenSUSE AIWS ready to play, the way SteamOS is: Steam with Proton for
Windows games, Steam Game Mode (Steam's console interface full screen in
gamescope; "Game Mode" in the app menu, Steam > Power > Switch to Desktop to come
back), GameMode, MangoHud, controller support (Steam Input, Steam Deck,
DualSense, Xbox, Switch Pro), 32-bit Vulkan and OpenGL for AMD, Intel and NVIDIA,
NTSYNC, Heroic and Lutris, and SteamOS's kernel settings. On NVIDIA PCs, NVIDIA's
own driver installs on the first boot with the internet (aiws game driver).

%package retro
Summary:        AIWS Retro: an 80s/90s phosphor terminal workstation desktop, built on KDE Plasma
License:        MIT AND GPL-2.0-or-later
Requires:       %{name} = %{version}
# a desktop of its own on Plasma's foundation, like Plasma Mobile and Plasma Bigscreen
Requires:       plasma6-workspace
Requires:       kwin6
# window frames with _ [] X (Aurorae, the themeable KWin decoration)
Requires:       aurorae6
# the terminal font for the whole desktop; the IBM PC fonts for headings and the login
Requires:       ibm-plex-mono-fonts
Requires:       int10h-oldschoolpc-fonts
# sharp, outlined Qt widgets (without it: Breeze in the phosphor colours)
Recommends:     kvantum-qt6
# draws the wallpaper and the boot screen in your phosphor colour
Requires:       rsvg-convert
# the tray stand-in for apps that send picture icons (aiws retro tray)
Requires:       %{py}-dbus-python
# the screensaver's idle watch (the Wayland idle protocol KWin speaks)
Recommends:     hypridle
# the CRT (scanlines, phosphor glow): a KWin effect from the AIWS repo, kept matched to KWin
Recommends:     kwin6-effect-aiws-retro
# the boot screen: Plymouth's two-step plugin, the one openSUSE's own theme uses
Recommends:     plymouth-plugin-two-step

%description retro
Adds "AIWS Retro" to the login screen and the AIWS desktop switcher: an 80s/90s
phosphor terminal workstation, built on KDE Plasma the way Plasma Mobile is. Its
own shell (an APPS text launcher, text task buttons, a 2 x 2 desktops grid,
MEM / OK / clock readouts), its own panel layout, outlined window frames with
_ [] X, the terminal font everywhere, phosphor line icons, square outlined
widgets, in green, amber, white or any colour (aiws retro color). Every Plasma
app, setting and update works the same; your openSUSE Plasma desktop keeps its
own layout and look (switching logs out and straight back in).

%package -n patterns-aiws
Summary:        OpenSUSE AIWS pattern
Provides:       pattern() = aiws
Provides:       pattern-category() = Base%%20Technologies
Provides:       pattern-icon() = aiws
Provides:       pattern-order() = 1010
Provides:       pattern-visible()
# Any desktop chosen in the installer pulls the AI workstation in (and the
# user can still untick it in the software selection).
Supplements:    (patterns-kde-kde_plasma or patterns-kde-kde or patterns-gnome-gnome or patterns-gnome-gnome_basic or patterns-xfce-xfce or patterns-xfce-xfce_basis or patterns-base-basic_desktop or patterns-lxqt-lxqt or patterns-hyprland-hyprland or patterns-sway-sway)
Requires:       %{name}
Requires:       %{name}-control-center
Requires:       %{name}-tui
# The extra "AIWS Hyprland" login session, whatever desktop was chosen.
Recommends:     %{name}-hyprland
# Your phone on the desktop: notifications (reply to RCS chats too), SMS, files, clipboard.
# Plasma installs only: it pulls in Plasma's own libraries (GNOME has GSConnect); the AIWS
# Hyprland desktop next to Plasma uses the same KDE Connect (aiws-hypr starts its tray icon)
Recommends:     (kdeconnect-kde if plasma6-workspace)
# Ready to play, SteamOS style (Steam, Game Mode, Proton, GameMode, MangoHud, drivers)
Recommends:     %{name}-gaming
# AIWS Retro, the 80s/90s workstation desktop (Plasma installs: it is built on Plasma)
Recommends:     (%{name}-retro if plasma6-workspace)
# AI desktop control for every agent (MCP): screen, input, apps, browser
Requires:       %{name}-hands
Recommends:     btop
Recommends:     fastfetch
Requires:       ollama
Requires:       kitty
# Omarchy's keys on Plasma (aiws keys): Hyprland-style auto-tiling + drop-down agent console
Recommends:     (krohnkite if kwin6)
Recommends:     (yakuake if plasma6-workspace)
Recommends:     jetbrains-mono-fonts
Recommends:     rsvg-convert
Recommends:     nodejs-default
Recommends:     npm-default
Recommends:     nvtop
Recommends:     podman
Recommends:     git-lfs
Recommends:     jq
Recommends:     ripgrep
Recommends:     fd
# Default apps from Tumbleweed OSS (data/catalog/apps.json, source zypper). On the
# AIWS ISO, so they install offline. Stores are required; apps are recommended
# (installed by default, removable). Proprietary apps are never listed here: they
# install from their vendors on first boot (aiws-apps-firstboot.service).
Requires:       flatpak
Requires:       flatpak-remote-flathub
Recommends:     myrlyn
Recommends:     opi
Recommends:     gearlever
Requires:       yast2-packager
Requires:       PackageKit-backend-zypp
Requires:       (discover6 if plasma6-workspace)
Requires:       (discover6-backend-flatpak if plasma6-workspace)
Requires:       (discover6-backend-packagekit if plasma6-workspace)
Requires:       (discover6-notifier if plasma6-workspace)
Recommends:     zed
Recommends:     blender
Recommends:     godot
Recommends:     krita
Recommends:     gimp
Recommends:     inkscape
Recommends:     kdenlive
Recommends:     obs-studio
Recommends:     audacity
Recommends:     tiled
Recommends:     pixelorama
Recommends:     distrobox

%description -n patterns-aiws
The AI workstation: AIWS tools, Ollama for local models, monitors and the
command-line tools coding agents rely on.

%package -n agama-products-aiws
Summary:        OpenSUSE AIWS product definition for the Agama installer
Provides:       agama-products
Conflicts:      agama-products-opensuse

%description -n agama-products-aiws
Agama product file that installs stock openSUSE Tumbleweed with the AIWS
pattern on whichever desktop the user chooses.

%prep
%autosetup -p1

%build

%install
install -d %{buildroot}%{_prefix}/lib/aiws
cp -a bin src data system %{buildroot}%{_prefix}/lib/aiws/
find %{buildroot}%{_prefix}/lib/aiws -name '__pycache__' -prune -exec rm -rf {} +
install -d %{buildroot}%{_bindir}
ln -s %{_prefix}/lib/aiws/bin/aiws %{buildroot}%{_bindir}/aiws
# Omarchy's pieces (aiws-omarchy): unpacked from the pinned release, AIWS overrides on top
bash packaging/omarchy-tree.sh %{SOURCE2} %{buildroot}%{_prefix}/lib/aiws/omarchy .
ln -s %{_prefix}/lib/aiws/bin/aiws-omarchy %{buildroot}%{_bindir}/aiws-omarchy
# Omarchy's notification command, which Omarchy's apps call (Omasnap)
ln -s %{_prefix}/lib/aiws/bin/omarchy-notification-send %{buildroot}%{_bindir}/omarchy-notification-send
install -Dm0755 system/libexec/aiws-privileged %{buildroot}%{_libexecdir}/aiws/aiws-privileged
install -Dm0755 system/libexec/aiws-firstboot %{buildroot}%{_libexecdir}/aiws/aiws-firstboot
install -Dm0755 system/libexec/aiws-plugin-slot %{buildroot}%{_libexecdir}/aiws/aiws-plugin-slot
install -Dm0755 system/libexec/aiws-core %{buildroot}%{_libexecdir}/aiws/aiws-core
install -Dm0755 system/libexec/aiws-notifications %{buildroot}%{_libexecdir}/aiws/aiws-notifications
install -Dm0755 system/libexec/aiws-better-blur %{buildroot}%{_libexecdir}/aiws/aiws-better-blur
install -Dm0644 -t %{buildroot}%{_unitdir} system/systemd/aiws-better-blur.service system/systemd/aiws-better-blur-rebuild.service
install -Dm0644 packaging/kwin6-effect-better-blur-dx.spec %{buildroot}%{_prefix}/lib/aiws/packaging/kwin6-effect-better-blur-dx.spec
# AIWS Retro's CRT effect: its source and spec, rebuilt for KWin by aiws-retro-effect
install -Dm0755 system/libexec/aiws-retro-effect %{buildroot}%{_libexecdir}/aiws/aiws-retro-effect
install -Dm0644 -t %{buildroot}%{_unitdir} system/systemd/aiws-retro-effect.service system/systemd/aiws-retro-effect-rebuild.service
install -Dm0644 packaging/kwin6-effect-aiws-retro.spec %{buildroot}%{_prefix}/lib/aiws/packaging/kwin6-effect-aiws-retro.spec
cp -a packaging/kwin-aiws-retro %{buildroot}%{_prefix}/lib/aiws/packaging/
# notification daemon router for every new user (aiws setup adds it for existing ones)
install -Dm0644 data/dbus/org.freedesktop.Notifications.service %{buildroot}%{_sysconfdir}/skel/.local/share/dbus-1/services/org.freedesktop.Notifications.service
install -Dm0644 -t %{buildroot}%{_unitdir} system/systemd/aiws-core.service system/systemd/aiws-core-boot.service system/systemd/aiws-core-boot-ok.service system/systemd/aiws-inference.slice
install -Dm0644 system/systemd/aiws-ydotoold@.service %{buildroot}%{_unitdir}/aiws-ydotoold@.service
install -Dm0644 system/presets/90-aiws.preset %{buildroot}%{_presetdir}/90-aiws.preset
install -Dm0644 system/presets/90-aiws-user.preset %{buildroot}%{_userpresetdir}/90-aiws-user.preset
# every browser gets uBlock Origin, Adblock Plus and Dark Reader (system/browser-policies/README)
install -Dm0644 system/browser-policies/firefox-policies.json %{buildroot}%{_sysconfdir}/firefox/policies/policies.json
install -Dm0644 system/browser-policies/firefox-policies.json %{buildroot}%{_sysconfdir}/zen/policies/policies.json
install -Dm0644 system/browser-policies/firefox-policies.json %{buildroot}%{_localstatedir}/lib/flatpak/extension/org.mozilla.firefox.systemconfig/x86_64/stable/policies/policies.json
install -Dm0644 system/browser-policies/firefox-policies.json %{buildroot}%{_localstatedir}/lib/flatpak/extension/app.zen_browser.zen.systemconfig/x86_64/stable/policies/policies.json
install -Dm0644 system/browser-policies/chromium-aiws-extensions.json %{buildroot}%{_sysconfdir}/chromium/policies/managed/aiws-extensions.json
install -Dm0644 system/browser-policies/chromium-aiws-extensions.json %{buildroot}%{_sysconfdir}/opt/chrome/policies/managed/aiws-extensions.json
install -Dm0644 system/browser-policies/chromium-aiws-extensions.json %{buildroot}%{_sysconfdir}/brave/policies/managed/aiws-extensions.json
install -Dm0644 system/browser-policies/chromium-aiws-extensions.json %{buildroot}%{_sysconfdir}/vivaldi/policies/managed/aiws-extensions.json
install -Dm0644 system/browser-policies/chromium-aiws-extensions.json %{buildroot}%{_sysconfdir}/opt/edge/policies/managed/aiws-extensions.json
install -Dm0644 system/browser-policies/chromium-aiws-extensions.json %{buildroot}%{_localstatedir}/lib/flatpak/extension/org.chromium.Chromium.Policy.system-policies/x86_64/1/policies/managed/aiws-extensions.json
install -Dm0644 system/zram-generator.conf %{buildroot}%{_sysconfdir}/systemd/zram-generator.conf
install -d %{buildroot}%{_datadir}/kwin/scripts
cp -a data/kwin/aiws-desk %{buildroot}%{_datadir}/kwin/scripts/
cp -a data/kwin/aiws-keys %{buildroot}%{_datadir}/kwin/scripts/
cp -a data/kwin/aiws-glass %{buildroot}%{_datadir}/kwin/scripts/
install -d %{buildroot}%{_datadir}/plasma/plasmoids
# ArtCraft folder in the application menu (data/menus)
install -Dm0644 data/menus/aiws-artcraft.menu %{buildroot}%{_sysconfdir}/xdg/menus/applications-merged/aiws-artcraft.menu
install -Dm0644 data/menus/aiws-artcraft.directory %{buildroot}%{_datadir}/desktop-directories/aiws-artcraft.directory
# Dolphin: right-click > Ask AI
install -Dm0644 -t %{buildroot}%{_datadir}/kio/servicemenus data/kio/servicemenus/aiws-ask-ai.desktop data/kio/servicemenus/aiws-ask-ai-image.desktop
cp -a data/plasma/plasmoids/org.opensuse.aiws data/plasma/plasmoids/org.opensuse.aiws.perf data/plasma/plasmoids/org.opensuse.aiws.session data/plasma/plasmoids/org.opensuse.aiws.desktops data/plasma/plasmoids/org.opensuse.aiws.plugin %{buildroot}%{_datadir}/plasma/plasmoids/
install -Dm0644 data/branding/start-icon-256.png %{buildroot}%{_datadir}/icons/hicolor/256x256/apps/aiws-start.png
install -d %{buildroot}%{_datadir}/wallpapers
cp -aL data/wallpapers/AIWS %{buildroot}%{_datadir}/wallpapers/
install -Dm0755 system/zypp/aiws-commit-plugin %{buildroot}%{_prefix}/lib/zypp/plugins/commit/aiws
install -Dm0644 -t %{buildroot}%{_userunitdir} system/systemd/user/*
install -Dm0644 system/systemd/aiws-firstboot.service %{buildroot}%{_unitdir}/aiws-firstboot.service
install -Dm0644 system/systemd/aiws-apps-firstboot.service %{buildroot}%{_unitdir}/aiws-apps-firstboot.service
install -Dm0644 system/systemd/aiws-gpu-driver.service %{buildroot}%{_unitdir}/aiws-gpu-driver.service
# aiws-gaming: Steam's Switch to Desktop, SteamOS's kernel settings, the Game Mode launcher
install -Dm0755 data/gaming/os-session-select %{buildroot}%{_prefix}/lib/os-session-select
install -Dm0644 data/gaming/90-aiws-gaming.conf %{buildroot}%{_prefix}/lib/sysctl.d/90-aiws-gaming.conf
install -Dm0644 data/phone/aiws-messages.desktop %{buildroot}%{_datadir}/applications/aiws-messages.desktop
# Messages starts in the tray at login once paired (aiws phone messages --background exits otherwise)
install -Dm0644 data/phone/aiws-messages-autostart.desktop %{buildroot}%{_sysconfdir}/xdg/autostart/aiws-messages.desktop
install -Dm0644 data/gaming/aiws-game-mode.desktop %{buildroot}%{_datadir}/applications/aiws-game-mode.desktop
install -Dm0644 system/tmpfiles/aiws.conf %{buildroot}%{_tmpfilesdir}/aiws.conf
install -Dm0644 system/polkit/org.opensuse.aiws.policy %{buildroot}%{_datadir}/polkit-1/actions/org.opensuse.aiws.policy
install -Dm0644 system/firstboot.conf %{buildroot}%{_sysconfdir}/aiws/firstboot.conf
install -Dm0644 system/zypp/aiws.repo %{buildroot}%{_sysconfdir}/zypp/repos.d/aiws.repo
install -Dm0644 -t %{buildroot}%{_datadir}/applications data/applications/*.desktop
install -Dm0644 data/autostart/aiws-setup.desktop %{buildroot}%{_sysconfdir}/xdg/autostart/aiws-setup.desktop
install -Dm0644 data/icons/aiws.svg %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/aiws.svg
for n in 16 22 24 32 48 64 128 256 512; do
  install -Dm0644 data/icons/aiws-terminal/$n.png %{buildroot}%{_datadir}/icons/hicolor/${n}x${n}/apps/aiws-terminal.png
done
install -Dm0644 data/shell/aiws.fish %{buildroot}%{_datadir}/fish/vendor_conf.d/aiws.fish
# fish completions, generated from the argparse tree being packaged (never stale)
install -d %{buildroot}%{_datadir}/fish/vendor_completions.d
PYTHONPATH=src AIWS_HOME=. python3 -m aiws shell completions > %{buildroot}%{_datadir}/fish/vendor_completions.d/aiws.fish
install -Dm0644 packaging/agama/aiws.yaml %{buildroot}%{_datadir}/agama/products.d/aiws.yaml
# AIWS Hyprland session (aiws-hyprland), kept out of the main package's tree
install -d %{buildroot}%{_datadir}/aiws/hypr
cp -a data/hypr/default data/hypr/user data/hypr/LICENSE.omarchy data/hypr/hyprland-mimeapps.list %{buildroot}%{_datadir}/aiws/hypr/
install -Dm0755 bin/start-aiws-hyprland %{buildroot}%{_bindir}/start-aiws-hyprland
install -Dm0755 bin/aiws-hypr %{buildroot}%{_bindir}/aiws-hypr
install -Dm0644 data/hypr/session/aiws-hyprland.desktop %{buildroot}%{_datadir}/wayland-sessions/aiws-hyprland.desktop
# AIWS Retro (aiws-retro): its session, shell package and bar widgets
install -Dm0755 bin/startaiws-retro %{buildroot}%{_bindir}/startaiws-retro
install -Dm0644 data/retro/session/aiws-retro.desktop %{buildroot}%{_datadir}/wayland-sessions/aiws-retro.desktop
install -d %{buildroot}%{_datadir}/plasma/shells
cp -a data/retro/shell/org.opensuse.aiws.retro %{buildroot}%{_datadir}/plasma/shells/
cp -a data/plasma/plasmoids/org.opensuse.aiws.retro.apps data/plasma/plasmoids/org.opensuse.aiws.retro.tasks data/plasma/plasmoids/org.opensuse.aiws.retro.status %{buildroot}%{_datadir}/plasma/plasmoids/
install -d %{buildroot}%{_datadir}/plasma/look-and-feel %{buildroot}%{_datadir}/sddm/themes %{buildroot}%{_datadir}/plymouth/themes/aiws-retro
cp -a data/retro/lookandfeel/org.opensuse.aiws.retro.desktop %{buildroot}%{_datadir}/plasma/look-and-feel/
cp -a data/retro/sddm/aiws-retro %{buildroot}%{_datadir}/sddm/themes/
touch %{buildroot}%{_datadir}/sddm/themes/aiws-retro/theme.conf.user
for f in aiws-retro.plymouth watermark.png throbber-0001.png throbber-0002.png entry.png bullet.png lock.png keymap-render.png capslock.png keyboard.png; do
  touch %{buildroot}%{_datadir}/plymouth/themes/aiws-retro/$f
done
# (main package) every Plasma-based login puts that desktop's look in place: AIWS Retro's, or
# Plasma's own back. In aiws, so removing aiws-retro can never leave Plasma in the retro look
install -Dm0644 data/retro/env/aiws-desktop.sh %{buildroot}%{_sysconfdir}/xdg/plasma-workspace/env/aiws-desktop.sh
# the Hyprland desktop next to Plasma (aiws session switch): its own VT, instant switching
install -Dm0644 system/systemd/aiws-desktop2@.service %{buildroot}%{_unitdir}/aiws-desktop2@.service
# the two desktops' document portals hand the shared mount back and forth: a clean exit (21)
install -Dm0644 system/systemd/user-dropins/xdg-document-portal.service.d/50-aiws.conf %{buildroot}%{_userunitdir}/xdg-document-portal.service.d/50-aiws.conf
install -Dm0644 system/systemd/user-dropins/session.slice.d/50-aiws-desktop.conf %{buildroot}%{_userunitdir}/session.slice.d/50-aiws-desktop.conf
install -Dm0755 system/libexec/aiws-hyprbars %{buildroot}%{_libexecdir}/aiws/aiws-hyprbars
install -Dm0644 -t %{buildroot}%{_unitdir} system/systemd/aiws-hyprbars.service system/systemd/aiws-hyprbars-rebuild.service
install -d %{buildroot}%{_libdir}/aiws/hyprland-plugins
install -Dm0644 system/polkit/45-aiws-session.rules %{buildroot}%{_datadir}/polkit-1/rules.d/45-aiws-session.rules
install -Dm0644 data/hypr/session/start_aiws_hyprland.sh %{buildroot}%{_datadir}/uwsm/plugins/start_aiws_hyprland.sh
rm -rf %{buildroot}%{_prefix}/lib/aiws/data/hypr %{buildroot}%{_prefix}/lib/aiws/bin/aiws-hypr \
  %{buildroot}%{_prefix}/lib/aiws/bin/start-aiws-hyprland %{buildroot}%{_prefix}/lib/aiws/bin/startaiws-retro \
  %{buildroot}%{_prefix}/lib/aiws/data/retro/shell %{buildroot}%{_prefix}/lib/aiws/data/retro/session \
  %{buildroot}%{_prefix}/lib/aiws/data/retro/sddm %{buildroot}%{_prefix}/lib/aiws/data/retro/lookandfeel
python3 -m compileall -q -d %{_prefix}/lib/aiws/src %{buildroot}%{_prefix}/lib/aiws/src
%fdupes %{buildroot}%{_prefix}/lib/aiws

%check
PYTHONPATH=src AIWS_HOME=. python3 -m aiws --version
PYTHONPATH=src AIWS_HOME=. python3 -m aiws apps validate
bash -n bin/aiws-hypr
fish -n data/shell/aiws.fish
fish -n %{buildroot}%{_datadir}/fish/vendor_completions.d/aiws.fish
bash -n bin/start-aiws-hyprland
sh -n bin/startaiws-retro
sh -n data/retro/env/aiws-desktop.sh
python3 -c 'import json, sys; json.load(open(sys.argv[1]))' data/hypr/user/waybar/config.jsonc

%pre
getent group aiws-nopass >/dev/null || groupadd -r aiws-nopass
getent group aiws-admin >/dev/null || groupadd -r aiws-admin
%service_add_pre aiws-better-blur.service aiws-retro-effect.service aiws-firstboot.service aiws-apps-firstboot.service aiws-gpu-driver.service aiws-core.service aiws-core-boot.service aiws-core-boot-ok.service

%post
# trust the AIWS build key (it signs the AIWS update repository) without asking
if [ -f %{_prefix}/lib/aiws/data/keys/aiws-build.asc ] && ! rpm -q gpg-pubkey-d07653ba >/dev/null 2>&1; then
  rpm --import %{_prefix}/lib/aiws/data/keys/aiws-build.asc || :
fi
%tmpfiles_create %{_tmpfilesdir}/aiws.conf
%service_add_post aiws-better-blur.service aiws-retro-effect.service aiws-firstboot.service aiws-apps-firstboot.service aiws-gpu-driver.service aiws-core.service aiws-core-boot.service aiws-core-boot-ok.service
%systemd_user_post aiws-agents-update.timer aiws-retro-icons.path aiws-retro-screensaver.service aiws-retro-tray.service aiws-desk-logout.service aiws-update-check.timer aiws-core-notify.service aiws-wallet.service aiws-phone.service
# bash hook for interactive shells (fish uses vendor_conf.d)
if ! grep -q '^# >>> aiws >>>$' %{_sysconfdir}/bash.bashrc.local 2>/dev/null; then
  printf '# >>> aiws >>>\n[ -r %{_prefix}/lib/aiws/data/shell/aiws.bash ] && . %{_prefix}/lib/aiws/data/shell/aiws.bash\n# <<< aiws <<<\n' \
    >> %{_sysconfdir}/bash.bashrc.local
fi
# AIWS Shell: new accounts get fish (first install only; firstboot moves the installer's users)
if [ "$1" = 1 ] && [ -x %{_bindir}/fish ]; then
  useradd -D -s %{_bindir}/fish >/dev/null 2>&1 || :
fi

%triggerin -- kdeconnect-kde
# KDE Connect only finds the phone through its ports; openSUSE's firewall blocks them
%{_libexecdir}/aiws/aiws-privileged kdeconnect-firewall >/dev/null 2>&1 || :

%preun
%service_del_preun aiws-better-blur.service aiws-retro-effect.service aiws-firstboot.service aiws-apps-firstboot.service aiws-gpu-driver.service aiws-core.service aiws-core-boot.service aiws-core-boot-ok.service
%systemd_user_preun aiws-agents-update.timer aiws-retro-icons.path aiws-retro-screensaver.service aiws-retro-tray.service aiws-desk-logout.service aiws-update-check.timer aiws-core-notify.service aiws-wallet.service aiws-phone.service

%postun
%service_del_postun_without_restart aiws-firstboot.service aiws-apps-firstboot.service aiws-gpu-driver.service aiws-core-boot.service aiws-core-boot-ok.service
%service_del_postun aiws-core.service
if [ "$1" = 0 ]; then
  sed -i '/^# >>> aiws >>>$/,/^# <<< aiws <<<$/d' %{_sysconfdir}/bash.bashrc.local 2>/dev/null || :
  rm -f %{_sysconfdir}/sudoers.d/50-aiws-nopass %{_sysconfdir}/polkit-1/rules.d/40-aiws-nopass.rules
  if useradd -D 2>/dev/null | grep -qx 'SHELL=%{_bindir}/fish'; then
    useradd -D -s /bin/bash >/dev/null 2>&1 || :
  fi
fi

%pre hands
%service_add_pre aiws-ydotoold@.service

%post hands
%service_add_post aiws-ydotoold@.service

%preun hands
%service_del_preun aiws-ydotoold@.service
if [ "$1" = 0 ]; then
  systemctl disable --now 'aiws-ydotoold@*.service' >/dev/null 2>&1 || :
fi

%postun hands
# a template: the stock restart-marking cannot address it ("missing the instance name"),
# so restart the running per-user instances directly on upgrade
%service_del_postun_without_restart aiws-ydotoold@.service
if [ "$1" -ge 1 ] && [ -d /run/systemd/system ]; then
  systemctl daemon-reload >/dev/null 2>&1 || :
  systemctl try-restart 'aiws-ydotoold@*.service' >/dev/null 2>&1 || :
fi

%files
%license LICENSE
%doc README.md
%{_bindir}/aiws
%{_bindir}/omarchy-notification-send
%dir %{_prefix}/lib/aiws
%{_prefix}/lib/aiws/bin
%{_prefix}/lib/aiws/data
%{_prefix}/lib/aiws/system
%dir %{_prefix}/lib/aiws/src
%dir %{_prefix}/lib/aiws/src/aiws
%{_prefix}/lib/aiws/src/aiws/*.py
%{_prefix}/lib/aiws/src/aiws/__pycache__
%{_libexecdir}/aiws
%dir %{_sysconfdir}/skel/.local
%dir %{_sysconfdir}/skel/.local/share
%dir %{_sysconfdir}/skel/.local/share/dbus-1
%dir %{_sysconfdir}/skel/.local/share/dbus-1/services
%config(noreplace) %{_sysconfdir}/skel/.local/share/dbus-1/services/org.freedesktop.Notifications.service
%dir %{_prefix}/lib/zypp/plugins
%dir %{_prefix}/lib/zypp/plugins/commit
%{_prefix}/lib/zypp/plugins/commit/aiws
%{_userunitdir}/aiws-*
%dir %{_userunitdir}/session.slice.d
%{_userunitdir}/session.slice.d/50-aiws-desktop.conf
%{_unitdir}/aiws-firstboot.service
%{_unitdir}/aiws-apps-firstboot.service
%{_unitdir}/aiws-gpu-driver.service
%{_tmpfilesdir}/aiws.conf
%{_unitdir}/aiws-core*.service
%{_unitdir}/aiws-inference.slice
%{_unitdir}/aiws-better-blur.service
%{_unitdir}/aiws-better-blur-rebuild.service
%{_unitdir}/aiws-retro-effect.service
%{_unitdir}/aiws-retro-effect-rebuild.service
%dir %{_prefix}/lib/aiws/packaging
%{_prefix}/lib/aiws/packaging/kwin6-effect-better-blur-dx.spec
%{_prefix}/lib/aiws/packaging/kwin6-effect-aiws-retro.spec
%{_prefix}/lib/aiws/packaging/kwin-aiws-retro
%{_presetdir}/90-aiws.preset
%{_userpresetdir}/90-aiws-user.preset
# browsers: ad blockers and Dark Reader
%dir %{_sysconfdir}/firefox/policies
%config(noreplace) %{_sysconfdir}/firefox/policies/policies.json
%dir %{_sysconfdir}/zen/policies
%config(noreplace) %{_sysconfdir}/zen/policies/policies.json
%dir %{_localstatedir}/lib/flatpak/extension/org.mozilla.firefox.systemconfig/x86_64/stable/policies
%config(noreplace) %{_localstatedir}/lib/flatpak/extension/org.mozilla.firefox.systemconfig/x86_64/stable/policies/policies.json
%dir %{_localstatedir}/lib/flatpak/extension/app.zen_browser.zen.systemconfig/x86_64/stable/policies
%config(noreplace) %{_localstatedir}/lib/flatpak/extension/app.zen_browser.zen.systemconfig/x86_64/stable/policies/policies.json
%dir %{_sysconfdir}/chromium/policies/managed
%config(noreplace) %{_sysconfdir}/chromium/policies/managed/aiws-extensions.json
%dir %{_sysconfdir}/opt/chrome/policies/managed
%config(noreplace) %{_sysconfdir}/opt/chrome/policies/managed/aiws-extensions.json
%dir %{_sysconfdir}/brave/policies/managed
%config(noreplace) %{_sysconfdir}/brave/policies/managed/aiws-extensions.json
%dir %{_sysconfdir}/vivaldi/policies/managed
%config(noreplace) %{_sysconfdir}/vivaldi/policies/managed/aiws-extensions.json
%dir %{_sysconfdir}/opt/edge/policies/managed
%config(noreplace) %{_sysconfdir}/opt/edge/policies/managed/aiws-extensions.json
%dir %{_localstatedir}/lib/flatpak/extension/org.chromium.Chromium.Policy.system-policies/x86_64/1/policies/managed
%config(noreplace) %{_localstatedir}/lib/flatpak/extension/org.chromium.Chromium.Policy.system-policies/x86_64/1/policies/managed/aiws-extensions.json
%config(noreplace) %{_sysconfdir}/systemd/zram-generator.conf
%dir %{_datadir}/kwin
%dir %{_datadir}/kwin/scripts
%{_datadir}/kwin/scripts/aiws-desk
%{_datadir}/kwin/scripts/aiws-keys
%{_datadir}/kwin/scripts/aiws-glass
%dir %{_datadir}/plasma
%dir %{_datadir}/plasma/plasmoids
%{_datadir}/plasma/plasmoids/org.opensuse.aiws
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.perf
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.session
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.desktops
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.plugin
%dir %{_sysconfdir}/xdg/menus
%dir %{_sysconfdir}/xdg/menus/applications-merged
%config(noreplace) %{_sysconfdir}/xdg/menus/applications-merged/aiws-artcraft.menu
%dir %{_datadir}/desktop-directories
%{_datadir}/desktop-directories/aiws-artcraft.directory
%dir %{_datadir}/kio
%dir %{_datadir}/kio/servicemenus
%{_datadir}/kio/servicemenus/aiws-ask-ai.desktop
%{_datadir}/kio/servicemenus/aiws-ask-ai-image.desktop
%{_datadir}/icons/hicolor/256x256/apps/aiws-start.png
%dir %{_datadir}/wallpapers
%{_datadir}/wallpapers/AIWS
%{_datadir}/polkit-1/actions/org.opensuse.aiws.policy
%dir %{_sysconfdir}/aiws
%config(noreplace) %{_sysconfdir}/aiws/firstboot.conf
%config(noreplace) %{_sysconfdir}/zypp/repos.d/aiws.repo
%config %{_sysconfdir}/xdg/autostart/aiws-setup.desktop
%config %{_sysconfdir}/xdg/autostart/aiws-messages.desktop
%dir %{_sysconfdir}/xdg/plasma-workspace
%dir %{_sysconfdir}/xdg/plasma-workspace/env
%config %{_sysconfdir}/xdg/plasma-workspace/env/aiws-desktop.sh
%{_datadir}/applications/aiws.desktop
%{_datadir}/applications/aiws-*.desktop
%exclude %{_datadir}/applications/aiws-control-center.desktop
%exclude %{_datadir}/applications/aiws-game-mode.desktop
%{_datadir}/icons/hicolor/scalable/apps/aiws.svg
%{_datadir}/icons/hicolor/*/apps/aiws-terminal.png
%dir %{_datadir}/fish
%dir %{_datadir}/fish/vendor_conf.d
%{_datadir}/fish/vendor_conf.d/aiws.fish
%dir %{_datadir}/fish/vendor_completions.d
%{_datadir}/fish/vendor_completions.d/aiws.fish

%post gaming
# GameMode's CPU/GPU boost without a password dialog (its polkit rule trusts this group);
# accounts made later get it from aiws-firstboot / aiws setup
if getent group gamemode >/dev/null; then
  getent passwd | awk -F: '$3 >= 1000 && $3 < 60000 && $7 !~ /(nologin|false)$/ {print $1}' |
    while read -r u; do usermod -aG gamemode "$u" >/dev/null 2>&1 || :; done
fi
[ -x %{_prefix}/lib/systemd/systemd-sysctl ] && %{_prefix}/lib/systemd/systemd-sysctl %{_prefix}/lib/sysctl.d/90-aiws-gaming.conf >/dev/null 2>&1 || :

%files gaming
%{_prefix}/lib/os-session-select
%{_prefix}/lib/sysctl.d/90-aiws-gaming.conf
%{_datadir}/applications/aiws-game-mode.desktop

%files compat-fedora

%files tui
%{_prefix}/lib/aiws/src/aiws/tui

%files control-center
%{_prefix}/lib/aiws/src/aiws/gui
%{_datadir}/applications/aiws-control-center.desktop

%files hands
%doc docs/HANDS.md
%{_prefix}/lib/aiws/src/aiws/hands
%{_unitdir}/aiws-ydotoold@.service

%pre hyprland
%service_add_pre aiws-hyprbars.service

%post hyprland
%service_add_post aiws-hyprbars.service

%preun hyprland
%service_del_preun aiws-hyprbars.service

%postun hyprland
%service_del_postun_without_restart aiws-hyprbars.service
if [ "$1" = 0 ]; then
  rm -rf %{_libdir}/aiws/hyprland-plugins /var/lib/aiws/hyprbars
fi

%files omarchy
%{_bindir}/aiws-omarchy
%{_prefix}/lib/aiws/omarchy
%{_datadir}/applications/omarchy-game-vibes.desktop

%files omarchy-apps

%files hyprland
%license data/hypr/LICENSE.omarchy
%{_bindir}/start-aiws-hyprland
%{_bindir}/aiws-hypr
%dir %{_datadir}/aiws
%{_datadir}/aiws/hypr
%dir %{_datadir}/wayland-sessions
%{_datadir}/wayland-sessions/aiws-hyprland.desktop
%{_unitdir}/aiws-desktop2@.service
%dir %{_userunitdir}/xdg-document-portal.service.d
%{_userunitdir}/xdg-document-portal.service.d/50-aiws.conf
%{_libexecdir}/aiws/aiws-hyprbars
%{_unitdir}/aiws-hyprbars.service
%{_unitdir}/aiws-hyprbars-rebuild.service
%dir %{_libdir}/aiws
%dir %{_libdir}/aiws/hyprland-plugins
%ghost %{_libdir}/aiws/hyprland-plugins/hyprbars.so
%ghost %{_libdir}/aiws/hyprland-plugins/hyprbars.built-for
%{_datadir}/polkit-1/rules.d/45-aiws-session.rules
%dir %{_datadir}/uwsm
%dir %{_datadir}/uwsm/plugins
%{_datadir}/uwsm/plugins/start_aiws_hyprland.sh

%files retro
%{_bindir}/startaiws-retro
%dir %{_datadir}/wayland-sessions
%{_datadir}/wayland-sessions/aiws-retro.desktop
%dir %{_datadir}/plasma/shells
%{_datadir}/plasma/shells/org.opensuse.aiws.retro
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.retro.apps
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.retro.tasks
%{_datadir}/plasma/plasmoids/org.opensuse.aiws.retro.status
%dir %{_datadir}/plasma/look-and-feel
%{_datadir}/plasma/look-and-feel/org.opensuse.aiws.retro.desktop
%dir %{_datadir}/sddm
%dir %{_datadir}/sddm/themes
%{_datadir}/sddm/themes/aiws-retro
%ghost %{_datadir}/sddm/themes/aiws-retro/theme.conf.user
%dir %{_datadir}/plymouth
%dir %{_datadir}/plymouth/themes
%dir %{_datadir}/plymouth/themes/aiws-retro
%ghost %{_datadir}/plymouth/themes/aiws-retro/*

%postun retro
# AIWS Retro removed: openSUSE's login and boot screens again
if [ "$1" = 0 ]; then
  rm -f %{_sysconfdir}/sddm.conf.d/60-aiws-retro.conf
  if [ "$(plymouth-set-default-theme 2>/dev/null)" = aiws-retro ]; then
    %{_libexecdir}/aiws/aiws-privileged retro-boot off >/dev/null 2>&1 || :
  fi
fi

%files -n patterns-aiws

%files -n agama-products-aiws
%dir %{_datadir}/agama
%dir %{_datadir}/agama/products.d
%{_datadir}/agama/products.d/aiws.yaml

%changelog
