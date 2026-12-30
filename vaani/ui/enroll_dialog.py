"""Guided voice registration: read a few sentences, build the voice print."""

from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
)

from .. import SAMPLE_RATE, audio, speaker
from .tasks import run_async

RECORD_SECONDS = 6.0


class EnrollDialog(QDialog):
    enrolled = Signal(bool)  # True = also switch on "only my voice"

    def __init__(self, engine, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle("Register your voice")
        self.setMinimumWidth(560)
        self._takes: list[np.ndarray] = []
        self._chunks: list[np.ndarray] = []
        self._level_db = -100.0
        self._recording = False
        self._started = 0.0
        self._index = 0

        intro = QLabel(
            "Read each sentence aloud in your normal voice, using the microphone and room you "
            "usually dictate in. It takes about a minute.\n\n"
            "Your voice print stays on this computer (never uploaded, even in online mode)."
        )
        intro.setWordWrap(True)
        self.step = QLabel()
        self.step.setStyleSheet("color: palette(placeholder-text);")
        self.prompt = QLabel()
        self.prompt.setWordWrap(True)
        self.prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prompt.setStyleSheet("font-size: 17px; font-weight: 600; padding: 18px;"
                                  "border: 1px solid palette(placeholder-text); border-radius: 10px;")
        self.timebar = QProgressBar()
        self.timebar.setRange(0, int(RECORD_SECONDS * 10))
        self.timebar.setTextVisible(False)
        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setFormat("Mic level")
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.use_verify = QCheckBox("Only type what I say (turn on voice verification)")
        self.use_verify.setChecked(True)
        self.use_verify.hide()

        self.record_btn = QPushButton("● Record")
        self.record_btn.setDefault(True)
        self.record_btn.clicked.connect(self._start_take)
        self.redo_btn = QPushButton("Redo last")
        self.redo_btn.clicked.connect(self._redo)
        self.redo_btn.setEnabled(False)
        self.close_btn = QPushButton("Cancel")
        self.close_btn.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addWidget(self.redo_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.close_btn)
        buttons.addWidget(self.record_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(intro)
        layout.addSpacing(8)
        layout.addWidget(self.step)
        layout.addWidget(self.prompt)
        layout.addWidget(self.timebar)
        layout.addWidget(self.level)
        layout.addWidget(self.status)
        layout.addWidget(self.use_verify)
        layout.addLayout(buttons)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(100)
        if engine.state.value == "listening":
            engine.stop_listening()
        engine.add_tap(self._on_audio)
        self._show_prompt()

    # Audio arrives on the capture thread; only append and compute the level here.
    def _on_audio(self, chunk: np.ndarray) -> None:
        self._level_db = audio.rms_db(chunk)
        if self._recording:
            self._chunks.append(chunk)

    def _show_prompt(self) -> None:
        total = len(speaker.ENROLL_PROMPTS)
        self.step.setText(f"Sentence {self._index + 1} of {total}")
        self.prompt.setText(speaker.ENROLL_PROMPTS[self._index])
        self.timebar.setValue(0)

    def _start_take(self) -> None:
        self._chunks = []
        self._recording = True
        self._started = time.monotonic()
        self.record_btn.setEnabled(False)
        self.redo_btn.setEnabled(False)
        self.status.setText("Recording… read the sentence now.")

    def _tick(self) -> None:
        self.level.setValue(int(max(0.0, min(1.0, (self._level_db + 60.0) / 50.0)) * 100))
        if not self._recording:
            return
        elapsed = time.monotonic() - self._started
        self.timebar.setValue(int(elapsed * 10))
        if elapsed >= RECORD_SECONDS:
            self._recording = False
            self._finish_take()

    def _finish_take(self) -> None:
        take = np.concatenate(self._chunks) if self._chunks else np.zeros(0, dtype=np.float32)
        level = audio.rms_db(take)
        if len(take) < 2 * SAMPLE_RATE or level < -50:
            self.status.setText("⚠ That was too quiet. Check your microphone (Settings → Audio) and try again.")
            self.record_btn.setEnabled(True)
            return
        self._takes.append(take)
        self.redo_btn.setEnabled(True)
        self._index += 1
        if self._index < len(speaker.ENROLL_PROMPTS):
            self.status.setText(f"✔ Got it ({level:.0f} dBFS).")
            self._show_prompt()
            self.record_btn.setEnabled(True)
        else:
            self._build_voiceprint()

    def _redo(self) -> None:
        if self._takes:
            self._takes.pop()
            self._index -= 1
            self._show_prompt()
            self.status.setText("Read the sentence again.")
            self.record_btn.setEnabled(True)

    def _build_voiceprint(self) -> None:
        self.status.setText("Creating your voice print…")
        self.record_btn.setEnabled(False)
        self.redo_btn.setEnabled(False)
        takes = list(self._takes)
        run_async(lambda: speaker.SpeakerVerifier().enroll(takes), self._built)

    def _built(self, vp, error) -> None:
        if error is not None:
            QMessageBox.warning(self, "Voice registration failed", str(error))
            self.record_btn.setEnabled(True)
            return
        consistency = vp.consistency()
        msg = f"✔ Your voice is registered ({len(vp.embeddings)} recordings, consistency {consistency:.2f})."
        if consistency < 0.5:
            msg += "\n⚠ The recordings differ a lot (background noise?). Registering again in a quiet room helps."
        self.status.setText(msg)
        self.prompt.setText("All done!")
        self.step.setText("")
        self.use_verify.show()
        self.record_btn.setText("Finish")
        self.record_btn.setEnabled(True)
        self.record_btn.clicked.disconnect()
        self.record_btn.clicked.connect(self._finish)
        self.close_btn.hide()
        self.engine.reload_voice()

    def _finish(self) -> None:
        self.enrolled.emit(self.use_verify.isChecked())
        self.accept()

    def done(self, result: int) -> None:  # noqa: D401  (QDialog API)
        self._timer.stop()
        self.engine.remove_tap(self._on_audio)
        super().done(result)
