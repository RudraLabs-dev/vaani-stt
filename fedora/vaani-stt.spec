# fedora/build-source.sh fills in the @…@ and makes the source package. See fedora/README.md.
%global ct2_version @CT2_VERSION@
%global onednn_version @ONEDNN_VERSION@

# Vaani gets a private Python environment, which also sees the Python packages of Fedora.
# It holds only what Fedora does not have.
%global env %{_prefix}/lib/vaani
%global site %{env}/lib/python%{python3_version}/site-packages

# The libraries in there are for Vaani only, and come with it.
%global __provides_exclude_from ^%{env}/.*$
%global __requires_exclude ^lib(asound-|ctranslate2|onnxruntime|sherpa-onnx).*$

# The ready-made libraries stay as their projects published them.
%global debug_package %{nil}
%global _build_id_links none
%global __brp_strip %{nil}
%global __brp_strip_static_archive %{nil}
%global __brp_strip_comment_note %{nil}

# It makes the build slow, and oneDNN is linked in as a static library.
%global _lto_cflags %{nil}

Name:           vaani-stt
Version:        @VERSION@
Release:        @REVISION@%{?dist}
Summary:        Voice typing for any app, offline or online

# Vaani, sherpa-onnx, oneDNN and cpu_features: Apache-2.0. CTranslate2, spdlog, faster-whisper and the ONNX
# Runtime in sherpa-onnx: MIT. The ALSA library in sherpa-onnx: LGPL-2.1-or-later.
License:        Apache-2.0 AND MIT AND LGPL-2.1-or-later
URL:            https://github.com/RudraLabs-dev/vaani-stt
Source0:        %{name}-%{version}.tar.gz
Source1:        ctranslate2-%{ct2_version}.tar.xz
Source2:        faster_whisper-1.2.1-py3-none-any.whl
Source3:        sherpa_onnx_core-2.0.4-py3-none-manylinux2014_x86_64.whl
Source4:        oneDNN-%{onednn_version}.tar.gz
Source314:      sherpa_onnx-2.0.4-cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64.whl
Source315:      sherpa_onnx-2.0.4-cp315-cp315-manylinux2014_x86_64.manylinux_2_17_x86_64.whl

ExclusiveArch:  x86_64

BuildRequires:  chrpath
BuildRequires:  cmake
BuildRequires:  desktop-file-utils
BuildRequires:  gcc-c++
BuildRequires:  openblas-devel
BuildRequires:  python3-devel
BuildRequires:  python3-pip
BuildRequires:  python3-pybind11
BuildRequires:  python3-setuptools
BuildRequires:  python3-setuptools_scm
BuildRequires:  python3-wheel

# The compiled Python modules work only with the Python they were built for.
Requires:       python(abi) = %{python3_version}
Requires:       hicolor-icon-theme
Requires:       libnotify
Requires:       portaudio
Requires:       pulseaudio-utils
Requires:       python3-huggingface-hub
Requires:       python3-jeepney
Requires:       python3-numpy
Requires:       python3-pyside6
Requires:       python3-pyyaml
Requires:       python3-sounddevice
Requires:       python3-tokenizers
Requires:       python3-tqdm
Requires:       qt6-qtwayland
Requires:       wl-clipboard
Requires:       xdotool

%description
Vaani types what you say into the app you are using: editor, browser, chat
or terminal. It works offline with Whisper on your computer, online, or both.

It understands English, Hindi, Hinglish and other languages, removes noise,
can listen to your voice only, knows voice commands such as "new line", and
corrects grammar.

The speech models are not part of this package. Vaani downloads them when it
starts for the first time.

%prep
# Not autosetup: it unpacks only the last of the additional sources.
%setup -q -b 1 -b 4

%build
%set_build_flags
# The package has no debug symbols, and they make the build slow and very large.
export CFLAGS="$CFLAGS -g0" CXXFLAGS="$CXXFLAGS -g0"
# The oneDNN of Fedora works with the OpenMP library of LLVM, and CTranslate2 and OpenBLAS with that of
# GCC. Both in one program means two sets of threads that wait for work at the same time.
cmake -S ../oneDNN-%{onednn_version} -B ct2/onednn -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PWD/ct2/root" -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DONEDNN_LIBRARY_TYPE=STATIC -DONEDNN_BUILD_EXAMPLES=OFF -DONEDNN_BUILD_TESTS=OFF -DONEDNN_BUILD_GRAPH=OFF \
    -DONEDNN_ENABLE_WORKLOAD=INFERENCE "-DONEDNN_ENABLE_PRIMITIVE=CONVOLUTION;REORDER"
cmake --build ct2/onednn --parallel %{_smp_build_ncpus}
cmake --install ct2/onednn

# Not the macro for cmake: it would make shared libraries of the parts that CTranslate2 brings along.
cmake -S ../ctranslate2-%{ct2_version} -B ct2/build -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PWD/ct2/root" -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
    -DCMAKE_PREFIX_PATH="$PWD/ct2/root" -DBUILD_CLI=OFF -DWITH_MKL=OFF -DWITH_DNNL=ON -DWITH_OPENBLAS=ON -DOPENMP_RUNTIME=COMP \
    -DOPENBLAS_INCLUDE_DIR=%{_includedir}/openblas -DOPENBLAS_LIBRARY=%{_libdir}/libopenblaso.so
cmake --build ct2/build --parallel %{_smp_build_ncpus}
cmake --install ct2/build

%install
%set_build_flags
export PYTHONDONTWRITEBYTECODE=1 SETUPTOOLS_SCM_PRETEND_VERSION=%{version}
site=%{buildroot}%{site}
pip() {
    python3 -m pip install --no-index --no-deps --no-compile --no-build-isolation --no-warn-script-location \
        --disable-pip-version-check --root-user-action ignore --target "$site" "$@"
}
pip %{SOURCE2} %{SOURCE3} %{expand:%%{SOURCE%{python3_version_nodots}}}
CPATH="$PWD/ct2/root/include" LIBRARY_PATH="$PWD/ct2/root/lib" pip ../ctranslate2-%{ct2_version}/python
cp -L ct2/root/lib/libctranslate2.so.4 "$site/ctranslate2/"
chrpath --replace '$ORIGIN' "$site"/ctranslate2/_ext*.so
strip --strip-unneeded "$site"/ctranslate2/libctranslate2.so.4 "$site"/ctranslate2/_ext*.so
pip .
rm -rf "$site/bin"

# Fedora has no PyAV. faster-whisper needs it only to read audio files, which Vaani never asks for.
sed -i 's/^import av$/try:\n    import av\nexcept ImportError:\n    av = None/' "$site/faster_whisper/audio.py"
grep -q '^    av = None$' "$site/faster_whisper/audio.py"

python3 -m compileall -q --invalidation-mode unchecked-hash -s %{buildroot} -p / "$site"
mkdir -p %{buildroot}%{env}/bin
ln -s %{_bindir}/python%{python3_version} %{buildroot}%{env}/bin/python3
printf 'home = %{_bindir}\ninclude-system-site-packages = true\nversion = %s\n' \
    "$(python3 -c 'import platform; print(platform.python_version())')" > %{buildroot}%{env}/pyvenv.cfg

install -Dpm 755 debian/bin/vaani -t %{buildroot}%{_bindir}
install -Dpm 644 debian/launcher/vaani.desktop -t %{buildroot}%{_datadir}/applications
install -Dpm 644 vaani/resources/vaani.svg -t %{buildroot}%{_datadir}/icons/hicolor/scalable/apps

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/vaani.desktop

%files
%license LICENSE
%doc README.md
%{_bindir}/vaani
%{env}/
%{_datadir}/applications/vaani.desktop
%{_datadir}/icons/hicolor/scalable/apps/vaani.svg

%changelog
* @DATE@ Rudra Labs Dev <connect@rudralabs.dev> - @VERSION@-@REVISION@
- Vaani @VERSION@. Changes: https://github.com/RudraLabs-dev/vaani-stt/releases/tag/v@VERSION@
