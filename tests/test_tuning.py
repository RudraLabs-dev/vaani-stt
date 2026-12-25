"""The model and the threads are chosen from the measured speed; the user's own choice wins."""

import json

import pytest

from vaani import cli, config, models, paths, tuning
from vaani.config import ASRSettings


@pytest.fixture
def computer(monkeypatch, tmp_path):
    """A computer whose models, speed and size the test decides."""
    class Computer:
        downloaded = {"base"}
        timings = {2: 0.6, 4: 0.4, 8: 0.5}
        cpus = 8
        name = "Fast CPU x8"
        memory = 16e9
        disk = 100e9
        broken = ()  # models that cannot be downloaded

        def ensure(self, size, progress=None):
            if size in self.broken:
                raise OSError("no internet")
            self.downloaded = self.downloaded | {size}
            return f"/models/{size}"

    c = Computer()
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(models, "whisper_available", lambda size: size in c.downloaded)
    monkeypatch.setattr(models, "ensure_whisper", c.ensure)
    monkeypatch.setattr(tuning, "_cpu", lambda: c.name)
    monkeypatch.setattr(tuning, "_cpu_count", lambda: c.cpus)
    monkeypatch.setattr(tuning, "_time_phrase", lambda path, threads: c.timings[threads])
    monkeypatch.setattr(tuning.os, "sysconf", lambda key: 1 if key == "SC_PAGE_SIZE" else int(c.memory), raising=False)
    monkeypatch.setattr(tuning.shutil, "disk_usage", lambda path: type("U", (), {"free": c.disk}))
    return c


def test_a_fast_computer_gets_the_better_model(computer):
    result = tuning.measure()
    assert (result.model, result.threads, result.seconds) == ("small", 4, 0.4)
    assert tuning.load() == result
    auto = ASRSettings()
    assert tuning.wanted_model(auto) == "small" and tuning.threads(auto) == 4


@pytest.mark.parametrize("change", [
    {"timings": {2: 1.6, 4: 8.4, 8: 9.0}},  # slow
    {"memory": 2e9},
    {"disk": 1e9},
])
def test_other_computers_keep_the_fast_model(computer, change):
    for name, value in change.items():
        setattr(computer, name, value)
    assert tuning.measure().model == "base"


def test_disk_space_does_not_matter_if_the_model_is_there(computer):
    computer.disk = 0
    computer.downloaded = {"base", "small"}
    assert tuning.measure().model == "small"


def test_the_choice_of_the_user_wins(computer):
    tuning.measure()
    own = ASRSettings(offline_model="tiny", cpu_threads=3)
    assert tuning.wanted_model(own) == "tiny" and tuning.threads(own) == 3


def test_without_a_measurement(computer):
    auto = ASRSettings()
    assert tuning.wanted_model(auto) == "base" and tuning.threads(auto) == 0
    assert tuning.needed(auto)
    computer.downloaded = set()
    assert not tuning.needed(auto), "the base model is needed to measure"


def test_a_measurement_of_another_computer_does_not_count(computer):
    tuning.measure()
    assert not tuning.needed(ASRSettings())
    computer.name = "Old CPU x2"
    assert tuning.load() is None and tuning.needed(ASRSettings())


@pytest.mark.parametrize("content", ["", "[]", "{}", '{"model": "small"}', '{"other": 1}'])
def test_a_damaged_result_is_ignored(computer, content):
    tuning._file().write_text(content)
    assert tuning.load() is None


def test_the_fast_model_is_used_until_the_better_one_is_there(computer):
    tuning.measure()
    assert tuning.usable_model(ASRSettings()) == "base"
    computer.downloaded = {"base", "small"}
    assert tuning.usable_model(ASRSettings()) == "small"


@pytest.mark.parametrize("cpus, counts", [(1, [1]), (2, [2]), (4, [2, 4]), (6, [2, 4, 6]), (32, [2, 4, 8])])
def test_thread_counts_to_try(cpus, counts):
    assert tuning._thread_counts(cpus) == counts


# -- vaani download ---------------------------------------------------------
def test_download_takes_the_model_that_suits_the_computer(computer, capsys):
    computer.downloaded = set()
    cli._download_speech_models(config.Settings(), measure=False)
    assert computer.downloaded == {"base", "small"}
    assert "best model here: 'small'" in capsys.readouterr().out


def test_vaani_works_when_the_better_model_cannot_be_downloaded(computer, capsys):
    computer.broken = ("small",)
    cli._download_speech_models(config.Settings(), measure=False)
    assert "Vaani works with 'base' until then" in capsys.readouterr().out


def test_a_failed_download_of_the_only_model_is_an_error(computer):
    computer.downloaded = set()
    computer.broken = ("base",)
    with pytest.raises(OSError):
        cli._download_speech_models(config.Settings(), measure=False)


def test_an_upgrade_downloads_only_what_the_user_chose(computer):
    s = config.Settings()
    s.asr.offline_model = "base"
    cli._download_speech_models(s, measure=False)
    assert computer.downloaded == {"base"}
    assert json.loads(tuning._file().read_text())["threads"] == 4, "the threads were left on automatic"


def test_download_progress_counts_the_bar_that_is_ahead():
    tqdm = pytest.importorskip("tqdm").tqdm
    from types import SimpleNamespace

    class Silent(tqdm):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **{**kwargs, "disable": True})

    utils, seen = SimpleNamespace(disabled_tqdm=Silent), []
    with models._report_bytes(utils, lambda done, total: seen.append((done, total))):
        received, written = (utils.disabled_tqdm(total=100, unit="B") for _ in range(2))
        files = utils.disabled_tqdm(total=3, unit="it")
        received.update(40)
        written.update(10)
        files.update(1)
        written.update(60)
    assert [done for done, _ in seen] == [40, 40, 70]
    assert utils.disabled_tqdm is Silent
