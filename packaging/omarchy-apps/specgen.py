#!/usr/bin/env python3
"""RPM specs for Omarchy's own apps (https://github.com/omacom, MIT), for openSUSE AIWS.

Omarchy ships these as Arch packages only (omacom/omarchy-pkgs). Each is a small C++ /
Qt 6 Quick app built with CMake; this writes one spec per app into ./specs/ from the
table below, the same shape for all of them:

  * the app's own target only (its tests need extras and double the build time)
  * Qt's public API only, checked after the build: a Tumbleweed Qt update can then
    never break an installed app, so nothing has to be rebuilt by hand. Folio's QML is
    not compiled ahead of time (that code uses Qt internals) and its optional Wayland
    file-dialog parenting, which needs Qt's private headers, is left out; Omawrite's
    private module is only for its tests.
  * Folio's org.freedesktop.FileManager1 D-Bus service is left out, so "Show in
    folder" keeps opening Dolphin in Plasma
  * package names are omarchy-<app> (several upstream names are generic words)

  packaging/omarchy-apps/specgen.py           write specs/*.spec (extra sources: ./sources/)
  packaging/omarchy-apps/specgen.py --check   exit 1 if specs/ is out of date
Version bumps: change VERSION (and SHA256) below and rerun; packaging/omarchy-watch.py
reports new releases.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPECS = HERE / "specs"

BASE_QT = ["Core", "Gui", "Qml", "Quick", "QuickControls2", "DBus", "Test"]
QML_RUNTIME = ["qt6-declarative-imports", "qt6-wayland", "libQt6Svg6", "qt6-imageformats"]
MEDIA_RUNTIME = ["qt6-multimedia", "qt6-multimedia-imports", "ffmpeg"]

# name: version, sha256 of the GitHub tag tarball, summary, description, Qt components,
# other BuildRequires, Requires, Recommends, how to install, extra licence files,
# extra %files lines, extra %prep / %install shell.
APPS: dict[str, dict] = {
    "folio": dict(
        version="0.8.6", sha256="4ac00d82126274fd3dd0e2e5fe7ebdd01515610bfc76dcfc1c1dbdd3d9beb8e0",
        summary="Files: Omarchy's keyboard-first file manager",
        description="Files (Folio) is Omarchy's file manager: quiet, keyboard-first, with Space previews, "
                    "auto-mounting and plugins.",
        qt=BASE_QT + ["Network", "Concurrent"],
        build=["pkgconfig(gio-2.0)", "pkgconfig(gio-unix-2.0)", "pkgconfig(fontconfig)", "pkgconfig(zlib)"],
        requires=QML_RUNTIME + ["qt6-multimedia-imports", "xdg-utils", "bsdtar"],
        recommends=["ffmpegthumbnailer", "poppler-tools", "gvfs"],
        install="cmake",
        files=["%{_datadir}/xdg-desktop-portal/portals/folio.portal",
               "%{_datadir}/dbus-1/services/org.freedesktop.impl.portal.desktop.folio.service",
               "%{_datadir}/folio/"],
        prep=[
            "# Qt's public API only (see specgen.py): no ahead-of-time QML, no private-header parenting",
            "sed -i 's/^\\(\\s*\\)NO_PLUGIN$/\\1NO_PLUGIN\\n\\1NO_CACHEGEN/' CMakeLists.txt",
            "grep -q NO_CACHEGEN CMakeLists.txt",
            "sed -i 's/^find_package(Qt6 QUIET OPTIONAL_COMPONENTS GuiPrivate)/# &/' CMakeLists.txt",
            "# (it pulls the compiled QML cache in by name; without one, nothing to pull)",
            "sed -i '/Q_INIT_RESOURCE(qmlcache_folio_core);/d' src/previewer.cpp src/windows.cpp",
            "! grep -rq qmlcache_folio_core src",
        ],
        install_extra=[
            "# Plasma keeps Dolphin for \"Show in folder\"",
            "rm -f %{buildroot}%{_datadir}/dbus-1/services/org.freedesktop.FileManager1.service",
            "# xdg-desktop-portal wants UseIn= in every portal file; upstream has none. Folio's",
            "# file chooser is for the Hyprland session only (Plasma keeps its own)",
            "p=%{buildroot}%{_datadir}/xdg-desktop-portal/portals/folio.portal",
            "grep -q '^UseIn=' $p || sed -i '/^\\[portal\\]/a UseIn=Hyprland;' $p",
            "grep -q '^UseIn=' $p",
        ],
    ),
    "omaview": dict(
        version="0.1.2", sha256="d118f15c28a049e38cf03758ca355e4b8157a9704afc6df994be25d93fd1e0d1",
        summary="Media Viewer: Omarchy's picture viewer and video/music player",
        description="Omaview views pictures (HEIC, AVIF, JPEG XL, RAW with kimageformats) in a grid or one by "
                    "one, plays video and music, prints and moves files to the trash.",
        qt=BASE_QT + ["GuiPrivate", "Network", "Multimedia", "Concurrent"],
        build=["pkgconfig(wayland-client)", "pkgconfig(wayland-protocols)", "wayland-devel"],
        requires=QML_RUNTIME + MEDIA_RUNTIME + ["wl-clipboard", "xdg-desktop-portal"],
        recommends=["kf6-kimageformats", "cups-client"],
        install="cmake",
    ),
    "plain": dict(
        version="0.4.2", sha256="8984138430ed98ddfb2b5b4237301efc3102890299635107a6842d7a57694658",
        summary="Plain: Omarchy's text editor for config files",
        description="Plain is the plain-text editor Omarchy opens config files in.",
        qt=BASE_QT + ["Network"],
        requires=QML_RUNTIME + ["xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild",
    ),
    "omawrite": dict(
        version="0.7.9", sha256="8982f6dde55472aa29168d0b0d66e34229e9ec54ab2ef2e8160a4d70de35ebd7",
        summary="Omawrite: Omarchy's Markdown writing app",
        description="Omawrite is a distraction-free Markdown writing app.",
        qt=BASE_QT + ["Concurrent", "Widgets", "PrintSupport"],
        requires=QML_RUNTIME + ["xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild", licenses=["fonts/OFL.txt"],
        prep=[
            "# Qt's private GUI module is only for the tests, which are not built",
            "sed -i 's/ Test GuiPrivate)/ Test)/; s/ Qt6::Test Qt6::GuiPrivate)/ Qt6::Test)/' CMakeLists.txt",
            "! grep -q GuiPrivate CMakeLists.txt",
        ],
    ),
    "signed": dict(
        version="0.3.2", sha256="7252fd7141c95ee3f4fb87f95f9d98dcc24ab14f82aac6cc70cc10baa9869627",
        summary="Signed: sign PDFs, add text and dates",
        description="Signed puts signatures, initials, text and dates on PDFs, and can sign them digitally.",
        qt=BASE_QT,
        build=["pkgconfig(poppler-qt6)", "pkgconfig(libqpdf)"],
        requires=QML_RUNTIME + ["mozilla-nss-tools", "google-noto-sans-fonts", "xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild",
    ),
    "hype": dict(
        version="0.7.1", sha256="0e7123f00741802a85477e06f916f93bfad7f2108ce08c7dd18c1e0714de30bc",
        summary="Hype: Markdown slide decks (present, export to PDF and PowerPoint)",
        description="Hype turns a Markdown file into a slide deck to present, or export as PDF or PPTX.",
        qt=BASE_QT + ["Multimedia", "Concurrent", "Svg", "Widgets"],
        build=["pkgconfig(libwebp)", "pkgconfig(libwebpdemux)", "pkgconfig(zlib)"],
        requires=QML_RUNTIME + MEDIA_RUNTIME + ["source-highlight", "xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild",
    ),
    "omacalc": dict(
        version="0.4.2", sha256="0d95efcefd22b44c74f502587dc81f21f6dc0e9f46d84117ca8a060f828eb380",
        summary="Omacalc: Omarchy's calculator",
        description="Omacalc is a keyboard-first calculator with a running tape.",
        qt=BASE_QT,
        requires=QML_RUNTIME + ["xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild", licenses=["fonts/OFL.txt"],
    ),
    "omacut": dict(
        version="0.8.4", sha256="079faa74ead1eb51a9767c76a85b0edfa07af92ead088ee6d56e32fc04569d64",
        summary="Omacut: trim and cut videos",
        description="Omacut trims and cuts videos without re-encoding when it can.",
        qt=BASE_QT + ["Multimedia"],
        requires=QML_RUNTIME + MEDIA_RUNTIME + ["xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild",
    ),
    "monologue": dict(
        version="0.4.1", sha256="c94c67125c299ccf1bfcbc4374ddbc2882b8ac117f913344ad40543bf9ce7fd1",
        summary="Monologue: record yourself on the webcam, split and trim, save MP4",
        description="Monologue records webcam videos with a split/trim editor and saves MP4 files.",
        qt=BASE_QT + ["Multimedia", "Concurrent"],
        build=["pkgconfig(libpulse)", "pkgconfig(libturbojpeg)"],
        requires=QML_RUNTIME + MEDIA_RUNTIME + ["xdg-desktop-portal"],
        install="manual", icon_dir="pkgbuild",
    ),
    "omasnap": dict(
        version="1.27.0", sha256="9e5000be952a8204328c470f20c1309d501eb995ea04c9d1f9508ee978d58540",
        summary="Omasnap: screenshots with annotation and text recognition (Hyprland)",
        description="Omasnap takes screenshots, lets you annotate them and copies recognised text (OCR). "
                    "It works on Hyprland.",
        qt=["Concurrent", "Core", "Gui", "Test", "Widgets"],
        build=["cmake(LayerShellQt)", "pkgconfig(wayland-client)", "pkgconfig(libdeflate)"],
        requires=["qt6-wayland", "layer-shell-qt6", "hyprland", "tesseract-ocr",
                  "tesseract-ocr-traineddata-english", "wl-clipboard", "xdg-utils"],
        install="cmake", licenses=["assets/OFL.txt", "assets/JetBrainsMono-OFL.txt", "assets/Inter-OFL.txt",
                                   "assets/Lucide-ISC.txt"],
    ),
    "fantasi": dict(
        version="0.3.4", sha256="35c55e6aa236847b1759fe8e8fff0dae7f278fc77250edd43d410107bcf5f372",
        summary="Fantasi: make and change pictures with local AI models",
        description="Fantasi makes and edits pictures with image models that run on this computer "
                    "(through omarchy-models).",
        qt=BASE_QT + ["Network", "Concurrent", "ShaderTools"],
        requires=QML_RUNTIME + MEDIA_RUNTIME + ["xdg-desktop-portal", "omarchy-local-ai"],
        install="cmake",
    ),
    "flowtunes": dict(
        version="0.4.1", sha256="d419b34127192e06517ab999618ac5d7e6aaf2262c580b68a1834c95aa76cabb",
        summary="Flowtunes: endless music in a genre, from a local AI music model",
        description="Flowtunes plays endless music in the genre you pick, made by a music model that runs "
                    "on this computer (through omarchy-models).",
        qt=BASE_QT + ["Network", "ShaderTools"],
        requires=QML_RUNTIME + MEDIA_RUNTIME + ["omarchy-local-ai"],
        install="cmake",
    ),
    # Omarchy's screensaver (Rust, by Tobi Lütke): animated text on a Wayland overlay
    "screensaver": dict(
        version="1.3.1", sha256="7bd9b75abc4fea072f63dec3a8fc339eee282bd1aca148a27a979766b657ff61",
        repo="omarchy-screensaver", template="cargo",
        summary="Omarchy's screensaver: animated text on every display (Wayland)",
        description="A native Wayland overlay on every display that animates a branding text with ttfx "
                    "effects; any key, click or mouse movement dismisses it. AIWS shows \"openSUSE AIWS\".",
    ),
    # the engine Fantasi and Flowtunes run their models with (pure Python, noarch)
    "local-ai": dict(
        version="0.24.0", sha256="2752e8b7867e4617c731f12ee472a04ca10886b8fc4908da6707343ad5f2d633",
        repo="omarchy-local-ai", template="engine",
        summary="Omarchy's local-model engine: open models in rootless Podman (Fantasi, Flowtunes)",
        description="omarchy-local-ai resolves a curated recipe for this machine's GPU, downloads pinned "
                    "weights and runs the model as a locked-down rootless Podman service. Fantasi and "
                    "Flowtunes use it through omarchy-models. It offers models for NVIDIA, AMD and Intel "
                    "Xe graphics; older Intel graphics (i915) are left out as too slow.",
    ),
}

ENGINE_TEMPLATE = """\
#
# spec file for package omarchy-local-ai
#
# Generated by packaging/omarchy-apps/specgen.py - edit the table there, not this file.
# omarchy-local-ai is part of Omarchy, (c) David Heinemeier Hansson and contributors, MIT License.
#

Name:           omarchy-local-ai
Version:        {version}
Release:        0
Summary:        {summary}
License:        MIT
URL:            https://github.com/omacom/omarchy-local-ai
Source0:        https://github.com/omacom/omarchy-local-ai/archive/refs/tags/v%{{version}}.tar.gz#/omarchy-local-ai-%{{version}}.tar.gz
Source1:        omarchy-models
BuildArch:      noarch
BuildRequires:  python3 >= 3.11
Requires:       crun
Requires:       podman
Requires:       python3 >= 3.11
Requires:       rsync
Requires:       systemd

%description
{description}

Part of Omarchy (https://omarchy.org), packaged for openSUSE AIWS, with its
omarchy-models command.

%prep
%autosetup -n omarchy-local-ai-%{{version}}

%build

%check
python3 ./omarchy-local-ai validate .

%install
install -dm755 %{{buildroot}}%{{_datadir}}/omarchy-local-ai
cp -a catalog.toml best.toml recipes runtimes reviews measurements %{{buildroot}}%{{_datadir}}/omarchy-local-ai/
install -Dm644 agent_local.py %{{buildroot}}%{{_datadir}}/omarchy-local-ai/agent_local.py
install -Dm755 omarchy-local-ai %{{buildroot}}%{{_datadir}}/omarchy-local-ai/omarchy-local-ai
install -d %{{buildroot}}%{{_bindir}}
ln -s %{{_datadir}}/omarchy-local-ai/omarchy-local-ai %{{buildroot}}%{{_bindir}}/omarchy-local-ai
install -Dm755 %{{SOURCE1}} %{{buildroot}}%{{_bindir}}/omarchy-models

%files
%license LICENSE
%doc README.md docs/engine.md
%{{_bindir}}/omarchy-local-ai
%{{_bindir}}/omarchy-models
%{{_datadir}}/omarchy-local-ai

%changelog
"""

CARGO_TEMPLATE = """\
#
# spec file for package omarchy-screensaver
#
# Generated by packaging/omarchy-apps/specgen.py - edit the table there, not this file.
# omarchy-screensaver is part of Omarchy, written by Tobi Lütke, MIT License.
#

Name:           omarchy-screensaver
Version:        {version}
Release:        0
Summary:        {summary}
License:        MIT
URL:            https://github.com/omacom/omarchy-screensaver
Source0:        https://github.com/omacom/omarchy-screensaver/archive/refs/tags/v%{{version}}.tar.gz#/omarchy-screensaver-%{{version}}.tar.gz
%global debug_package %{{nil}}
BuildRequires:  cargo
BuildRequires:  pkgconfig
BuildRequires:  rust
BuildRequires:  pkgconfig(xkbcommon)
Requires:       fontconfig
Recommends:     jetbrains-mono-fonts

%description
{description}

Part of Omarchy (https://omarchy.org), packaged for openSUSE AIWS.

%prep
%autosetup -n omarchy-screensaver-%{{version}}
# the crates Cargo.lock pins (network: this is built in the AIWS VM, not on OBS)
cargo fetch --locked

%build
export CARGO_TARGET_DIR=target
cargo build --frozen --release %{{?_smp_mflags}}

%install
install -Dm755 target/release/omarchy-launch-screensaver %{{buildroot}}%{{_prefix}}/lib/omarchy-screensaver/omarchy-screensaver
install -d %{{buildroot}}%{{_bindir}}
ln -s %{{_prefix}}/lib/omarchy-screensaver/omarchy-screensaver %{{buildroot}}%{{_bindir}}/omarchy-launch-screensaver

%files
%license LICENSE
%doc README.md
%{{_bindir}}/omarchy-launch-screensaver
%{{_prefix}}/lib/omarchy-screensaver

%changelog
"""

TEMPLATE = """\
#
# spec file for package omarchy-{name}
#
# Generated by packaging/omarchy-apps/specgen.py - edit the table there, not this file.
# {name} is part of Omarchy, (c) David Heinemeier Hansson and contributors, MIT License.
#

Name:           omarchy-{name}
Version:        {version}
Release:        0
Summary:        {summary}
License:        MIT
URL:            https://github.com/omacom/{name}
Source0:        https://github.com/omacom/{name}/archive/refs/tags/v%{{version}}.tar.gz#/{name}-%{{version}}.tar.gz
# (no -debuginfo/-debugsource packages: nothing in AIWS uses them)
%global debug_package %{{nil}}
BuildRequires:  binutils
BuildRequires:  cmake >= 3.21
BuildRequires:  gcc-c++
BuildRequires:  pkgconfig
{buildrequires}
{requires}
{recommends}

%description
{description}

One of Omarchy's own apps (https://omarchy.org), packaged for openSUSE AIWS. It
follows the AIWS colour theme (AIWS writes Omarchy's theme file for it).

%prep
%autosetup -n {name}-%{{version}}
{prep}
%build
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=%{{_prefix}} \\
  -DBUILD_TESTING=OFF -DCMAKE_CXX_FLAGS="%{{optflags}}"
cmake --build build --target {name} %{{?_smp_mflags}}

%install
{install}
# Qt's public API only: a Tumbleweed Qt update must never break this app
if objdump -T %{{buildroot}}%{{_bindir}}/{name} | grep -q 'Qt_6_PRIVATE_API'; then
  echo "error: {name} links Qt private API" >&2
  objdump -T %{{buildroot}}%{{_bindir}}/{name} | grep 'Qt_6_PRIVATE_API' | head >&2
  exit 1
fi

%files
%license {licenses}
%doc README.md
%{{_bindir}}/{name}
%{{_datadir}}/applications/*.desktop
%{{_datadir}}/icons/hicolor/scalable/apps/{name}.svg
{files}
%changelog
"""


def spec(name: str, a: dict) -> str:
    if a.get("template") in ("engine", "cargo"):
        tpl = ENGINE_TEMPLATE if a["template"] == "engine" else CARGO_TEMPLATE
        return tpl.format(version=a["version"], summary=a["summary"], description=a["description"])
    br = [f"cmake(Qt6{c})" for c in a["qt"]] + a.get("build", [])
    if a["install"] == "cmake":
        install = [
            "DESTDIR=%{buildroot} cmake --install build",
            f"# licences and docs come from %license / %doc",
            f"rm -rf %{{buildroot}}%{{_datadir}}/licenses/{name} %{{buildroot}}%{{_datadir}}/doc/{name}",
            f"rm -rf %{{buildroot}}%{{_datadir}}/doc/packages/{name}",
        ]
    else:
        d = a.get("icon_dir", "share")
        install = [
            f"install -Dm755 build/{name} %{{buildroot}}%{{_bindir}}/{name}",
            f"install -Dm644 {d}/{name}.desktop %{{buildroot}}%{{_datadir}}/applications/{name}.desktop",
            f"install -Dm644 {d}/{name}.svg %{{buildroot}}%{{_datadir}}/icons/hicolor/scalable/apps/{name}.svg",
        ]
    install += a.get("install_extra", [])
    return TEMPLATE.format(
        name=name, version=a["version"], summary=a["summary"], description=a["description"],
        buildrequires="\n".join(f"BuildRequires:  {b}" for b in br),
        requires="\n".join(f"Requires:       {r}" for r in a.get("requires", [])),
        recommends="\n".join(f"Recommends:     {r}" for r in a.get("recommends", [])),
        prep="\n".join(a.get("prep", [])) + ("\n" if a.get("prep") else ""),
        install="\n".join(install),
        licenses=" ".join(["LICENSE"] + a.get("licenses", [])),
        files="\n".join(a.get("files", [])) + ("\n" if a.get("files") else ""),
    )


def main() -> int:
    SPECS.mkdir(exist_ok=True)
    stale = []
    for name, a in APPS.items():
        path = SPECS / f"omarchy-{name}.spec"
        text = spec(name, a)
        if "--check" in sys.argv:
            if not path.is_file() or path.read_text() != text:
                stale.append(path.name)
            continue
        path.write_text(text)
    if stale:
        print("out of date (run packaging/omarchy-apps/specgen.py):", ", ".join(stale))
        return 1
    if "--check" not in sys.argv:
        print(f"{len(APPS)} specs in {SPECS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
