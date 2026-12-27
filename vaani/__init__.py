"""Vaani: hybrid offline/online voice typing for Linux."""

from importlib.metadata import PackageNotFoundError, version

try:
    # Set when the package is built, from the git tag (see [tool.setuptools_scm] in pyproject.toml).
    __version__ = version("vaani-stt")
except PackageNotFoundError:  # run from the source folder without installing
    __version__ = "0+unknown"

APP_NAME = "Vaani"
# Flathub-style id for github.com/RudraLabs-dev/vaani-stt ("-" becomes "_").
APP_ID = "io.github.RudraLabs_dev.vaani_stt"
SAMPLE_RATE = 16000
