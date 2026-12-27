"""Only the languages the user speaks are recognised, and only their letters are typed."""

from types import SimpleNamespace

import numpy as np
import pytest

from vaani import asr, config, languages, models, tuning


def spell(data: bytes) -> str:
    """A token as Whisper's vocabulary writes it."""
    names = {b: ch for ch, b in languages._byte_decoder().items()}
    return "".join(names[b] for b in data)


@pytest.mark.parametrize("env, expected", [
    ({"LANG": "hi_IN.UTF-8"}, "hi"),
    ({"LANG": "en_US.UTF-8", "LC_ALL": "fr_FR"}, "fr"),
    ({"LANG": "C.UTF-8"}, "en"),
    ({"LANG": "POSIX"}, "en"),
    ({}, "en"),
])
def test_language_of_the_desktop(monkeypatch, env, expected):
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert languages.system_language() == expected


@pytest.mark.parametrize("text, spoken, expected", [
    ("Hello, नमस्ते दुनिया।", ["en", "hi"], "Hello, नमस्ते दुनिया।"),
    ("café – “déjà vu” 😀 ₹500", ["en"], "café – “déjà vu” 😀 ₹500"),
    ("send کرو the mail", ["en", "hi"], "send the mail"),
    ("你好", ["en", "hi"], ""),
    ("میں ٹھیک ہوں", ["ur"], "میں ٹھیک ہوں"),
    ("नमस्ते hello", ["en"], "hello"),
    ("two  spaces\nand a line", ["en"], "two  spaces\nand a line"),
])
def test_words_in_other_scripts_are_dropped(text, spoken, expected):
    assert languages.drop_foreign_words(text, spoken) == expected


def test_tokens_of_other_scripts_are_found():
    texts = {"hello": "hello", " the": " the", "é": "é", "हि": "हि", "।": "।",
             "ا": "ا", "你": "你", "த": "த", "😀": "😀"}
    vocab = {spell(t.encode()): i for i, t in enumerate(texts)}
    names = list(texts)
    assert [names[i] for i in languages.foreign_tokens(vocab, ["en", "hi"])] == ["ا", "你", "த"]
    assert [names[i] for i in languages.foreign_tokens(vocab, ["en"])] == ["हि", "।", "ا", "你", "த"]
    assert [names[i] for i in languages.foreign_tokens(vocab, ["ta"])] == ["हि", "ا", "你"]


def test_parts_of_characters_are_judged_by_what_they_can_become():
    parts = {
        b"\xe0\xa4": False,  # begins a Devanagari letter
        b"\xe0": False,  # may still become one
        b"\xa4\xbf": False,  # ends a character: nothing new begins here
        b"\xe0\xa6": True,  # Bengali
        b"\xd8": True,  # Arabic
        b"\xe4\xbd": True,  # Chinese
        b"\xe2\x80": False,  # punctuation
        b"\xf0\x9f": False,  # emoji
        b" \xe0\xa4": False,
        b" \xd9": True,
    }
    vocab = {spell(data): i for i, data in enumerate(parts)}
    foreign = languages.foreign_tokens(vocab, ["en", "hi"])
    assert foreign == [i for i, bad in enumerate(parts.values()) if bad]


def test_special_tokens_are_left_alone():
    assert languages.foreign_tokens({"<|hi|>": 1, "नमस्ते": 2}, ["en"]) == []


# -- settings ---------------------------------------------------------------
def test_a_new_user_gets_english_hindi_and_the_desktop_language(monkeypatch):
    monkeypatch.setenv("LC_ALL", "ta_IN.UTF-8")
    assert config.Settings().spoken_languages() == ["en", "hi", "ta"]
    monkeypatch.setenv("LC_ALL", "ja_JP.UTF-8")  # not offered by Vaani
    assert config.Settings().spoken_languages() == ["en", "hi"]


def test_the_chosen_language_wins(monkeypatch):
    s = config.Settings()
    s.general.languages = ["en", "fr"]
    assert s.spoken_languages() == ["en", "fr"]
    s.general.language = "ur"
    assert s.spoken_languages() == ["ur"]


@pytest.mark.parametrize("saved", [[], ["auto"], ["xx"]])
def test_an_unusable_list_falls_back_to_the_default(saved):
    s = config.Settings()
    s.general.languages = saved
    assert s.spoken_languages() == config.default_languages()


def test_settings_of_an_older_version_are_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    file = config.paths.config_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('{"general": {"language": "hi"}, "asr": {"offline_model": "small", "cpu_threads": 3}}')
    s = config.load()
    assert (s.general.language, s.asr.offline_model, s.asr.cpu_threads) == ("hi", "small", 3)
    assert s.general.languages == config.default_languages()
    s.general.languages = ["fr"]
    config.save(s)
    assert config.load().general.languages == ["fr"]


def test_a_broken_list_in_the_settings_file_is_ignored(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    file = config.paths.config_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text('{"general": {"languages": "hi"}}')
    assert config.load().general.languages == config.default_languages()


# -- recognition ------------------------------------------------------------
class FakeWhisper:
    """Stands in for faster-whisper's model."""

    def __init__(self, probabilities, multilingual=True):
        self.calls = []
        self.model = SimpleNamespace(is_multilingual=multilingual,
                                     detect_language=lambda enc: [[(f"<|{c}|>", p) for c, p in probabilities]])
        self.hf_tokenizer = SimpleNamespace(
            get_vocab=lambda with_added_tokens: {spell("ا".encode()): 7, "a": 8},
            encode=lambda text: SimpleNamespace(ids=text.split()))
        self.text = "ok then"

    def feature_extractor(self, samples):
        return np.zeros((80, len(samples) // 160 + 1), dtype=np.float32)

    def encode(self, features):
        return features

    def transcribe(self, samples, **kw):
        self.calls.append(kw)
        segment = SimpleNamespace(text=self.text, no_speech_prob=0.0, avg_logprob=0.0)
        return [segment], SimpleNamespace(language=kw["language"])


def recogniser(fake):
    local = asr.LocalWhisper("base")
    local._model = fake
    return local


SECOND = np.zeros(16000, dtype=np.float32)


def test_detection_chooses_between_the_spoken_languages():
    pytest.importorskip("faster_whisper")
    fake = FakeWhisper([("ur", 0.6), ("zh", 0.2), ("hi", 0.15), ("en", 0.05)])
    assert recogniser(fake).transcribe(SECOND, ["en", "hi"]).language == "hi"
    assert fake.calls[0]["suppress_tokens"] == [-1, 7]


def test_a_single_language_needs_no_detection():
    fake = FakeWhisper([])
    assert recogniser(fake).transcribe(SECOND, ["fr"]).language == "fr"


def test_an_english_only_model_is_used_in_english():
    fake = FakeWhisper([], multilingual=False)
    assert recogniser(fake).transcribe(SECOND, ["hi", "en"]).language == "en"


def test_short_phrases_get_a_token_limit():
    fake = FakeWhisper([])
    local = recogniser(fake)
    local.transcribe(SECOND, ["en"])
    local.transcribe(np.tile(SECOND, 25), ["en"])
    local.transcribe(np.tile(SECOND, 10), ["en"], prompt="word " * 200)
    assert [c["max_new_tokens"] for c in fake.calls] == [55, None, None]


def test_a_hindi_sentence_may_need_more_tokens():
    """A real sentence of 5.9 s was cut at the limit for English (178 tokens)."""
    fake = FakeWhisper([])
    recogniser(fake).transcribe(np.zeros(round(5.92 * 16000), dtype=np.float32), ["hi"])
    assert fake.calls[0]["max_new_tokens"] == 385


@pytest.mark.parametrize("heard, typed", [
    ("पूलिस अदीच्च्च्च्च्च्च्च्च्च्च्च्", "पूलिस अदीच्"),
    ("वाला सबेद वूँँँँँँँँँ\ufffd", "वाला सबेद वूँ"),
    ("और सोने जेसे तत\ufffd", "और सोने जेसे तत"),
    ("धातुएं धातुएं भी हैं।", "धातुएं धातुएं भी हैं।"),
    ("ज़्यादा अच्छा, हाहाहा", "ज़्यादा अच्छा, हाहाहा"),
    ("no no no no no no no", "no no no no no no no"),
    ("Call 10000000 ........ ------", "Call 10000000 ........ ------"),
])
def test_letters_that_whisper_repeats_are_typed_once(heard, typed):
    fake = FakeWhisper([])
    fake.text = heard
    assert recogniser(fake).transcribe(SECOND, ["hi"]).text == typed


@pytest.mark.parametrize("first, again, typed, passes", [
    ("पूलिस अदीच्च्च्च्च्च्च्च्", "पूलिस अदीच्छक चंदर सेखर", "पूलिस अदीच्छक चंदर सेखर", 2),
    ("पूलिस अदीच्च्च्च्च्च्च्च्", "पू", "पूलिस अदीच्", 2),  # the second text is worse
    ("धातुएं धातुएं भी हैं।", "", "धातुएं धातुएं भी हैं।", 1),
])
def test_a_phrase_is_heard_again_when_whisper_gets_stuck(monkeypatch, first, again, typed, passes):
    fake = FakeWhisper([])
    hear = fake.transcribe

    def transcribe(samples, **kw):
        fake.text = again if "repetition_penalty" in kw else first
        return hear(samples, **kw)

    monkeypatch.setattr(fake, "transcribe", transcribe)
    assert recogniser(fake).transcribe(SECOND, ["hi"]).text == typed
    assert len(fake.calls) == passes


@pytest.fixture
def transcriber(monkeypatch):
    monkeypatch.setattr(models, "whisper_available", lambda size: True)
    monkeypatch.setattr(tuning, "load", lambda: None)
    s = config.Settings()
    s.general.languages = ["en", "hi"]
    t = asr.Transcriber(s)
    t._offline = SimpleNamespace(transcribe=lambda *a, **k: asr.Transcript("offline text", "hi", "offline:base", 0.1))
    t.online_ready = lambda: True
    return t


@pytest.mark.parametrize("mode, heard, expected", [
    ("hybrid", "नमस्ते", "नमस्ते"),
    ("hybrid", "نمستے", "offline text"),
    ("online", "ok نمستے", "ok"),
])
def test_online_answers_in_other_scripts(transcriber, mode, heard, expected):
    transcriber.settings.general.mode = mode
    transcriber._online = SimpleNamespace(
        transcribe=lambda samples, language, prompt: asr.Transcript(heard, "", "online", 0.1))
    assert transcriber.transcribe(SECOND).text == expected
