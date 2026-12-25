"""Which languages the user speaks, and which letters may be typed for them.

Whisper knows about 100 languages. Left alone, its smaller models take a short or
unclear phrase for any of them, and write Hindi in Arabic letters even when they do
recognise it as Hindi. So automatic detection chooses only between the languages the
user speaks, and letters that none of these languages use are never typed.
"""

from __future__ import annotations

import os
import unicodedata
from typing import Iterable, Mapping

_Ranges = tuple[tuple[int, int], ...]

# Allowed for every language: Latin letters, punctuation, symbols and emoji.
_COMMON: _Ranges = ((0x0000, 0x036F), (0x1E00, 0x1EFF), (0x2000, 0x2BFF), (0xFE00, 0xFE0F), (0x1F000, 0x1FAFF))
_DANDA = (0x0964, 0x0965)  # । and ॥, shared by the scripts of India
_DEVANAGARI: _Ranges = ((0x0900, 0x097F),)

# Languages of config.LANGUAGES that are not written in Latin letters.
_SCRIPTS: dict[str, _Ranges] = {
    "hi": _DEVANAGARI,
    "mr": _DEVANAGARI,
    "bn": ((0x0980, 0x09FF), _DANDA),
    "pa": ((0x0A00, 0x0A7F), _DANDA),
    "gu": ((0x0A80, 0x0AFF), _DANDA),
    "ta": ((0x0B80, 0x0BFF), _DANDA),
    "te": ((0x0C00, 0x0C7F), _DANDA),
    "ur": ((0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)),
}


def system_language() -> str:
    """The two-letter language of the desktop ("en" when it is unknown)."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var, "")
        if value:
            code = value.split(".")[0].split("_")[0].lower()
            return "en" if code in ("c", "posix") else code
    return "en"


def uses_latin(language: str) -> bool:
    """False if the language has its own letters, which take three bytes each. Such text always
    looks more repetitive to Whisper, which compares its size with its compressed size."""
    return language not in _SCRIPTS


def allowed_ranges(languages: Iterable[str]) -> _Ranges:
    return _COMMON + tuple(r for lang in languages for r in _SCRIPTS.get(lang, ()))


def drop_foreign_words(text: str, languages: Iterable[str]) -> str:
    """Remove the words with letters that none of ``languages`` is written in."""
    ranges = allowed_ranges(languages)

    def foreign(word: str) -> bool:
        return any(unicodedata.category(ch)[0] in "LM" and not any(lo <= ord(ch) <= hi for lo, hi in ranges)
                   for ch in word)

    words = text.split(" ")
    kept = [w for w in words if not foreign(w)]
    return text if len(kept) == len(words) else " ".join(kept).strip()


def foreign_tokens(vocab: Mapping[str, int], languages: Iterable[str]) -> list[int]:
    """Ids of the tokens of a Whisper vocabulary that write letters of other scripts."""
    ranges = allowed_ranges(languages)
    to_byte = _byte_decoder()
    out = []
    for token, token_id in vocab.items():
        if all(ch in to_byte for ch in token) and _is_foreign(bytes(to_byte[ch] for ch in token), ranges):
            out.append(token_id)
    return sorted(out)


def _is_foreign(data: bytes, ranges: _Ranges) -> bool:
    """True if ``data`` holds the start of a character outside ``ranges``.

    A token can end, or begin, in the middle of a character. An unfinished character is
    foreign only if no way to finish it leads into ``ranges``."""
    i = 0
    while i < len(data):
        lead = data[i]
        if lead < 0xC0:  # ASCII, or the rest of a character that an earlier token began
            i += 1
            continue
        size = 2 if lead < 0xE0 else 3 if lead < 0xF0 else 4
        code = lead & (0xFF >> (size + 1))
        rest = data[i + 1:i + size]
        for byte in rest:
            code = code << 6 | (byte & 0x3F)
        missing = 6 * (size - 1 - len(rest))
        first, last = code << missing, ((code + 1) << missing) - 1
        if not any(first <= hi and last >= lo for lo, hi in ranges):
            return True
        i += size
    return False


def _byte_decoder() -> dict[str, int]:
    """Whisper's vocabulary spells every byte as one printable character (as GPT-2 does)."""
    printable = [*range(0x21, 0x7F), *range(0xA1, 0xAD), *range(0xAE, 0x100)]
    others = [b for b in range(256) if b not in printable]
    return {**{chr(b): b for b in printable}, **{chr(256 + i): b for i, b in enumerate(others)}}
