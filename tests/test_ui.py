"""The windows, drawn into memory (see ``qapp`` in conftest.py)."""

from types import SimpleNamespace

import pytest

from vaani import audio, config, desktop, typer


def test_an_idle_voice_bar_does_not_keep_the_cpu_awake(qapp):
    from vaani.ui.overlay import VoiceBar

    bar = VoiceBar()
    moving = bar.mic._timer.isActive
    assert not moving()
    bar.set_state("listening")
    bar.set_level(-15.0, True)
    assert moving() and bar.mic.level == 1.0
    bar.set_state("sleeping")  # waits for the wake phrase: the microphone is on, but nothing moves
    bar.set_level(-15.0, True)
    assert not moving() and bar.mic.level == 0.0
    bar.set_busy(True)
    assert moving()
    bar.set_state("off")
    assert moving()  # the last phrase is still being recognised
    bar.set_busy(False)
    assert not moving()


def test_the_voice_bar_names_the_shortcut_as_people_write_it(qapp):
    from vaani.ui.overlay import VoiceBar

    bar = VoiceBar()
    bar.shortcut = "<Control><Super>h"
    bar.set_state("off")
    assert bar.status.text().endswith("press Ctrl+Super+H")


@pytest.fixture
def dialog(qapp, monkeypatch):
    from vaani.ui import settings_dialog

    monkeypatch.setattr(settings_dialog, "run_async", lambda work, done: done(work(), None))  # at once
    monkeypatch.setattr(audio, "list_input_devices", lambda _backend="auto": [])
    monkeypatch.setattr(typer, "backend_report", dict)
    monkeypatch.setattr(typer, "auto_backend", lambda: "xdotool")
    monkeypatch.setattr(desktop, "can_set_shortcut", lambda: True)
    monkeypatch.setattr(desktop, "registered_shortcut", lambda: "<Control><Super>h")
    engine = SimpleNamespace(add_tap=lambda _fn: None, remove_tap=lambda _fn: None)
    settings = config.Settings()
    settings.grammar.replacements = {"wani": "Vaani", "a b": "C&D", "x": "y"}
    window = settings_dialog.SettingsDialog(settings, engine)
    yield window
    window.done(0)


def test_settings_window_gives_back_what_it_got(dialog):
    assert dialog.collect() == dialog._original
    assert "&lt;Control&gt;&lt;Super&gt;h" in dialog.shortcut_note.text()


def test_languages_to_choose_from(dialog):
    from PySide6.QtWidgets import QCheckBox, QComboBox

    language = next(c for c in dialog.findChildren(QComboBox) if c.findData("hi") >= 0)
    boxes = {box.text(): box for box in dialog.findChildren(QCheckBox)}
    hindi, french = boxes[config.LANGUAGES["hi"]], boxes[config.LANGUAGES["fr"]]
    assert language.currentData() == "en"
    assert boxes[config.LANGUAGES["en"]].isChecked() and not hindi.isChecked()
    assert not hindi.isEnabled(), "only automatic detection uses the list"
    language.setCurrentIndex(language.findData("auto"))
    assert hindi.isEnabled()
    french.setChecked(True)
    assert dialog.collect().general.languages == ["en", "fr"]
    for name in config.LANGUAGES.values():
        if name in boxes:
            boxes[name].setChecked(False)
    assert dialog.collect().general.languages == config.default_languages(), "at least one language is needed"


def test_remove_selected_words(dialog):
    table = dialog.repl_table
    for row in (0, 2):
        table.selectionModel().select(table.model().index(row, 0), table.selectionModel().SelectionFlag.Select
                                      | table.selectionModel().SelectionFlag.Rows)
    dialog._remove_replacements()
    assert dialog.collect().grammar.replacements == {"a b": "C&D"}


def test_corrected_text_is_shown_as_it_is(dialog):
    dialog.grammar_in.setText("a <b> tag & more")
    dialog._test_grammar()
    assert "&lt;b&gt; tag &amp; more" in dialog.grammar_out.text()
