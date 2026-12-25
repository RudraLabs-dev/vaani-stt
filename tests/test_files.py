"""Files that must never be left half-written: settings, voice print, panel settings, models."""

import os
import stat
import tarfile

import pytest

from vaani import config, models, paths


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_a_new_file_belongs_only_to_its_owner(tmp_path):
    file = tmp_path / "new" / "token"
    paths.write_file(file, "secret")
    assert file.read_text() == "secret" and mode(file) == 0o600


def test_an_existing_file_keeps_its_permissions(tmp_path):
    file = tmp_path / "panel.conf"
    file.write_text("old")
    file.chmod(0o644)
    paths.write_file(file, "नया")
    assert file.read_text(encoding="utf-8") == "नया" and mode(file) == 0o644
    paths.write_file(file, b"private", private=True)
    assert file.read_bytes() == b"private" and mode(file) == 0o600


def test_a_link_stays_a_link(tmp_path):
    (tmp_path / "dotfiles").mkdir()
    real = tmp_path / "dotfiles" / "panel.conf"
    real.write_text("old")
    link = tmp_path / "panel.conf"
    link.symlink_to(real)
    paths.write_file(link, "new")
    assert link.is_symlink() and real.read_text() == "new"


def test_a_failed_write_leaves_the_old_file(tmp_path, monkeypatch):
    file = tmp_path / "settings.json"
    file.write_text("old")

    def full(*_args):
        raise OSError("No space left on device")

    monkeypatch.setattr(os, "replace", full)
    with pytest.raises(OSError, match="No space"):
        paths.write_file(file, "new")
    assert file.read_text() == "old" and list(tmp_path.iterdir()) == [file]


def test_settings_with_api_keys_are_private(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    settings = config.Settings()
    settings.grammar.claude_api_key = "sk-test"
    config.save(settings)
    assert mode(paths.config_file()) == 0o600
    assert config.load() == settings


def _archive(path, files):
    with tarfile.open(path, "w:bz2") as tar:
        for name in files:
            source = path.parent / "source"
            source.write_text(name)
            tar.add(source, arcname=name)


def test_model_archive_gets_its_name_only_when_it_is_complete(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    folder = models.MODELS["voxlock"].path
    folder.mkdir(parents=True)
    (folder / "half").write_text("left from an extraction that broke off")
    archive = tmp_path / "voxlock.tar.bz2"
    _archive(archive, [f"{folder.name}/enroll.onnx", f"{folder.name}/chunk_int8.onnx"])

    def broken(*_args, **_kwargs):
        raise OSError("No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(tarfile.TarFile, "extractall", broken)
        with pytest.raises(OSError, match="No space"):
            models._extract(archive, folder)
    assert not models.is_available("voxlock")

    models._extract(archive, folder)
    assert models.is_available("voxlock")
    assert sorted(f.name for f in folder.iterdir()) == ["chunk_int8.onnx", "enroll.onnx"]
    assert [f.name for f in folder.parent.iterdir()] == [folder.name]  # no temporary folder is left


def test_archive_with_something_else_inside(tmp_path):
    archive = tmp_path / "other.tar.bz2"
    _archive(archive, ["readme.txt"])
    models._extract(archive, tmp_path / "model")
    assert not (tmp_path / "model").exists()
