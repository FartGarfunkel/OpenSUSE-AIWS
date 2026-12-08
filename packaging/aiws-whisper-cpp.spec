#
# spec file for package aiws-whisper-cpp (OpenSUSE AIWS add-on repo)
#
# whisper.cpp, the offline speech-to-text engine behind `aiws dictate`.
# Installed under /usr/lib/aiws/whisper so it never clashes with a distribution
# package. Built for every x86-64 CPU: ggml picks the best code path (SSE, AVX,
# AVX2, AVX-512...) at run time. Links only against glibc/libstdc++, so
# Tumbleweed updates cannot break it.
#
%global prefix_dir %{_prefix}/lib/aiws/whisper
Name:           aiws-whisper-cpp
Version:        1.9.6
Release:        0
Summary:        Offline speech-to-text (whisper.cpp) for AIWS dictation
License:        MIT
URL:            https://github.com/ggml-org/whisper.cpp
Source0:        %{url}/archive/refs/tags/v%{version}.tar.gz#/whisper.cpp-%{version}.tar.gz
BuildRequires:  cmake
BuildRequires:  gcc-c++
BuildRequires:  git-core
# the shared libraries are private (own directory, RPATH): never offer them to other packages
%global __provides_exclude_from ^%{prefix_dir}/.*$
%global __requires_exclude ^lib(whisper|ggml).*$

%description
whisper.cpp is a C/C++ port of OpenAI's Whisper speech recognition model.
OpenSUSE AIWS uses it for push-to-talk dictation (`aiws dictate`,
Meta+Shift+D): speech never leaves the machine.

%prep
%autosetup -n whisper.cpp-%{version}

%build
%cmake -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX=%{prefix_dir} -DCMAKE_INSTALL_LIBDIR=lib \
  -DCMAKE_INSTALL_RPATH=%{prefix_dir}/lib -DCMAKE_SKIP_RPATH=OFF \
  -DBUILD_SHARED_LIBS=ON -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
  -DGGML_BACKEND_DIR=%{prefix_dir}/lib \
  -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_EXAMPLES=ON -DWHISPER_BUILD_SERVER=OFF -DWHISPER_SDL2=OFF
%cmake_build

%install
%cmake_install
# only the command-line tool and the libraries are needed
find %{buildroot}%{prefix_dir}/bin -type f ! -name whisper-cli -delete
rm -rf %{buildroot}%{prefix_dir}/include %{buildroot}%{prefix_dir}/lib/cmake %{buildroot}%{prefix_dir}/lib/pkgconfig
install -d %{buildroot}%{_bindir}
ln -s %{prefix_dir}/bin/whisper-cli %{buildroot}%{_bindir}/aiws-whisper-cli

%files
%license LICENSE
%dir %{_prefix}/lib/aiws
%{prefix_dir}
%{_bindir}/aiws-whisper-cli

%changelog
