"""The voice-typing engine: microphone → denoise → phrases → (your voice?) →
wake word / speech recognition → voice commands → grammar → typing.

Threads
  * capture thread (pw-record / PortAudio) pushes 32 ms chunks into a queue;
  * DSP thread: noise suppression + voice activity detection → phrases;
  * worker thread: everything slow (speaker check, ASR, grammar, typing), in order.

The engine knows nothing about Qt; the UI subscribes through :class:`EngineEvents`.
"""

from __future__ import annotations

import enum
import logging
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import SAMPLE_RATE, audio, models, speaker, textproc, tuning
from .asr import Transcriber
from .config import Settings
from .dsp import PhraseDetector, StreamingDenoiser
from .grammar import GrammarCorrector
from .typer import Typer, create_typer

log = logging.getLogger(__name__)

NO_AUDIO_SEC = 4.0  # mic open but no samples at all → treat as a broken capture
SILENT_CHECK_SEC = 8.0  # warn once if the mic was digitally silent for this long
SILENT_DB = -80.0  # muted sources deliver exact zeros (≈ -180 dB); real rooms are > -75 dB


class State(str, enum.Enum):
    OFF = "off"  # microphone closed
    SLEEPING = "sleeping"  # microphone open, waiting for the wake phrase only
    LISTENING = "listening"  # dictating: everything you say is typed


class EngineEvents:
    """Override in the UI. Called from engine threads: marshal to the UI thread."""

    def state_changed(self, state: State) -> None: ...
    def level(self, db: float, speaking: bool) -> None: ...
    def busy(self, busy: bool) -> None: ...
    def text_typed(self, text: str, info: dict) -> None: ...
    def notice(self, message: str, kind: str = "info") -> None: ...  # info | warn | error | debug


@dataclass
class _Phrase:
    samples: np.ndarray
    state: State
    captured_at: float = field(default_factory=time.monotonic)


class Engine:
    def __init__(self, settings: Settings, events: Optional[EngineEvents] = None) -> None:
        self.settings = settings.copy()
        self.events = events or EngineEvents()
        self._state = State.OFF
        self._lock = threading.RLock()
        self._audio_q: queue.Queue = queue.Queue(maxsize=2000)
        self._task_q: queue.Queue = queue.Queue()
        self._capture: Optional[audio.AudioCapture] = None
        self._taps: list[Callable[[np.ndarray], None]] = []
        self._dsp_dirty = False  # the audio settings changed, the DSP thread must follow
        self._flush_requested = False
        self._verifier: Optional[speaker.SpeakerVerifier] = None
        self._isolator: Optional[speaker.VoiceIsolator] = None
        self._transcriber = Transcriber(self.settings)
        self._grammar = GrammarCorrector(self.settings)
        self._typer: Optional[Typer] = None
        self._context = ""
        self._last_typed = ""
        self._last_activity = time.monotonic()
        self._last_level_emit = 0.0
        self._mic_started = 0.0
        self._last_chunk = 0.0
        self._mic_peak_db = -200.0
        self._silence_warned = False
        self._voice_misses = 0  # phrases in a row that failed voice verification
        self._voice_warned = False
        self._wake_warned_at = -1e9
        self._download: Optional[subprocess.Popen] = None  # fetches a speech model
        self._running = False
        self._threads: list[threading.Thread] = []
        self.last_error = ""

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    @property
    def state(self) -> State:
        return self._state

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        for target, name in ((self._dsp_loop, "dsp"), (self._worker_loop, "worker")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)
        if self.settings.general.preload_models:
            self._task_q.put(("call", self._preload))
        if self.settings.wake.enabled:
            self._enter_idle()

    def shutdown(self) -> None:
        with self._lock:
            self._running = False
            self._set_mic(False)
        if self._download is not None:
            self._download.terminate()  # the next start goes on with it
        self._task_q.put(("quit",))
        for t in self._threads:
            t.join(timeout=3)
        if self._typer is not None:
            self._typer.close()

    # ------------------------------------------------------------------
    # Public controls (any thread)
    # ------------------------------------------------------------------
    def toggle(self) -> State:
        if self._state == State.LISTENING:
            self.stop_listening()
        else:
            self.start_listening()
        return self._state

    def start_listening(self, source: str = "user") -> None:
        with self._lock:
            if self._state == State.LISTENING:
                return
            self._context = ""
            self._last_typed = ""
            self._last_activity = time.monotonic()
            self._voice_misses = 0
            self._voice_warned = False
            self._set_state(State.LISTENING)
            self._set_mic(True)
        if self.settings.general.sounds:
            audio.play_sound("wake" if source == "wake" else "start")
        self._task_q.put(("call", self._prepare_typer))

    def stop_listening(self, reason: str = "") -> None:
        with self._lock:
            if self._state != State.LISTENING:
                return
            self._flush_requested = True
            self._enter_idle()
        if self.settings.general.sounds:
            audio.play_sound("stop")
        if reason:
            self.events.notice(reason, "info")

    def apply_settings(self, new: Settings) -> None:
        old, new = self.settings, new.copy()
        with self._lock:
            self.settings = new
            if (old.audio.backend, old.audio.device) != (new.audio.backend, new.audio.device) and self._capture:
                self._set_mic(False)
                self._set_mic(True)
            if (old.audio.noise_suppression, old.audio.vad_threshold, old.audio.end_silence_ms,
                    old.audio.max_phrase_sec) != (new.audio.noise_suppression, new.audio.vad_threshold,
                                                  new.audio.end_silence_ms, new.audio.max_phrase_sec):
                self._dsp_dirty = True
            if old.output != new.output:
                typer, self._typer = self._typer, None
                if typer is not None:
                    self._task_q.put(("call", typer.close))
            if old.wake.enabled != new.wake.enabled and self._state != State.LISTENING:
                self._enter_idle()
        self._task_q.put(("call", self._use_model))
        self._task_q.put(("call", lambda: self._grammar.update(new)))
        if old.speaker != new.speaker:
            self._task_q.put(("call", self._reset_voice_components))

    def reload_voice(self) -> None:
        """Call after (re-)enrolling or deleting the voice print."""
        self._task_q.put(("call", self._reset_voice_components))

    def type_text_async(self, text: str) -> None:
        """Type ``text`` with the configured backend (used by 'Test typing')."""
        self._task_q.put(("call", lambda: self._get_typer().type_text(text)))

    def add_tap(self, fn: Callable[[np.ndarray], None]) -> None:
        """Receive raw microphone chunks (e.g. for voice enrollment)."""
        with self._lock:
            self._taps.append(fn)
            self._set_mic(True)

    def remove_tap(self, fn: Callable[[np.ndarray], None]) -> None:
        with self._lock:
            if fn in self._taps:
                self._taps.remove(fn)
            if not self._taps and self._state == State.OFF:
                self._set_mic(False)

    def status(self) -> dict:
        return {
            "state": self._state.value,
            "mode": self.settings.general.mode,
            "typing": self._typer.name if self._typer else "(not started)",
            "online_asr": self._transcriber.online_ready(),
            "voice_enrolled": speaker.is_enrolled(),
            "grammar_engine": self._grammar.last_engine,
            "last_error": self.last_error,
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _set_state(self, state: State) -> None:
        if state != self._state:
            self._state = state
            self.events.state_changed(state)

    def _enter_idle(self) -> None:
        with self._lock:
            if self.settings.wake.enabled:
                self._set_state(State.SLEEPING)
                self._set_mic(True)
            else:
                self._set_state(State.OFF)
                if not self._taps and not self._flush_requested:
                    self._set_mic(False)

    def _set_mic(self, on: bool) -> None:
        with self._lock:
            if on and self._capture is None and self._running:
                try:
                    cap = audio.create_capture(self.settings.audio.backend, self._on_audio, self.settings.audio.device)
                    self._mic_started = time.monotonic()
                    self._last_chunk = 0.0
                    self._mic_peak_db = -200.0
                    self._silence_warned = False
                    cap.start()
                    self._capture = cap
                except Exception as exc:
                    self._error(f"Microphone error: {exc}")
                    self._set_state(State.OFF)
            elif not on and self._capture is not None:
                cap, self._capture = self._capture, None
                cap.stop()

    def _on_audio(self, chunk: np.ndarray) -> None:
        self._last_chunk = time.monotonic()
        for tap in list(self._taps):
            tap(chunk)
        try:
            self._audio_q.put_nowait((chunk, self._state))
        except queue.Full:
            pass  # processing fell behind; dropping audio beats unbounded memory

    def _error(self, message: str) -> None:
        self.last_error = message
        log.error(message)
        self.events.notice(message, "error")

    # -- DSP thread -------------------------------------------------------
    def _build_dsp(self) -> tuple[StreamingDenoiser, PhraseDetector]:
        self._dsp_dirty = False
        a = self.settings.audio
        try:
            denoiser = StreamingDenoiser(a.noise_suppression)
        except Exception as exc:
            denoiser = StreamingDenoiser("off")
            self._error(f"Noise suppression unavailable: {exc}")
        return denoiser, PhraseDetector(a.vad_threshold, a.end_silence_ms, a.max_phrase_sec)

    def _dsp_loop(self) -> None:
        dsp: Optional[tuple[StreamingDenoiser, PhraseDetector]] = None
        while self._running:
            try:
                chunk, captured_state = self._audio_q.get(timeout=0.1)
            except queue.Empty:
                chunk, captured_state = None, State.OFF
            try:
                if dsp is None or self._dsp_dirty:
                    dsp = self._build_dsp()
                denoiser, detector = dsp
                if self._flush_requested:
                    self._flush_requested = False
                    for phrase in detector.flush():
                        self._task_q.put(("phrase", _Phrase(phrase, State.LISTENING)))
                    denoiser.reset()
                    if self._state == State.OFF and not self._taps:
                        self._set_mic(False)
                if chunk is not None and captured_state != State.OFF:
                    phrases = detector.accept(denoiser.process(chunk))
                    self._report_level(chunk, detector.speech_active)
                    for phrase in phrases:
                        self._task_q.put(("phrase", _Phrase(phrase, captured_state)))
                self._check_auto_stop()
                self._check_mic_health()
            except Exception as exc:
                self._error(f"Audio processing failed: {exc}")
                log.exception("DSP failure")
                time.sleep(0.5)

    def _report_level(self, chunk: np.ndarray, speaking: bool) -> None:
        now = time.monotonic()
        if speaking:
            self._last_activity = now
        db = audio.rms_db(chunk)
        self._mic_peak_db = max(self._mic_peak_db, db)
        if now - self._last_level_emit > 0.06:
            self._last_level_emit = now
            self.events.level(db, speaking)

    def _check_auto_stop(self) -> None:
        limit = self.settings.general.auto_stop_silence_sec
        if (limit > 0 and self._state == State.LISTENING and self._task_q.empty()
                and time.monotonic() - self._last_activity > limit):
            self.stop_listening(f"Voice typing paused after {limit} s of silence")

    def _check_mic_health(self) -> None:
        """Runs on the DSP thread: make a dead or muted microphone visible
        instead of silently 'listening' to nothing."""
        cap = self._capture
        if cap is None:
            return
        now = time.monotonic()
        failure = getattr(cap, "error", None)
        if not failure and now - max(self._last_chunk, self._mic_started) > NO_AUDIO_SEC:
            failure = f"no sound arrived from the microphone for {NO_AUDIO_SEC:.0f} s"
        if failure:
            self._mic_failed(cap, failure)
            return
        if (not self._silence_warned and self._state != State.OFF
                and now - self._mic_started > SILENT_CHECK_SEC and self._mic_peak_db < SILENT_DB):
            self._silence_warned = True
            self.events.notice(
                "The microphone is completely silent: it may be muted, or another input is selected. "
                "Check Settings → Audio or the sound settings of your desktop.", "warn")

    def _mic_failed(self, cap: audio.AudioCapture, reason: str) -> None:
        with self._lock:
            if self._capture is not cap:
                return
            self._capture = None
            self._set_state(State.OFF)  # not SLEEPING: re-opening a broken mic would just loop
        cap.stop()
        if self.settings.general.sounds:
            audio.play_sound("error")
        self._error(f"Microphone stopped: {reason}. Run `vaani doctor --mic` to test it.")

    # -- worker thread ----------------------------------------------------
    def _worker_loop(self) -> None:
        while True:
            task = self._task_q.get()
            kind = task[0]
            if kind == "quit":
                return
            try:
                if kind == "call":
                    task[1]()
                elif kind == "phrase":
                    self.events.busy(True)
                    try:
                        self._handle_phrase(task[1])
                    finally:
                        self.events.busy(any(task[0] == "phrase" for task in list(self._task_q.queue)))
            except PermissionError as exc:
                self._error(str(exc))
                self.stop_listening()
            except Exception as exc:
                self._error(f"{type(exc).__name__}: {exc}")
                log.exception("Worker task failed")

    def _preload(self) -> None:
        s = self.settings
        if s.general.mode != "online":
            size = tuning.usable_model(s.asr)
            if not models.whisper_available(size):
                self.events.notice(f"Downloading the '{size}' speech model (one time)…", "info")
                models.ensure_whisper(size)
            if tuning.needed(s.asr):  # the installer normally does this
                self.events.notice("Checking how fast this computer is (one time)…", "info")
                try:
                    tuning.measure()
                except Exception:
                    log.warning("Could not measure the speed of this computer", exc_info=True)
            self._use_model()
        self._transcriber.preload(wake=s.wake.enabled)
        if s.speaker.verify and speaker.is_enrolled():
            self._get_verifier()
        log.info("Models ready")

    def _use_model(self) -> None:
        """Recognise with the model of the settings, and download it first if needed. That can
        take long, so until then the user goes on with the model that is already there.

        The download is a program of its own: Python cannot stop one that runs in a thread, so
        Vaani could not quit before its end."""
        self._transcriber.update(self.settings)
        size = tuning.wanted_model(self.settings.asr)
        if self.settings.general.mode == "online" or self._download is not None or models.whisper_available(size):
            return
        self.events.notice(f"Downloading the '{size}' speech model in the background…", "info")
        self._download = subprocess.Popen([sys.executable, "-m", "vaani", "download", "--whisper", size],
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        threading.Thread(target=self._await_download, args=(self._download, size), name="download",
                         daemon=True).start()

    def _await_download(self, download: subprocess.Popen, size: str) -> None:
        code = download.wait()
        self._download = None
        if code == 0:
            self.events.notice(f"The '{size}' speech model is ready", "info")
            self._task_q.put(("call", self._use_model))
        elif code > 0:  # below 0: stopped, because Vaani quits
            self.events.notice(f"Could not download the '{size}' speech model. Check the internet connection and "
                               f"the free disk space; Vaani tries again when it starts.", "warn")

    def _prepare_typer(self) -> None:
        self._get_typer().prepare()

    def _get_typer(self) -> Typer:
        if self._typer is None:
            o = self.settings.output
            self._typer = create_typer(o.method, o.key_delay_ms, o.paste_shortcut)
            log.info("Typing backend: %s", self._typer.name)
        return self._typer

    def _get_verifier(self) -> speaker.SpeakerVerifier:
        if self._verifier is None:
            self._verifier = speaker.SpeakerVerifier()
        return self._verifier

    def _get_isolator(self) -> speaker.VoiceIsolator:
        if self._isolator is None:
            self._isolator = speaker.VoiceIsolator()
        return self._isolator

    def _reset_voice_components(self) -> None:
        if self._verifier is not None:
            self._verifier.reload()
        self._isolator = None

    def _verify_voice(self, samples: np.ndarray) -> tuple[bool, float]:
        ok, score = self._get_verifier().verify(samples, self.settings.speaker.threshold)
        log.debug("voice match %.2f for a %.1f s phrase", score, len(samples) / SAMPLE_RATE)
        return ok, score

    def _voice_gate(self, samples: np.ndarray) -> Optional[np.ndarray]:
        """Apply 'only my voice' settings to a dictated phrase. Returns None to drop it."""
        sp = self.settings.speaker
        if not (sp.verify or sp.isolate) or not speaker.is_enrolled():
            return samples
        seconds = len(samples) / SAMPLE_RATE
        if sp.verify:
            ok, score = self._verify_voice(samples)
            if not ok:
                log.info("Ignored a %.1f s phrase: voice match %.2f is below the threshold", seconds, score)
                self.events.notice(f"Ignored a voice that isn't yours (match {score:.2f})", "debug")
                self._voice_misses += 1
                if self._voice_misses >= 3 and not self._voice_warned:
                    self._voice_warned = True
                    self.events.notice(
                        "Ignored 3 phrases in a row that did not sound like your registered voice. "
                        "If they were yours, register your voice again with the microphone you use now.",
                        "warn")
                return None
            self._voice_misses = 0
        if sp.isolate:
            isolated, attenuation = self._get_isolator().isolate(samples)
            log.debug("voice isolation removed %.1f dB", attenuation)
            if sp.verify:
                # Verification already says this is your voice, so if isolation removed most
                # of the sound, it removed you (it does that to short phrases, and when the
                # microphone differs from the one you registered with). Keep the original.
                if attenuation > 10.0:
                    log.debug("keeping the original audio of a verified phrase")
                    return samples
            elif attenuation > 20.0:
                log.info("Ignored a %.1f s phrase: voice isolation removed %.0f dB", seconds, attenuation)
                self.events.notice("Ignored speech from someone else", "debug")
                return None
            samples = isolated
        return samples

    def _check_wake(self, samples: np.ndarray) -> None:
        s = self.settings
        if len(samples) > 8 * SAMPLE_RATE:
            return
        heard = self._transcriber.transcribe_wake(samples, s.wake.phrase)
        matched, remainder, score = textproc.match_wake_phrase(heard, s.wake.phrase, s.wake.sensitivity)
        log.debug("wake check %r -> %s (%.2f)", heard, matched, score)
        if not matched:
            return
        # "Only my voice" is checked after the phrase matched, so that a rejected wake phrase
        # can be reported. Voice isolation is not used here: on a phrase this short it often
        # removes your own voice, and the wake check needs only to know who spoke.
        if s.speaker.verify and speaker.is_enrolled():
            ok, vscore = self._verify_voice(samples)
            if not ok:
                log.info("Heard the wake phrase, but voice match %.2f is below the threshold", vscore)
                now = time.monotonic()
                if now - self._wake_warned_at > 120:
                    self._wake_warned_at = now
                    self.events.notice(
                        f"Heard “{s.wake.phrase}”, but it did not sound like your registered "
                        f"voice (match {vscore:.2f}). If it was you, register your voice again with the "
                        "microphone you use now.", "warn")
                return
        self.start_listening(source="wake")
        if len(remainder.split()) >= 2:
            self._dictate(remainder, "", "offline:wake")

    def _handle_phrase(self, phrase: _Phrase) -> None:
        samples = phrase.samples
        if len(samples) < 0.35 * SAMPLE_RATE:
            return
        if phrase.state == State.SLEEPING and self._state != State.SLEEPING:
            return  # wake-word audio that is no longer relevant
        s = self.settings
        log.debug("%s phrase: %.1f s, level %.0f dB", phrase.state.value, len(samples) / SAMPLE_RATE,
                  audio.rms_db(samples))
        if s.audio.normalize_volume:
            samples = audio.normalize(samples)
        if phrase.state == State.SLEEPING:
            self._check_wake(samples)
            return
        gated = self._voice_gate(samples)
        if gated is None:
            return
        result = self._transcriber.transcribe(gated, self._context)
        text = result.text
        stop = (s.wake.stop_phrase,)
        if s.grammar.voice_commands and len(gated) < 2.0 * SAMPLE_RATE \
                and textproc.parse_command(text, stop) is None:
            # Short commands are easy to mishear with sentence context; give them a
            # second, command-biased pass and use it only if it is an exact command.
            hint = ", ".join(p for p in (textproc.COMMAND_HINT, s.wake.stop_phrase) if p)
            alt = self._transcriber.transcribe_command(gated, hint)
            if textproc.parse_command(alt, stop) is not None:
                text = alt
        if text:
            self._dictate(text, result.language, result.provider, result.seconds)

    def _dictate(self, text: str, language: str, provider: str, asr_seconds: float = 0.0) -> None:
        s = self.settings
        if s.grammar.voice_commands:
            cmd = textproc.parse_command(text, (s.wake.stop_phrase,))
            if cmd is not None:
                self._run_command(cmd)
                return
        if s.grammar.spoken_punctuation:
            text = textproc.spoken_punctuation(text)
        t0 = time.monotonic()
        corrected, engine = self._grammar.correct(text, self._context, language)
        if not corrected:
            return
        out = textproc.join_for_typing(self._context, corrected, s.output.trailing_space)
        self._get_typer().type_text(out)
        self._last_typed = out
        self._context = (self._context + out)[-1000:]
        self._last_activity = time.monotonic()
        self.events.text_typed(corrected, {
            "raw": text, "asr": provider, "asr_seconds": round(asr_seconds, 2),
            "grammar": engine, "grammar_seconds": round(time.monotonic() - t0, 2), "language": language,
        })

    def _run_command(self, cmd: textproc.Command) -> None:
        typer = self._get_typer()
        if cmd.kind == "stop":
            self.stop_listening()
        elif cmd.kind == "delete_last":
            if self._last_typed:
                typer.backspace(len(self._last_typed))
                self._context = self._context[: -len(self._last_typed)]
                self._last_typed = ""
        elif cmd.kind == "text":
            typer.type_text(cmd.value)
            self._context = (self._context + cmd.value)[-1000:]
            self._last_typed = cmd.value
        elif cmd.kind == "key":
            typer.press(cmd.value)
        self._last_activity = time.monotonic()
        self.events.notice(f"Command: {cmd.kind} {cmd.value!r}".strip(), "debug")


# --------------------------------------------------------------------------
# Batch pipeline for files (``vaani transcribe``) and tests
# --------------------------------------------------------------------------

def process_file(path: Path, settings: Settings, on_phrase: Optional[Callable[[dict], None]] = None) -> list[dict]:
    """Run the full pipeline (minus typing) over a WAV file."""
    samples = audio.read_wav(path)
    denoiser = StreamingDenoiser(settings.audio.noise_suppression)
    detector = PhraseDetector(settings.audio.vad_threshold, settings.audio.end_silence_ms,
                              settings.audio.max_phrase_sec)
    phrases: list[np.ndarray] = []
    step = 512
    for i in range(0, len(samples), step):
        phrases += detector.accept(denoiser.process(samples[i:i + step]))
    phrases += detector.flush()

    transcriber, grammar = Transcriber(settings), GrammarCorrector(settings)
    verifier = speaker.SpeakerVerifier() if settings.speaker.verify and speaker.is_enrolled() else None
    context, results = "", []
    for p in phrases:
        if settings.audio.normalize_volume:
            p = audio.normalize(p)
        row: dict = {"seconds": round(len(p) / SAMPLE_RATE, 2)}
        if verifier is not None:
            ok, score = verifier.verify(p, settings.speaker.threshold)
            row["voice_match"] = round(score, 3)
            if not ok:
                row["skipped"] = "different voice"
                results.append(row)
                if on_phrase:
                    on_phrase(row)
                continue
        tr = transcriber.transcribe(p, context)
        text = textproc.spoken_punctuation(tr.text) if settings.grammar.spoken_punctuation else tr.text
        corrected, engine = grammar.correct(text, context, tr.language) if text else ("", "")
        context += textproc.join_for_typing(context, corrected, settings.output.trailing_space)
        row.update(raw=tr.text, text=corrected, asr=tr.provider, asr_seconds=round(tr.seconds, 2),
                   grammar=engine, language=tr.language)
        results.append(row)
        if on_phrase:
            on_phrase(row)
    return results
