"""The Settings window: every option of :mod:`vaani.config`, grouped in tabs."""

from __future__ import annotations

import html
import time
from typing import Any, Callable, Optional

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
    QWidget,
)

from .. import SAMPLE_RATE, audio, config, desktop, models, speaker, tuning, typer
from ..config import Settings
from .tasks import run_async


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    label.setStyleSheet("color: palette(placeholder-text); font-size: 12px;")
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)  # wrap to the column width
    return label


def _scroll(page: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidget(page)
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


class SettingsDialog(QDialog):
    saved = Signal(object)  # Settings
    enroll_requested = Signal()

    def __init__(self, settings: Settings, engine, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Vaani Settings")
        self.setMinimumSize(720, 560)
        self.engine = engine
        self._bindings: list[tuple[str, str, Callable[[], Any], Callable[[Any], None]]] = []
        self._mic_tap: Optional[Callable[[np.ndarray], None]] = None
        self._mic_level = -100.0
        self._original = settings.copy()
        self._previewed = False  # "Test typing" pushed unsaved settings to the engine

        tabs = QTabWidget()
        tabs.addTab(_scroll(self._general_tab()), "General")
        tabs.addTab(_scroll(self._speech_tab()), "Speech")
        tabs.addTab(_scroll(self._audio_tab()), "Audio && noise")
        tabs.addTab(_scroll(self._voice_tab()), "My voice")
        tabs.addTab(_scroll(self._wake_tab()), "Wake word")
        tabs.addTab(_scroll(self._grammar_tab()), "Grammar")
        tabs.addTab(_scroll(self._typing_tab()), "Typing")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            lambda: self._load(Settings()))

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._refresh_meters)
        self._timer.start(80)
        self._load(settings)

    # ------------------------------------------------------------------
    # Binding helpers: each widget is tied to settings.<section>.<key>
    # ------------------------------------------------------------------
    def _bind(self, section: str, key: str, get: Callable[[], Any], set_: Callable[[Any], None]) -> None:
        self._bindings.append((section, key, get, set_))

    def _combo(self, section: str, key: str, choices: dict[str, str], editable: bool = False) -> QComboBox:
        w = QComboBox()
        w.setEditable(editable)
        for value, label in choices.items():
            w.addItem(label, value)

        def set_(v: Any) -> None:
            idx = w.findData(v)
            if idx >= 0:
                w.setCurrentIndex(idx)
            elif editable:
                w.setEditText(str(v))

        def get() -> Any:
            if editable:
                text = w.currentText().strip()
                idx = w.findText(text)
                return w.itemData(idx) if idx >= 0 else text
            return w.currentData()

        self._bind(section, key, get, set_)
        return w

    def _check(self, section: str, key: str, label: str) -> QCheckBox:
        w = QCheckBox(label)
        self._bind(section, key, w.isChecked, w.setChecked)
        return w

    def _int(self, section: str, key: str, lo: int, hi: int, suffix: str = "", special: str = "") -> QSpinBox:
        w = QSpinBox()
        w.setRange(lo, hi)
        if suffix:
            w.setSuffix(suffix)
        if special:
            w.setSpecialValueText(special)
        self._bind(section, key, w.value, w.setValue)
        return w

    def _float(self, section: str, key: str, lo: float, hi: float, step: float = 0.05, decimals: int = 2,
               suffix: str = "") -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(lo, hi)
        w.setSingleStep(step)
        w.setDecimals(decimals)
        if suffix:
            w.setSuffix(suffix)
        self._bind(section, key, w.value, w.setValue)
        return w

    def _line(self, section: str, key: str, placeholder: str = "", password: bool = False) -> QLineEdit:
        w = QLineEdit()
        w.setPlaceholderText(placeholder)
        if password:
            w.setEchoMode(QLineEdit.EchoMode.Password)
        self._bind(section, key, lambda: w.text().strip(), w.setText)
        return w

    def _load(self, s: Settings) -> None:
        self._base = s.copy()  # keeps options that have no widget (e.g. hand-edited ones)
        for section, key, _get, set_ in self._bindings:
            set_(getattr(getattr(s, section), key))
        self._refresh_voice_status()
        self._update_shortcut_note()

    def collect(self) -> Settings:
        s = self._base.copy()
        for section, key, get, _set in self._bindings:
            setattr(getattr(s, section), key, get())
        return s

    # ------------------------------------------------------------------
    # Tabs
    # ------------------------------------------------------------------
    def _general_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.addRow("Mode", self._combo("general", "mode", config.MODES))
        form.addRow("", _note("Offline keeps all audio on this computer. Hybrid uses the online services "
                              "below when they are configured and reachable, and falls back to offline "
                              "automatically."))
        language = self._combo("general", "language", config.LANGUAGES)
        form.addRow("Language", language)
        spoken = self._language_checks()
        language.currentIndexChanged.connect(lambda: spoken.setEnabled(language.currentData() == "auto"))
        form.addRow("I speak", spoken)
        form.addRow("", _note("If you speak more than one language, choose Auto-detect above and tick each of "
                              "them here. Fewer languages mean fewer mistakes. Letters of other languages "
                              "are never typed."))

        self.hotkey = self._line("general", "hotkey", "<Control><Super>h")
        apply_btn = QPushButton("Apply shortcut")
        apply_btn.clicked.connect(self._apply_shortcut)
        row = QHBoxLayout()
        row.addWidget(self.hotkey, 1)
        row.addWidget(apply_btn)
        form.addRow("Keyboard shortcut", row)
        self.shortcut_note = _note("")
        self.hotkey.textChanged.connect(self._update_shortcut_note)
        form.addRow("", self.shortcut_note)

        form.addRow("Voice bar", self._combo("general", "overlay", config.OVERLAY_MODES))
        form.addRow("Stop after silence", self._int("general", "auto_stop_silence_sec", 0, 3600, " s", "Never"))
        form.addRow("", self._check("general", "sounds", "Play a chime when listening starts and stops"))
        form.addRow("", self._check("general", "notifications", "Show desktop notifications"))
        form.addRow("", self._check("general", "preload_models", "Load speech models at startup (faster first phrase)"))
        form.addRow("", self._check("general", "start_on_login", "Start Vaani when I log in"))
        return w

    def _language_checks(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 0, 0, 0)
        boxes = {code: QCheckBox(name) for code, name in config.LANGUAGES.items() if code != "auto"}
        for i, box in enumerate(boxes.values()):
            grid.addWidget(box, i // 4, i % 4)

        def set_(codes: list[str]) -> None:
            for code, box in boxes.items():
                box.setChecked(code in codes)

        self._bind("general", "languages",
                   lambda: [c for c, box in boxes.items() if box.isChecked()] or config.default_languages(), set_)
        return w

    def _speech_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        offline = QGroupBox("Offline recognition (Whisper on this computer)")
        f = QFormLayout(offline)
        self.model_combo = self._combo("asr", "offline_model", config.WHISPER_MODELS)
        dl = QPushButton("Download")
        dl.clicked.connect(self._download_model)
        self.model_status = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.model_combo, 1)
        row.addWidget(dl)
        f.addRow("Model", row)
        f.addRow("", self.model_status)
        self.model_combo.currentIndexChanged.connect(self._refresh_model_status)
        f.addRow("Beam size", self._int("asr", "beam_size", 1, 5))
        f.addRow("CPU threads", self._int("asr", "cpu_threads", 0, 32, special="Automatic"))
        f.addRow("", _note("Bigger models and beams are more accurate but slower: “small” takes 3 to 4 times "
                           "as long as “base”. For Hindi in Devanagari you need “small” or bigger; “base” "
                           "mostly writes Hindi in Roman letters."))
        vocab = QPlainTextEdit()
        vocab.setPlaceholderText("Names and terms you use often, e.g.: Kubernetes, Gaurav, Bengaluru, PostgreSQL")
        vocab.setMaximumHeight(60)
        self._bind("asr", "vocabulary", lambda: vocab.toPlainText().strip(), vocab.setPlainText)
        f.addRow("My vocabulary", vocab)

        online = QGroupBox("Online recognition (used in Online and Hybrid modes)")
        g = QFormLayout(online)
        provider = self._combo("asr", "online_provider", config.ONLINE_ASR_PROVIDERS)
        g.addRow("Provider", provider)
        g.addRow("API key", self._line("asr", "online_api_key", "or set GROQ_API_KEY / OPENAI_API_KEY", password=True))
        g.addRow("Base URL", self._line("asr", "online_base_url", "provider default"))
        g.addRow("Model", self._line("asr", "online_model", "provider default"))
        g.addRow("Timeout", self._float("asr", "online_timeout_sec", 2, 60, 1, 0, " s"))
        g.addRow("", _note("Audio of each phrase is sent to the provider. Your voice print never is."))

        layout.addWidget(offline)
        layout.addWidget(online)
        layout.addStretch(1)
        return w

    def _audio_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        self.backend_combo = self._combo("audio", "backend", config.AUDIO_BACKENDS)
        form.addRow("Audio system", self.backend_combo)
        try:
            auto = audio.resolve_backend("auto")
            label = config.AUDIO_BACKENDS.get(auto, auto).split(",")[0]
            server = audio.sound_server() or "unknown"
            form.addRow("", _note(f"Sound server: {server}. Automatic uses <b>{label}</b> here."))
        except RuntimeError as exc:
            form.addRow("", _note(f"⚠ {exc}"))
        self.device_combo = QComboBox()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._fill_devices)
        row = QHBoxLayout()
        row.addWidget(self.device_combo, 1)
        row.addWidget(refresh)
        form.addRow("Microphone", row)
        self._fill_devices()
        self.backend_combo.currentIndexChanged.connect(self._fill_devices)

        def set_device(value: str) -> None:
            idx = self.device_combo.findData(value)
            self.device_combo.setCurrentIndex(max(0, idx))

        self._bind("audio", "device", lambda: self.device_combo.currentData() or "", set_device)

        self.mic_meter = QProgressBar()
        self.mic_meter.setRange(0, 100)
        self.mic_meter.setFormat("")
        test = QPushButton("Test microphone")
        test.setCheckable(True)
        test.toggled.connect(self._toggle_mic_test)
        row = QHBoxLayout()
        row.addWidget(self.mic_meter, 1)
        row.addWidget(test)
        form.addRow("Level", row)

        form.addRow("Noise suppression", self._combo("audio", "noise_suppression", config.NOISE_LEVELS))
        form.addRow("", _note("Removes fans, traffic, keyboard clicks and other background noise in real "
                              "time, before speech detection. Runs offline."))
        form.addRow("Speech detection threshold", self._float("audio", "vad_threshold", 0.1, 0.95))
        form.addRow("", _note("Raise it if background sounds start phrases; lower it if quiet speech is missed."))
        form.addRow("Pause that ends a phrase", self._int("audio", "end_silence_ms", 200, 3000, " ms"))
        form.addRow("Longest phrase", self._int("audio", "max_phrase_sec", 5, 60, " s"))
        form.addRow("", self._check("audio", "normalize_volume", "Even out loud/quiet speech"))
        return w

    def _voice_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        self.voice_status = QLabel()
        self.voice_status.setWordWrap(True)
        enroll = QPushButton("Register my voice…")
        enroll.clicked.connect(self.enroll_requested)
        delete = QPushButton("Delete my voice data")
        delete.clicked.connect(self._delete_voice)
        row = QHBoxLayout()
        row.addWidget(enroll)
        row.addWidget(delete)
        row.addStretch(1)

        box = QGroupBox("Only listen to my voice")
        form = QFormLayout(box)
        form.addRow(self._check("speaker", "verify", "Ignore phrases spoken by other people"))
        form.addRow("Match threshold", self._float("speaker", "threshold", 0.1, 0.9))
        form.addRow("", _note("Higher = stricter. If your own phrases are ignored, lower it; if other people "
                              "get typed, raise it. Use “Test” to see your score."))
        form.addRow(self._check("speaker", "isolate", "Remove other voices from my speech (voice isolation)"))
        form.addRow("", _note("Uses VoxLock (~70 MB model). It cleans up speech when someone talks over "
                              "you, but adds about 0.5 s of processing per second of speech on a 4-core CPU."))
        self.voice_test_btn = QPushButton("Test: say a sentence (4 s)")
        self.voice_test_btn.clicked.connect(self._test_voice)
        self.voice_test_result = QLabel()
        row2 = QHBoxLayout()
        row2.addWidget(self.voice_test_btn)
        row2.addWidget(self.voice_test_result, 1)
        form.addRow(row2)

        layout.addWidget(self.voice_status)
        layout.addLayout(row)
        layout.addWidget(box)
        layout.addWidget(_note("Privacy: the voice print and voice sample are stored only in "
                               "~/.local/share/vaani/voice (readable by you only) and are never uploaded."))
        layout.addStretch(1)
        return w

    def _wake_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.addRow(self._check("wake", "enabled", "Start voice typing when I say the wake phrase"))
        form.addRow("Wake phrase", self._line("wake", "phrase", "wake up"))
        form.addRow("Stop phrase", self._line("wake", "stop_phrase", "stop listening"))
        form.addRow("Match tolerance", self._float("wake", "sensitivity", 0.5, 0.99))
        form.addRow("", _note("Lower = triggers more easily (and more false alarms)."))
        form.addRow("Wake model", self._combo("wake", "model", {
            k: config.WHISPER_MODELS[k] for k in ("tiny", "base", "small")}))
        form.addRow("", _note("While waiting for the wake phrase the microphone stays on, but audio is only "
                              "processed locally in memory and never stored or sent. Combine with “Only "
                              "listen to my voice” so other people can't wake it. You can say "
                              "“wake up, …” and keep talking: the rest is typed."))
        return w

    def _grammar_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        top = QFormLayout()
        top.addRow(self._check("grammar", "enabled", "Auto-correct grammar"))
        top.addRow("Engine", self._combo("grammar", "engine", config.GRAMMAR_ENGINES))
        top.addRow("", _note("Automatic sends your text online only to Claude, and only after you set Claude up. "
                             "The public LanguageTool server is used only if you choose LanguageTool."))
        top.addRow("Style", self._combo("grammar", "style", config.GRAMMAR_STYLES))
        layout.addLayout(top)

        rules = QGroupBox("Built-in rules (always on, offline)")
        rl = QVBoxLayout(rules)
        for key, label in [("auto_capitalize", "Capitalise sentences and “I”"),
                           ("end_punctuation", "Add a full stop / question mark at the end of sentences"),
                           ("remove_fillers", "Remove fillers (um, uh, hmm)"),
                           ("spoken_punctuation", "Spoken punctuation: say “comma”, “full stop”, “question mark”, "
                                                  "“new line”"),
                           ("voice_commands", "Voice commands: “delete that”, “new paragraph”, “press enter”, "
                                              "“stop listening”")]:
            rl.addWidget(self._check("grammar", key, label))
        layout.addWidget(rules)

        eng = QGroupBox("Engines")
        f = QFormLayout(eng)
        f.addRow("Claude model", self._combo("grammar", "claude_model", {
            "claude-opus-5-5": "Claude Opus 5.5 (default, best)",
            "claude-sonnet-5-5": "Claude Sonnet 5.5",
            "claude-haiku-5-5": "Claude Haiku 5.5 (fastest, cheapest)",
        }, editable=True))
        f.addRow("Claude API key", self._line("grammar", "claude_api_key",
                                               "empty = ANTHROPIC_API_KEY or `ant auth login`", password=True))
        f.addRow("LanguageTool server", self._line("grammar", "languagetool_url", "https://api.languagetool.org/v2"))
        f.addRow("", self._check("grammar", "languagetool_spelling", "Let LanguageTool change spelling too"))
        f.addRow("Ollama server", self._line("grammar", "ollama_url", "http://localhost:11434"))
        f.addRow("Ollama model", self._line("grammar", "ollama_model", "llama3.2"))
        layout.addWidget(eng)

        repl = QGroupBox("My words: always type these the way I want")
        rl2 = QVBoxLayout(repl)
        self.repl_table = QTableWidget(0, 2)
        self.repl_table.setHorizontalHeaderLabels(["When it hears", "Type"])
        self.repl_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.repl_table.verticalHeader().hide()
        self.repl_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.repl_table.setMinimumHeight(110)
        add = QPushButton("Add")
        add.clicked.connect(lambda: self._add_replacement("", ""))
        rem = QPushButton("Remove")
        rem.clicked.connect(self._remove_replacements)
        brow = QHBoxLayout()
        brow.addWidget(add)
        brow.addWidget(rem)
        brow.addStretch(1)
        rl2.addWidget(self.repl_table)
        rl2.addLayout(brow)
        self._bind("grammar", "replacements", self._get_replacements, self._set_replacements)
        layout.addWidget(repl)

        test = QGroupBox("Try it")
        tl = QHBoxLayout(test)
        self.grammar_in = QLineEdit("i has went to the market yesterday and buyed apple")
        go = QPushButton("Correct")
        go.clicked.connect(self._test_grammar)
        self.grammar_out = QLabel()
        self.grammar_out.setWordWrap(True)
        col = QVBoxLayout()
        row = QHBoxLayout()
        row.addWidget(self.grammar_in, 1)
        row.addWidget(go)
        col.addLayout(row)
        col.addWidget(self.grammar_out)
        tl.addLayout(col)
        layout.addWidget(test)
        return w

    def _typing_tab(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        report = typer.backend_report()
        choices = {k: (v + ("" if k == "auto" or report.get(k) else "  — not available here"))
                   for k, v in config.OUTPUT_METHODS.items()}
        form.addRow("Typing method", self._combo("output", "method", choices))
        form.addRow("", _note(f"Automatic uses <b>{typer.auto_backend()}</b> on this "
                              f"{typer.session_type()} session. If your desktop asks whether Vaani may "
                              f"control the keyboard, tick “remember” so it doesn't ask again."))
        form.addRow("Paste shortcut", self._combo("output", "paste_shortcut", config.PASTE_SHORTCUTS))
        form.addRow("", _note("Hindi and other non-keyboard characters are pasted via the clipboard "
                              "(previous clipboard text is restored). Terminals usually need Ctrl+Shift+V."))
        form.addRow("", self._check("output", "trailing_space", "Add a space after each phrase"))
        form.addRow("Delay between keys", self._int("output", "key_delay_ms", 0, 50, " ms"))
        test = QPushButton("Test typing (click into a text box within 3 s)")
        test.clicked.connect(self._test_typing)
        self.typing_status = QLabel()
        form.addRow(test)
        form.addRow("", self.typing_status)
        return w

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _fill_devices(self) -> None:
        current = self.device_combo.currentData()
        self.device_combo.clear()
        self.device_combo.addItem("System default", "")
        for dev_id, label in audio.list_input_devices(self.backend_combo.currentData() or "auto"):
            self.device_combo.addItem(label, dev_id)
        if current:
            self.device_combo.setCurrentIndex(max(0, self.device_combo.findData(current)))

    def _refresh_model_status(self) -> None:
        choice = self.model_combo.currentData()
        if choice:
            size = self._model_size()
            name = f"Here this is “{size}”. " if choice == "auto" else ""
            self.model_status.setText(name + ("✔ Downloaded" if models.whisper_available(size)
                                              else "Not downloaded yet. It downloads by itself after you save."))

    def _model_size(self) -> str:
        return tuning.wanted_model(config.ASRSettings(offline_model=self.model_combo.currentData()))

    def _download_model(self) -> None:
        size = self._model_size()
        self.model_status.setText(f"Downloading '{size}'… this can take a few minutes.")

        def show(_path, error) -> None:
            if error:
                self.model_status.setText(f"Download failed: {error}")
            else:
                self._refresh_model_status()

        run_async(lambda: models.ensure_whisper(size), show)

    def _refresh_voice_status(self) -> None:
        if speaker.is_enrolled():
            vp = speaker.VoicePrint.load()
            n = len(vp.embeddings) if vp else 0
            self.voice_status.setText(f"✔ Your voice is registered ({n} recordings).")
        else:
            self.voice_status.setText("Your voice is not registered yet. Register it to use “Only listen to "
                                      "my voice” and voice isolation.")

    def _delete_voice(self) -> None:
        if QMessageBox.question(self, "Delete voice data", "Delete your voice print and voice sample?") \
                == QMessageBox.StandardButton.Yes:
            speaker.delete_enrollment()
            self.engine.reload_voice()
            self._refresh_voice_status()

    def _toggle_mic_test(self, on: bool) -> None:
        if on and self._mic_tap is None:
            self._mic_tap = lambda chunk: setattr(self, "_mic_level", audio.rms_db(chunk))
            self.engine.add_tap(self._mic_tap)
        elif not on and self._mic_tap is not None:
            self.engine.remove_tap(self._mic_tap)
            self._mic_tap = None
            self._mic_level = -100.0

    def _refresh_meters(self) -> None:
        self.mic_meter.setValue(int(max(0.0, min(1.0, (self._mic_level + 60.0) / 50.0)) * 100))

    def _test_voice(self) -> None:
        if not speaker.is_enrolled():
            self.voice_test_result.setText("Register your voice first.")
            return
        chunks: list[np.ndarray] = []
        self.engine.add_tap(chunks.append)
        self.voice_test_btn.setEnabled(False)
        self.voice_test_result.setText("Listening… say a sentence.")
        start = time.monotonic()

        def finish() -> None:
            self.engine.remove_tap(chunks.append)
            take = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
            threshold = self.collect().speaker.threshold
            self.voice_test_result.setText("Checking…")

            def score():
                if len(take) < SAMPLE_RATE:
                    raise ValueError("no audio recorded")
                return speaker.SpeakerVerifier().verify(audio.normalize(take), threshold)

            def show(result, error) -> None:
                self.voice_test_btn.setEnabled(True)
                if error:
                    self.voice_test_result.setText(f"Test failed: {error}")
                else:
                    ok, s = result
                    self.voice_test_result.setText(
                        f"Match {s:.2f} (threshold {threshold:.2f}) → {'✔ accepted' if ok else '✘ would be ignored'}")

            run_async(score, show)

        QTimer.singleShot(int(4000 - (time.monotonic() - start) * 1000), finish)

    def _get_replacements(self) -> dict:
        out = {}
        for r in range(self.repl_table.rowCount()):
            a, b = self.repl_table.item(r, 0), self.repl_table.item(r, 1)
            if a and b and a.text().strip():
                out[a.text().strip()] = b.text()
        return out

    def _set_replacements(self, value: dict) -> None:
        self.repl_table.setRowCount(0)
        for k, v in value.items():
            self._add_replacement(k, v)

    def _add_replacement(self, spoken: str, written: str) -> None:
        r = self.repl_table.rowCount()
        first = QTableWidgetItem(spoken)
        self.repl_table.insertRow(r)
        self.repl_table.setItem(r, 0, first)
        self.repl_table.setItem(r, 1, QTableWidgetItem(written))
        if not spoken:
            self.repl_table.editItem(first)

    def _remove_replacements(self) -> None:
        rows = [index.row() for index in self.repl_table.selectionModel().selectedRows()]
        for r in sorted(rows, reverse=True):  # from below, so that the other numbers stay right
            self.repl_table.removeRow(r)

    def _test_grammar(self) -> None:
        from ..grammar import GrammarCorrector

        s = self.collect()
        text = self.grammar_in.text()
        self.grammar_out.setText("Correcting…")
        corrector = GrammarCorrector(s)

        def show(result, error) -> None:
            if error:
                self.grammar_out.setText(f"Failed: {error}")
                return
            fixed, engine = result
            extra = f"  (note: {corrector.last_error})" if corrector.last_error and engine == "rules" else ""
            self.grammar_out.setText(f"<b>{html.escape(fixed)}</b><br>"
                                     f"<small>engine: {html.escape(engine + extra)}</small>")

        run_async(lambda: corrector.correct(text, ""), show)

    def _test_typing(self) -> None:
        self.engine.apply_settings(self.collect())
        self._previewed = True
        self.typing_status.setText("Typing in 3 s… click into a text box now.")

        def type_now() -> None:
            self.engine.type_text_async("Hello from Vaani! नमस्ते ")
            self.typing_status.setText("Sent. If nothing appeared, see “Troubleshooting” in the README.")

        QTimer.singleShot(3000, type_now)

    def _update_shortcut_note(self) -> None:
        if desktop.can_set_shortcut():
            current = desktop.registered_shortcut()
            text = (f"Registered on your desktop: <b>{html.escape(current)}</b>" if current else
                    "Not registered yet: click “Apply shortcut”.")
        else:
            text = "Your desktop needs this set once by hand: " + html.escape(
                desktop.shortcut_help(self.hotkey.text().strip() or "<Control><Super>h"))
        self.shortcut_note.setText(text)

    def _apply_shortcut(self) -> None:
        binding = self.hotkey.text().strip()
        if not desktop.can_set_shortcut():
            QMessageBox.information(self, "Keyboard shortcut",
                                    "Vaani cannot set the shortcut by itself on this desktop. Add it "
                                    "once by hand:\n\n" + desktop.shortcut_help(binding))
            return
        conflicts = desktop.shortcut_conflicts(binding)
        if conflicts and QMessageBox.question(
                self, "Shortcut in use", f"{binding} is already used by:\n{chr(10).join(conflicts)}\n\nUse it anyway?"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            desktop.register_shortcut(binding)
            self._update_shortcut_note()
        except Exception as exc:
            QMessageBox.warning(self, "Keyboard shortcut", f"Could not set the shortcut: {exc}")

    def _save(self) -> None:
        s = self.collect()
        try:
            config.save(s)
            desktop.set_autostart(s.general.start_on_login)
        except OSError as exc:
            QMessageBox.warning(self, "Settings", f"Could not save settings: {exc}")
            return
        self.saved.emit(s)
        self.accept()

    def done(self, result: int) -> None:  # noqa: D401
        self._toggle_mic_test(False)
        self._timer.stop()
        if self._previewed and result != QDialog.DialogCode.Accepted:
            self.engine.apply_settings(self._original)  # cancelled: undo the preview
        super().done(result)

    def showEvent(self, e) -> None:  # noqa: N802
        self._refresh_model_status()
        self._refresh_voice_status()
        super().showEvent(e)
