#
# spec file for package kwin6-effect-better-blur-dx (OpenSUSE AIWS add-on repo)
#
# Better Blur DX: a fork of the Plasma 6 blur effect that can blur behind every
# window ("force blur"). AIWS Glass uses it for frosted, see-through windows.
# It is built against the exact KWin it runs with: when Tumbleweed moves KWin to
# a new Plasma release the AIWS repo rebuilds it; until then KWin simply does not
# load it (no crash) and AIWS Glass falls back to KWin's own blur.
#
# aiws-better-blur rebuilds this on the user's machine whenever KWin changes:
#   --define "upstream_version X.Y.Z" (latest upstream release) --define "aiws_release N"
%{!?upstream_version: %global upstream_version 2.6.0}
%{!?aiws_release: %global aiws_release 0}
# the exact KWin / Qt this build is for (checked at every boot and update)
%global kwin_built %(rpm -q --qf '%%{VERSION}' kwin6 2>/dev/null)
%global qt_built %(rpm -q --qf '%%{VERSION}' libQt6Core6 2>/dev/null | cut -d. -f1,2)
Name:           kwin6-effect-better-blur-dx
Version:        %{upstream_version}
Release:        %{aiws_release}
Summary:        KWin blur effect with force blur (frosted see-through windows for AIWS Glass)
License:        GPL-3.0-or-later
URL:            https://github.com/xarblu/kwin-effects-better-blur-dx
Source0:        %{url}/archive/refs/tags/v%{version}.tar.gz#/kwin-effects-better-blur-dx-%{version}.tar.gz
BuildRequires:  cmake
BuildRequires:  gcc-c++
BuildRequires:  kf6-extra-cmake-modules
BuildRequires:  kwin6-devel
BuildRequires:  libepoxy-devel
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
BuildRequires:  cmake(Qt6Quick)
BuildRequires:  cmake(Qt6Svg)
BuildRequires:  cmake(Qt6UiTools)
BuildRequires:  cmake(Qt6Widgets)
BuildRequires:  cmake(Qt6Xml)
# deliberately no versioned Requires: a hard pin on kwin6 would block Tumbleweed updates.
# Instead aiws-better-blur (package aiws) sets the effect aside when KWin changes and
# rebuilds it automatically.
Requires:       kwin6

%description
Better Blur DX is a fork of the KDE Plasma 6 blur effect with additional
features, such as force blur (blur behind any window), rounded corners and
blur for window decorations. OpenSUSE AIWS uses it for the Glass look:
frosted, see-through windows that keep the original Breeze style.

%prep
%autosetup -n kwin-effects-better-blur-dx-%{version}

%build
%cmake -DCMAKE_BUILD_TYPE=Release
%cmake_build

%install
%cmake_install
install -d %{buildroot}%{_datadir}/%{name}
echo "kwin6=%{kwin_built} qt6=%{qt_built}" > %{buildroot}%{_datadir}/%{name}/built-for

%files
%license LICENSE
%doc README.md
%dir %{_libdir}/qt6/plugins/kwin
%dir %{_libdir}/qt6/plugins/kwin/effects
%dir %{_libdir}/qt6/plugins/kwin/effects/plugins
%dir %{_libdir}/qt6/plugins/kwin/effects/configs
%{_libdir}/qt6/plugins/kwin/effects/plugins/better_blur_dx.so
%{_libdir}/qt6/plugins/kwin/effects/configs/kwin_better_blur_dx_config.so
%{_datadir}/%{name}

%changelog
