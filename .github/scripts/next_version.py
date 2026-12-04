#!/usr/bin/env python3
"""Choose the version number of the next automatic release.

The starting point is ``__version__`` in vaani/__init__.py. Releases are git
tags named ``vX.Y.Z``.

* If there is no release yet, or ``__version__`` is newer than every release,
  release ``__version__`` as it is. To start a new minor or major series, raise
  ``__version__`` (for example to 0.2.0) in a normal commit.
* Otherwise release the next patch after the newest release of the same X.Y
  series (0.1.0 -> 0.1.1 -> 0.1.2 ...).
* If ``__version__`` belongs to an older series than the newest release, stop
  with an error: raise ``__version__`` first.

Prints the version. With --write it also writes it into vaani/__init__.py so
the built package reports it (CI does this; never commit that change).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

INIT = Path(__file__).resolve().parents[2] / "vaani" / "__init__.py"
VERSION_LINE = re.compile(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"$', re.MULTILINE)
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def read_base() -> tuple[int, int, int]:
    m = VERSION_LINE.search(INIT.read_text(encoding="utf-8"))
    if not m:
        sys.exit(f'error: no line like __version__ = "X.Y.Z" in {INIT}')
    return int(m[1]), int(m[2]), int(m[3])


def released_versions() -> list[tuple[int, int, int]]:
    tags = subprocess.run(["git", "tag", "--list", "v*"], capture_output=True, text=True, check=True).stdout
    found = []
    for tag in tags.split():
        m = TAG.match(tag)
        if m:
            found.append((int(m[1]), int(m[2]), int(m[3])))
    return found


def next_version(base: tuple[int, int, int], released: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    if not released or base > max(released):
        return base
    newest = max(released)
    if base[:2] != newest[:2]:
        sys.exit(f"error: __version__ is {'.'.join(map(str, base))} but v{'.'.join(map(str, newest))} "
                 "is already released. Raise __version__ in vaani/__init__.py.")
    return newest[0], newest[1], newest[2] + 1


def main() -> None:
    version = ".".join(map(str, next_version(read_base(), released_versions())))
    if "--write" in sys.argv[1:]:
        text = INIT.read_text(encoding="utf-8")
        INIT.write_text(VERSION_LINE.sub(f'__version__ = "{version}"', text, count=1), encoding="utf-8")
    print(version)


if __name__ == "__main__":
    main()
