#!/usr/bin/env python3
"""Choose the version number of the next automatic release.

The starting point is ``minimum_version`` in pyproject.toml. Releases are git
tags named ``vX.Y.Z``.

* If there is no release yet, or ``minimum_version`` is newer than every
  release, release ``minimum_version`` as it is. To start a new minor or major series, raise
  ``minimum_version`` (for example to 0.2.0) in a normal commit.
* Otherwise release the next patch after the newest release of the same X.Y
  series (0.1.0 -> 0.1.1 -> 0.1.2 ...).
* If ``minimum_version`` belongs to an older series than the newest release, stop
  with an error: raise ``minimum_version`` first.

Prints the version. CI builds the package with this number, tests that package,
and creates the tag when the release has been approved.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
VERSION_LINE = re.compile(r'^minimum_version = "(\d+)\.(\d+)\.(\d+)"$', re.MULTILINE)
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def read_base() -> tuple[int, int, int]:
    m = VERSION_LINE.search(PYPROJECT.read_text(encoding="utf-8"))
    if not m:
        sys.exit(f'error: no line like minimum_version = "X.Y.Z" in {PYPROJECT}')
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
        sys.exit(f"error: minimum_version is {'.'.join(map(str, base))} but v{'.'.join(map(str, newest))} "
                 "is already released. Raise minimum_version in pyproject.toml.")
    return newest[0], newest[1], newest[2] + 1


def main() -> None:
    print(".".join(map(str, next_version(read_base(), released_versions()))))


if __name__ == "__main__":
    main()
