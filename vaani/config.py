"""User settings: typed defaults, JSON persistence, forward-compatible merging.

Every option the user can change in the Settings window lives here. Unknown keys
in the file are ignored and missing keys fall back to defaults, so old settings
files keep working after upgrades.
"""

from __future__ import annotations

import copy
import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from typing import Any

from . import paths
from .languages import system_language

log = logging.getLogger(__name__)

# Choices shown in the UI: value -> label.
MODES = {
    "hybrid": "Hybrid (online when available, offline fallback)",
    "offline": "Offline only (nothing leaves this computer)",
    "online": "Online only",
}
LANGUAGES = {
    "auto": "Auto-detect",
    "en": "English",
    "hi": "Hindi",
    "bn": "Bengali",
    "mr": "Marathi",
    "ta": "Tamil",
    "te": "Telugu",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "ur": "Urdu",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
}
WHISPER_MODELS = {
    "auto": "Automatic (the best one this computer is fast enough for)",
    "tiny": "Tiny (fastest, ~75 MB)",
    "base": "Base (fast, ~145 MB)",
    "small": "Small (balanced, ~480 MB)",
    "medium": "Medium (accurate, slow on CPU, ~1.5 GB)",
    "large-v3-turbo": "Large v3 Turbo (best, needs a strong CPU/GPU, ~1.6 GB)",
    "distil-small.en": "Distil Small (English only, fast)",
}
NOISE_LEVELS = {
    "off": "Off",
    "light": "Light (GTCRN, very low CPU)",
    "strong": "Strong (DPDFNet, more CPU)",
}
ONLINE_ASR_PROVIDERS = {
    "groq": "Groq (Whisper large v3 turbo)",
    "openai": "OpenAI",
    "custom": "Custom OpenAI-compatible endpoint",
}
# provider -> (base url, default model, env var holding the key)
ONLINE_ASR_PRESETS = {
    "groq": ("https://api.groq.com/openai/v1", "whisper-large-v3-turbo", "GROQ_API_KEY"),
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini-transcribe", "OPENAI_API_KEY"),
    "custom": ("", "", ""),
}
GRAMMAR_ENGINES = {
    "auto": "Automatic (Claude if you set it up, otherwise local engines only)",
    "rules": "Built-in rules only (offline, instant)",
    "languagetool": "LanguageTool (public server or your own)",
    "claude": "Claude (online, best quality)",
    "ollama": "Local LLM via Ollama (offline)",
}
GRAMMAR_STYLES = {
    "minimal": "Minimal: fix mistakes only",
    "formal": "Formal",
    "casual": "Casual",
}
OUTPUT_METHODS = {
    "auto": "Automatic",
    "portal": "GNOME/KDE Remote Desktop portal (Wayland, no root)",
    "ydotool": "ydotool (any desktop, needs ydotoold)",
    "wtype": "wtype (wlroots/KDE Wayland)",
    "xdotool": "xdotool (X11 sessions)",
    "clipboard": "Clipboard only (paste yourself)",
}
PASTE_SHORTCUTS = {
    "ctrl+v": "Ctrl+V",
    "ctrl+shift+v": "Ctrl+Shift+V (terminals)",
    "shift+insert": "Shift+Insert",
}
OVERLAY_MODES = {
    "active": "While voice typing is on",
    "always": "Always",
    "never": "Never (tray icon only)",
}
AUDIO_BACKENDS = {
    "auto": "Automatic",
    "pipewire": "PipeWire (pw-record)",
    "pulse": "PulseAudio (parec), e.g. Ubuntu 22.04",
    "sounddevice": "PortAudio (sounddevice)",
}


def default_languages() -> list[str]:
    """English, Hindi and the language of the desktop."""
    return list(dict.fromkeys(["en", "hi", *(c for c in [system_language()] if c in LANGUAGES)]))


@dataclass
class GeneralSettings:
    mode: str = "hybrid"
    language: str = "auto"
    languages: list = field(default_factory=default_languages)  # "auto" chooses between these
    overlay: str = "active"
    sounds: bool = True
    notifications: bool = True
    auto_stop_silence_sec: int = 30  # 0 = keep listening until stopped
    hotkey: str = "<Control><Super>h"
    preload_models: bool = True
    start_on_login: bool = False


@dataclass
class AudioSettings:
    backend: str = "auto"
    device: str = ""  # "" = system default input
    noise_suppression: str = "light"
    vad_threshold: float = 0.5
    end_silence_ms: int = 700  # pause that ends a phrase
    max_phrase_sec: int = 20
    normalize_volume: bool = True


@dataclass
class SpeakerSettings:
    verify: bool = False  # drop phrases not spoken by the enrolled voice
    threshold: float = 0.40
    isolate: bool = False  # VoxLock: remove other voices from each phrase


@dataclass
class WakeSettings:
    enabled: bool = False
    phrase: str = "wake up"
    stop_phrase: str = "stop listening"
    sensitivity: float = 0.75  # 0.5 = loose, 0.95 = exact
    model: str = "tiny"


@dataclass
class ASRSettings:
    offline_model: str = "auto"  # see vaani.tuning
    compute_type: str = "int8"
    cpu_threads: int = 0  # 0 = automatic, see vaani.tuning
    beam_size: int = 1
    vocabulary: str = ""  # names and terms to bias recognition towards
    online_provider: str = "groq"
    online_base_url: str = ""
    online_model: str = ""
    online_api_key: str = ""
    online_timeout_sec: float = 10.0


@dataclass
class GrammarSettings:
    enabled: bool = True
    engine: str = "auto"
    style: str = "minimal"
    auto_capitalize: bool = True
    end_punctuation: bool = True
    remove_fillers: bool = True
    spoken_punctuation: bool = True
    voice_commands: bool = True
    languagetool_url: str = "https://api.languagetool.org/v2"
    languagetool_spelling: bool = False
    claude_model: str = "claude-opus-5-5"
    claude_api_key: str = ""  # empty = ANTHROPIC_API_KEY or `ant auth login`
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    replacements: dict = field(default_factory=dict)


@dataclass
class OutputSettings:
    method: str = "auto"
    paste_shortcut: str = "ctrl+v"
    trailing_space: bool = True
    key_delay_ms: int = 4


@dataclass
class Settings:
    general: GeneralSettings = field(default_factory=GeneralSettings)
    audio: AudioSettings = field(default_factory=AudioSettings)
    speaker: SpeakerSettings = field(default_factory=SpeakerSettings)
    wake: WakeSettings = field(default_factory=WakeSettings)
    asr: ASRSettings = field(default_factory=ASRSettings)
    grammar: GrammarSettings = field(default_factory=GrammarSettings)
    output: OutputSettings = field(default_factory=OutputSettings)
    version: int = 1

    def copy(self) -> "Settings":
        return copy.deepcopy(self)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        s = cls()
        _merge(s, data)
        return s

    # -- convenience -----------------------------------------------------
    def spoken_languages(self) -> list[str]:
        """The languages to expect: the chosen one, or those automatic detection may choose."""
        if self.general.language != "auto":
            return [self.general.language]
        known = [c for c in self.general.languages if c in LANGUAGES and c != "auto"]
        return known or default_languages()

    def online_asr_endpoint(self) -> tuple[str, str, str]:
        """(base_url, model, api_key) for the configured online ASR provider."""
        base, model, env = ONLINE_ASR_PRESETS.get(self.asr.online_provider, ("", "", ""))
        base = self.asr.online_base_url.strip() or base
        model = self.asr.online_model.strip() or model
        key = self.asr.online_api_key.strip() or (os.environ.get(env, "") if env else "")
        return base.rstrip("/"), model, key


def _merge(target: Any, data: Any) -> None:
    """Recursively copy known keys from ``data`` into dataclass ``target``."""
    if not isinstance(data, dict):
        return
    for f in fields(target):
        if f.name not in data:
            continue
        current = getattr(target, f.name)
        value = data[f.name]
        if is_dataclass(current):
            _merge(current, value)
        elif isinstance(current, bool):
            if isinstance(value, bool):
                setattr(target, f.name, value)
        elif isinstance(current, (int, float)) and not isinstance(current, bool):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                setattr(target, f.name, type(current)(value))
        elif isinstance(current, str):
            if isinstance(value, str):
                setattr(target, f.name, value)
        elif isinstance(current, list):
            if isinstance(value, list):
                setattr(target, f.name, [str(v) for v in value])
        elif isinstance(current, dict):
            if isinstance(value, dict):
                setattr(target, f.name, {str(k): str(v) for k, v in value.items()})


def load() -> Settings:
    path = paths.config_file()
    if not path.exists():
        return Settings()
    try:
        return Settings.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        log.warning("Could not read %s (%s); using defaults", path, exc)
        return Settings()


def save(settings: Settings) -> None:
    """Write settings with owner-only permissions (they may hold API keys)."""
    text = json.dumps(settings.to_dict(), indent=2, ensure_ascii=False)
    paths.write_file(paths.config_file(), text, private=True)
