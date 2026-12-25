"""Text post-processing that needs no model: voice commands, spoken punctuation,
filler removal and rule-based grammar/capitalisation fixes.

Everything here is a pure function so it can be unit-tested and runs instantly
offline. The heavier grammar engines (LanguageTool, Claude, Ollama) run after
these rules in :mod:`vaani.grammar`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable

# --------------------------------------------------------------------------
# Voice commands (whole-utterance), like Windows voice typing
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Command:
    kind: str  # "stop" | "delete_last" | "text" | "key"
    value: str = ""


_COMMANDS: dict[str, Command] = {}
for _phrases, _cmd in [
    (["stop listening", "stop dictation", "stop voice typing", "stop typing", "बंद करो", "sunna band karo"],
     Command("stop")),
    (["delete that", "scratch that", "undo that", "erase that", "ise mitao", "इसे मिटाओ", "delete karo"],
     Command("delete_last")),
    (["new line", "next line", "newline", "nayi line", "नई लाइन", "अगली लाइन"], Command("text", "\n")),
    (["new paragraph", "next paragraph", "naya paragraph", "नया पैराग्राफ"], Command("text", "\n\n")),
    (["press enter", "enter", "send it", "hit enter"], Command("key", "Return")),
    (["press tab", "tab key"], Command("key", "Tab")),
    (["backspace", "press backspace"], Command("key", "BackSpace")),
]:
    for _p in _phrases:
        _COMMANDS[_p] = _cmd


# Spoken forms used to bias recognition of short phrases towards commands.
COMMAND_HINT = "stop listening, delete that, scratch that, new line, new paragraph, press enter"


def normalize_words(text: str) -> str:
    """Lowercase, strip punctuation (Unicode-aware, keeps Devanagari marks), collapse spaces."""
    out = []
    for ch in text.lower():
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N", "M"):
            out.append(ch)
        elif ch == "'":
            continue
        else:
            out.append(" ")
    return " ".join("".join(out).split())


def parse_command(text: str, extra_stop_phrases: tuple[str, ...] = ()) -> Command | None:
    """Return a Command if the whole utterance is a voice command."""
    norm = normalize_words(text)
    if not norm:
        return None
    for phrase in extra_stop_phrases:
        if phrase and norm == normalize_words(phrase):
            return Command("stop")
    return _COMMANDS.get(norm)


# --------------------------------------------------------------------------
# Spoken punctuation ("hello comma how are you question mark")
# --------------------------------------------------------------------------

# (spoken words regex, symbol). Order matters: longer phrases first.
_SPOKEN = [
    (r"new paragraph|नया पैराग्राफ", "\n\n"),
    (r"new line|next line|नई लाइन", "\n"),
    (r"question mark|प्रश्न ?वाचक चिह्न|सवालिया निशान", "?"),
    (r"exclamation (?:mark|point)|विस्मयादिबोधक चिह्न", "!"),
    (r"full stop|पूर्ण ?विराम", "."),
    (r"semicolon|semi colon", ";"),
    (r"comma|अल्प ?विराम", ","),
    (r"colon", ":"),
    (r"ellipsis|dot dot dot", "…"),
    (r"open (?:bracket|parenthesis|parentheses)", "("),
    (r"close (?:bracket|parenthesis|parentheses)", ")"),
    (r"open quotes?|begin quotes?", "“"),
    (r"close quotes?|end quotes?|unquote", "”"),
    (r"hyphen", "-"),
]
_SPOKEN_RE = [
    # Whisper often wraps the spoken word in its own punctuation: "Hello, comma, how".
    (re.compile(rf"[,.]?\s*(?<![\wऀ-ॿ])(?:{pat})(?![\wऀ-ॿ])\s*[,.]?", re.IGNORECASE), sym)
    for pat, sym in _SPOKEN
]
# "period" is common as a real word ("a period of time"); only treat it as
# punctuation at the very end of an utterance.
_TRAILING_PERIOD = re.compile(r"[,.]?\s*\bperiod\b[.!]?\s*$", re.IGNORECASE)


def _literal(text: str) -> Callable[[re.Match[str]], str]:
    """A replacement for ``re.sub`` that is inserted as it is, backslashes included."""
    return lambda _match: text


def spoken_punctuation(text: str) -> str:
    for rx, sym in _SPOKEN_RE:
        if sym in ("\n", "\n\n"):
            text = rx.sub(_literal(sym), text)
        elif sym in ("(", "“"):
            text = rx.sub(_literal(" " + sym), text)
        else:
            text = rx.sub(_literal(sym + " "), text)
    text = _TRAILING_PERIOD.sub(".", text)
    # Tidy spaces the substitutions left behind.
    text = re.sub(r"[ \t]+([,.;:!?)”…])", r"\1", text)
    text = re.sub(r"([(“])[ \t]+", r"\1", text)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"([,;:])(?=[.?!])", "", text)  # ", ." -> "."
    return text.strip(" \t")


# --------------------------------------------------------------------------
# Rule-based polishing
# --------------------------------------------------------------------------

_FILLERS = re.compile(r"(?<!\w)(?:u+m+|u+h+m*|e+r+m+|h+m+|m{2,}|a+h+)(?!\w)[,.]?\s*", re.IGNORECASE)
_DEDUP_WORDS = {
    "the", "a", "an", "to", "of", "and", "in", "on", "for", "it", "i", "we", "you",
    "with", "at", "my", "this", "but", "or", "so", "be", "was", "are", "will", "can",
}
_DEDUP = re.compile(r"\b([A-Za-z]+)(?:\s+\1\b)+", re.IGNORECASE)
_PRONOUN_I = re.compile(r"(?<![\w'])i(?=(?:'(?:m|ve|ll|d|s))?(?![\w']))")
_QUESTION_START = {
    "what", "why", "how", "when", "where", "who", "whom", "whose", "which", "is", "are",
    "am", "do", "does", "did", "can", "could", "would", "should", "will", "shall", "may",
    "have", "has", "had", "isn't", "aren't", "don't", "doesn't", "didn't", "won't",
    "kya", "kyun", "kaise", "kab", "kahan", "kaun",
}
# Common words that Whisper capitalises at the start of a segment even when the
# user only paused mid-sentence; safe to lowercase when continuing a sentence.
_COMMON_LOWER = set(
    """the a an and but or so then because if when while although though that which who
    to of in on at for with from by about into over after before under between through
    is are was were be been being am do does did done have has had will would can could
    shall should may might must not no yes it its this these those there here they them
    their we our us you your he him his she her my me some any all more most many much
    very really just also too only even still yet again already now today tomorrow
    yesterday please thanks thank okay ok well like as than such each every both either
    neither other another same new old good great small big first last next one two
    three four five six seven eight nine ten go going get got make made take took see
    saw know knew think thought want wanted need needed come came give gave say said
    tell told ask asked work working call called try tried use used let send sent""".split()
)
_SENTENCE_END = re.compile(r"[.!?।…]['\")”]*\s*$")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def remove_fillers(text: str) -> str:
    cleaned = _FILLERS.sub("", text)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def _dedupe(match: re.Match) -> str:
    word = match.group(1)
    return word if word.lower() in _DEDUP_WORDS else match.group(0)


def _capitalize_first_letter(s: str) -> str:
    for i, ch in enumerate(s):
        if ch.isalpha():
            return s[:i] + ch.upper() + s[i + 1:]
        if not (ch.isspace() or ch in "\"'(“‘"):
            return s
    return s


def ends_sentence(context: str) -> bool:
    """True if text typed so far ends a sentence (or is empty / ends a line)."""
    stripped = context.rstrip(" \t")
    return not stripped or stripped.endswith("\n") or bool(_SENTENCE_END.search(stripped))


def polish(
    text: str,
    context: str = "",
    *,
    capitalize: bool = True,
    end_punctuation: bool = True,
    fillers: bool = True,
    replacements: dict[str, str] | None = None,
) -> str:
    """Rule-based clean-up of one recognised phrase.

    ``context`` is the text already typed in this dictation session; it decides
    whether this phrase starts a new sentence or continues the previous one.
    """
    if fillers:
        text = remove_fillers(text)
    text = text.strip()
    if not text:
        return ""

    # Whisper marks trailing-off speech with "..."; the user is just pausing.
    trailing_off = bool(re.search(r"(?:\.\.\.|…)\s*$", text))
    text = re.sub(r"(?:\.\.\.|…)\s*$", "", text).rstrip()

    # Whitespace and punctuation spacing.
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +([,.;:!?।%)\]}])", r"\1", text)
    text = re.sub(r"([,;:!?।])(?=[^\s\d\"'”)\]}.,;:!?])", r"\1 ", text)
    text = re.sub(r"([(\[{]) +", r"\1", text)
    text = re.sub(r"([!?])\1+", r"\1", text)
    text = re.sub(r",{2,}", ",", text)

    text = _DEDUP.sub(_dedupe, text)
    text = _PRONOUN_I.sub("I", text)

    if replacements:
        text = apply_replacements(text, replacements)

    if capitalize:
        if ends_sentence(context):
            text = _capitalize_first_letter(text)
        else:
            first = re.match(r"\s*([A-Za-z']+)", text)
            if first and first.group(1)[0].isupper() and first.group(1)[1:].islower() \
                    and first.group(1).lower() in _COMMON_LOWER:
                start = first.start(1)
                text = text[:start] + text[start].lower() + text[start + 1:]
        text = re.sub(
            r"([.!?।]\s+|\n\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text
        )

    if end_punctuation and not trailing_off and len(text.split()) >= 4 \
            and unicodedata.category(text[-1])[0] in "LNM":
        if _DEVANAGARI.search(text) and not re.search(r"[A-Za-z]", text):
            text += "।"
        elif normalize_words(text).split()[0] in _QUESTION_START and ends_sentence(context):
            text += "?"
        else:
            text += "."
    return text


def apply_replacements(text: str, replacements: dict[str, str]) -> str:
    """User dictionary: replace whole words/phrases case-insensitively."""
    for spoken, written in sorted(replacements.items(), key=lambda kv: -len(kv[0])):
        if not spoken.strip():
            continue
        rx = re.compile(rf"(?<![\w]){re.escape(spoken.strip())}(?![\w])", re.IGNORECASE)
        text = rx.sub(_literal(written), text)
    return text


def join_for_typing(context: str, text: str, trailing_space: bool) -> str:
    """Decide the exact characters to type so phrases join naturally."""
    if not text:
        return ""
    out = text
    needs_lead = (
        not trailing_space
        and context
        and not context[-1].isspace()
        and not text[0].isspace()
        and text[0] not in ",.;:!?)]}”…।"
    )
    if needs_lead:
        out = " " + out
    if trailing_space and not out.endswith(("\n", " ", "\t")):
        out += " "
    return out


# --------------------------------------------------------------------------
# Wake phrase matching
# --------------------------------------------------------------------------

def match_wake_phrase(text: str, phrase: str, sensitivity: float) -> tuple[bool, str, float]:
    """Fuzzy-find ``phrase`` in recognised ``text``.

    Returns (matched, remainder after the phrase, best score). Tolerates typical
    recognition slips: "wake up" ~ "wakeup" ~ "wake-up" ~ "make up"...
    """
    from difflib import SequenceMatcher

    target = normalize_words(phrase)
    if not target:
        return False, "", 0.0
    target_nospace = target.replace(" ", "")
    raw_tokens = text.split()
    tokens = [(i, normalize_words(t)) for i, t in enumerate(raw_tokens)]
    tokens = [(i, t) for i, t in tokens if t]
    n = len(target.split())
    best, best_end = 0.0, -1
    for start in range(len(tokens)):
        for length in {max(1, n - 1), n, n + 1}:
            window = tokens[start:start + length]
            if len(window) < length:
                continue
            cand = " ".join(t for _, t in window)
            score = max(
                SequenceMatcher(None, cand, target).ratio(),
                SequenceMatcher(None, cand.replace(" ", ""), target_nospace).ratio(),
            )
            # Prefer windows near the start of the utterance: the wake phrase comes first.
            score -= 0.02 * start
            if score > best:
                best, best_end = score, window[-1][0]
    if best < sensitivity:
        return False, "", best
    remainder = " ".join(raw_tokens[best_end + 1:]).lstrip(" ,.;:!?-–—")
    return True, remainder, best
