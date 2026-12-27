"""`vaani --version`, and the numbers that releases and installs from source get."""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

import vaani
from vaani import cli

ROOT = Path(__file__).resolve().parent.parent
# CI sets this to the number of the release it is about to publish.
RELEASE = os.environ.get("VAANI_RELEASE_VERSION")


def test_command_prints_the_version_of_the_installed_package(capsys):
    with pytest.raises(SystemExit) as done:
        cli.main(["--version"])
    assert done.value.code == 0
    assert capsys.readouterr().out == f"Vaani {version('vaani-stt')}\n"


@pytest.mark.skipif(not RELEASE, reason="only for the package that CI is about to release")
def test_release_reports_its_own_number():
    command = Path(sys.executable).with_name("vaani")
    done = subprocess.run([command, "--version"], capture_output=True, text=True, check=True, timeout=60)
    assert done.stdout == f"Vaani {RELEASE}\n"
    # The tests ran with the built package, not with the source folder next to them.
    assert not Path(vaani.__file__).is_relative_to(ROOT / "vaani")


# --- An install from source: the version comes from the tag ---

@pytest.fixture
def repo(tmp_path):
    """A repository with this project's version settings, released once as v1.2.3."""
    pytest.importorskip("setuptools_scm")
    if not shutil.which("git"):
        pytest.skip("needs git")
    folder = tmp_path / "repo"
    folder.mkdir()
    for file in ("pyproject.toml", ".git_archival.txt", ".gitattributes"):
        shutil.copy(ROOT / file, folder)

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", *args], cwd=folder, check=True, capture_output=True, timeout=60)

    git("init", "--object-format=sha256")  # like the real repository
    git("add", "-A")
    git("commit", "-m", "first")
    git("tag", "v1.2.3")
    return folder, git


def built_version(folder):
    """What the installer would build there. Another version set for CI must not get in the way."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("SETUPTOOLS_SCM_PRETEND")}
    done = subprocess.run([sys.executable, "-m", "setuptools_scm"], cwd=folder, env=env, capture_output=True,
                          text=True, check=True, timeout=60)
    return done.stdout.strip()


def test_source_install_on_a_tag_has_the_number_of_the_tag(repo):
    folder, _git = repo
    assert built_version(folder) == "1.2.3"


def test_source_install_after_a_tag_names_the_release_and_the_commit(repo):
    folder, git = repo
    git("commit", "--allow-empty", "-m", "second")
    assert re.fullmatch(r"1\.2\.3\+g[0-9a-f]+", built_version(folder))


def test_source_archive_of_a_tag_has_the_number_of_the_tag(repo, tmp_path):
    folder, git = repo
    git("archive", "--format=zip", f"--output={tmp_path / 'source.zip'}", "v1.2.3")
    unpacked = tmp_path / "unpacked"
    shutil.unpack_archive(tmp_path / "source.zip", unpacked)
    assert built_version(unpacked) == "1.2.3"


def test_source_without_git_and_tags_can_still_be_installed(repo):
    folder, _git = repo
    shutil.rmtree(folder / ".git")
    assert built_version(folder) == "0+unknown"


# --- The number of the next release ---

@pytest.fixture(scope="module")
def chooser():
    script = ROOT / ".github/scripts/next_version.py"
    if not script.exists():
        pytest.skip("only in the repository")
    spec = importlib.util.spec_from_file_location("next_version", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("minimum, released, chosen", [
    ((0, 1, 0), [], (0, 1, 0)),
    ((0, 1, 0), [(0, 1, 0)], (0, 1, 1)),
    ((0, 1, 0), [(0, 1, 2), (0, 1, 10), (0, 1, 9)], (0, 1, 11)),
    ((0, 2, 0), [(0, 1, 6)], (0, 2, 0)),
    ((0, 2, 0), [(0, 1, 6), (0, 2, 0)], (0, 2, 1)),
])
def test_next_release_number(chooser, minimum, released, chosen):
    assert chooser.next_version(minimum, released) == chosen


def test_next_release_number_is_never_from_an_older_series(chooser):
    with pytest.raises(SystemExit, match="minimum_version"):
        chooser.next_version((0, 1, 0), [(0, 2, 3)])


def test_minimum_version_is_read_from_pyproject(chooser):
    assert len(chooser.read_base()) == 3
