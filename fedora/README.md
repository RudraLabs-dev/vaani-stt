# The Fedora package

Fedora lacks a few of the Python packages that Vaani needs, and packages are built without a
network. So the source package brings them along:

- **CTranslate2**, as source, compiled here with OpenBLAS of Fedora. (Its ready-made wheel contains
  Intel MKL, which has no open source license.)
- **oneDNN**, as source, linked into CTranslate2. Fedora has it, but built for the OpenMP library of
  LLVM, while CTranslate2 and OpenBLAS use that of GCC. One program should not have both.
- **faster-whisper** and **sherpa-onnx**, as ready-made wheels from PyPI. Versions and checksums are in
  `wheels.txt`. sherpa-onnx has one wheel for each version of Python: a new Fedora with a new Python
  needs one more line there, and one more `Source` in `vaani-stt.spec`.

Everything else comes from Fedora. Fedora has no PyAV, which faster-whisper uses only to read audio
files. Vaani does not need that, so the package makes that import optional. faster-whisper also names
onnxruntime, for its own voice detection, which Vaani does not use either.

The packages above go into a private Python environment in `/usr/lib/vaani`, which also sees the
Python packages of Fedora, as in the Ubuntu package. The start script and the launcher are those of
the Ubuntu package, in `debian/`.

    ./fedora/build-source.sh 0.1.12 dist/rpm      # makes the source package (.src.rpm)

One source package serves every Fedora release. `.github/scripts/build_fedora_package.sh` builds the
package from it, and `.github/scripts/fresh_install.sh` tests it on a new Fedora.

Users get the package from [COPR](https://copr.fedorainfracloud.org/coprs/rudralabs/stable/), which builds
it itself. `copr-sources.sh` gives COPR the sources, and `.github/scripts/build_on_copr.sh` starts the build
for a release. The setup is on the wiki page "CI and Releases".
