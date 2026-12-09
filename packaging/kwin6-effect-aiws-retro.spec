#
# spec file for package kwin6-effect-aiws-retro (OpenSUSE AIWS add-on repo)
#
# AIWS Retro's CRT: a subtle phosphor monitor look for everything on screen
# (scanlines, glow, darker edges; optional phosphor colour), as a KWin effect.
# The source ships with AIWS (packaging/kwin-aiws-retro). Like every KWin plugin it
# is built against the exact KWin it runs with: aiws-retro-effect (package aiws)
# sets it aside when Tumbleweed changes KWin and rebuilds it, so an update can never
# break the desktop; until then AIWS Retro simply runs without the CRT.
#
%{!?aiws_release: %global aiws_release 0}
# the exact KWin / Qt this build is for (checked at every boot and update)
%global kwin_built %(rpm -q --qf '%%{VERSION}' kwin6 2>/dev/null)
%global qt_built %(rpm -q --qf '%%{VERSION}' libQt6Core6 2>/dev/null | cut -d. -f1,2)
Name:           kwin6-effect-aiws-retro
Version:        1.1.0
Release:        %{aiws_release}
Summary:        AIWS Retro's CRT for KWin: scanlines, phosphor glow, darker edges
License:        GPL-2.0-or-later
URL:            https://github.com/FartGarfunkel/OpenSUSE-AIWS
Source0:        kwin-aiws-retro-%{version}.tar.gz
BuildRequires:  cmake
BuildRequires:  gcc-c++
BuildRequires:  kf6-extra-cmake-modules
BuildRequires:  kwin6-devel
BuildRequires:  libepoxy-devel
BuildRequires:  cmake(KDecoration3)
BuildRequires:  cmake(KF6Config)
BuildRequires:  cmake(KF6ConfigWidgets)
BuildRequires:  cmake(KF6CoreAddons)
BuildRequires:  cmake(KF6Crash)
BuildRequires:  cmake(KF6FrameworkIntegration)
BuildRequires:  cmake(KF6GlobalAccel)
BuildRequires:  cmake(KF6GuiAddons)
BuildRequires:  cmake(KF6I18n)
BuildRequires:  cmake(KF6KCMUtils)
BuildRequires:  cmake(KF6KIO)
BuildRequires:  cmake(KF6KirigamiPlatform)
BuildRequires:  cmake(KF6Notifications)
BuildRequires:  cmake(KF6Service)
BuildRequires:  cmake(KF6WindowSystem)
BuildRequires:  cmake(Qt6Core)
BuildRequires:  cmake(Qt6DBus)
BuildRequires:  cmake(Qt6Network)
BuildRequires:  cmake(Qt6OpenGL)
BuildRequires:  cmake(Qt6Quick)
BuildRequires:  cmake(Qt6Svg)
BuildRequires:  cmake(Qt6UiTools)
BuildRequires:  cmake(Qt6Widgets)
BuildRequires:  cmake(Qt6Xml)
# no versioned Requires on kwin6: a hard pin would block Tumbleweed updates
# (aiws-retro-effect rebuilds instead)
Requires:       kwin6

%description
The CRT of AIWS Retro, the 80s/90s workstation desktop: faint scanlines, a phosphor
glow around bright text and darker screen edges over everything on screen, games and
videos included, adjustable with `aiws retro crt 0..100`.

%prep
%autosetup -n kwin-aiws-retro

%build
%cmake -DCMAKE_BUILD_TYPE=Release
%cmake_build

%install
%cmake_install
install -d %{buildroot}%{_datadir}/%{name}
echo "kwin6=%{kwin_built} qt6=%{qt_built}" > %{buildroot}%{_datadir}/%{name}/built-for

%files
%dir %{_libdir}/qt6/plugins/kwin
%dir %{_libdir}/qt6/plugins/kwin/effects
%dir %{_libdir}/qt6/plugins/kwin/effects/plugins
%{_libdir}/qt6/plugins/kwin/effects/plugins/aiws_retro.so
%{_datadir}/%{name}

%changelog
