"""Copy the parts of PySide6 that Vaani uses: copy_pyside.py <folder of PySide6> <new folder>

The ready-made PySide6 also has Qt Quick, SQL, the Designer and more: two thirds of its size.
Those parts would also make the package depend on libraries that Vaani does not need.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

MODULES = ["QtCore", "QtGui", "QtWidgets"]
PLUGINS = [
    "iconengines/libqsvgicon.so",
    "imageformats/libqsvg.so",
    "platforminputcontexts/libcomposeplatforminputcontextplugin.so",
    "platforminputcontexts/libibusplatforminputcontextplugin.so",
    "platforms/libqminimal.so",
    "platforms/libqoffscreen.so",
    "platforms/libqwayland*.so",
    "platforms/libqxcb.so",
    "platformthemes/*",
    "wayland-decoration-client/*",
    "wayland-graphics-integration-client/*",
    "wayland-shell-integration/*",
    "xcbglintegrations/*",
]


def needed(file: Path) -> list[str]:
    out = subprocess.run(["readelf", "-d", str(file)], check=True, capture_output=True, text=True).stdout
    return re.findall(r"\(NEEDED\).*\[(.+)\]", out)


source, target = Path(sys.argv[1]), Path(sys.argv[2])
files = [*source.glob("*.py"), *source.glob("support/**/*.py"), *source.glob("libpyside6.abi3.so*")]
files += [source / f"{module}.abi3.so" for module in MODULES]
files += source.glob("Qt/translations/qtbase_*")
for pattern in PLUGINS:
    found = list(source.glob(f"Qt/plugins/{pattern}"))
    if not found:
        sys.exit(f"PySide6 has no {pattern}")
    files += found

# Of the libraries, those that the rest needs.
libraries = {path.name: path for path in source.glob("Qt/lib/*.so*")}
todo = [path for path in files if ".so" in path.name]
while todo:
    for name in needed(todo.pop()):
        library = libraries.pop(name, None)
        if library:
            files.append(library)
            todo.append(library)

for file in files:
    copy = target / file.relative_to(source)
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(file, copy)
