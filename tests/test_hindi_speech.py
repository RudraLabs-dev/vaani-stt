"""Hindi sentences, read by people, through the real 'small' model.

'small' is the model of a fast computer, and the smallest that writes Hindi in Devanagari.
The recordings are in tests/hindi_speech. Skipped when the model is not downloaded.
"""

import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pytest

from vaani import asr, audio, config, models

RECORDINGS = Path(__file__).parent / "hindi_speech"
SENTENCES = {
    "calcium": "कैल्शियम और पोटैशियम जैसे तत्वों को धातु माना जाता है बेशक चांदी और सोने जैसी धातुएं भी हैं",
    "solanki-1": "पुलिस अधीक्षक चंद्र शेखर सोलंकी ने कहा कि आरोपी ढके हुए चेहरे के साथ अदालत में पेश हुए थे",
    "solanki-2": "पुलिस अधीक्षक चंद्र शेखर सोलंकी ने कहा कि आरोपी ढके हुए चेहरे के साथ अदालत में पेश हुए थे",
    "television": "टेलीविजन रिपोर्टों में प्लांट से निकलने वाला सफेद धुआं दिखाया गया है",
    "luna": "लूना को साथी पहलवानों ने भी श्रद्धांजलि दी",
    "sea": "यह समुद्र के नीचे पतला और ऊँचे क्षेत्रों के नीचे मोटा होता है",
    "plants": "पौधे फ़ोटोसिंथेसिस द्वारा सूर्य से अपना भोजन बनाते हैं वह छाया भी देते हैं",
}
pytestmark = pytest.mark.skipif(not models.whisper_available("small"), reason="the 'small' model is not downloaded")


@pytest.fixture(scope="module")
def transcriber():
    settings = config.Settings()
    settings.general.mode = "offline"
    settings.general.language, settings.general.languages = "auto", ["en", "hi"]
    settings.asr.offline_model = "small"
    return asr.Transcriber(settings)


def letters(text: str) -> str:
    """Only what is heard: no punctuation, no spaces, one spelling for each letter."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c)[0] in "LM")


def in_both(text: str, said: str) -> list:
    """The parts that the text has in common with what was said, in the same order."""
    return SequenceMatcher(None, text, said, autojunk=False).get_matching_blocks()[:-1]


def share_in(text: str, said: str) -> float:
    """How much of what was said is in the text: 0 to 1."""
    return sum(part.size for part in in_both(text, said)) / len(said)


def lost_at_the_end(text: str, said: str) -> int:
    """How many letters the text is short of, from the last part that both have. A misspelled
    last word is about as long as the right one, so only a missing one counts."""
    last = in_both(text, said)[-1]
    return (len(said) - last.b) - (len(text) - last.a)


@pytest.mark.parametrize("name", SENTENCES)
def test_a_hindi_sentence_is_written_as_it_was_said(transcriber, name):
    heard = transcriber.transcribe(audio.read_wav(RECORDINGS / f"{name}.wav"))
    text, said = letters(heard.text), letters(SENTENCES[name])
    assert heard.language == "hi"
    assert "\ufffd" not in heard.text, "half a letter: the text was cut"
    assert not re.search(r"(.{1,4}?)\1{5}", heard.text), "the same letters again and again"
    # The model misspells many words, and not the same ones on every processor. So these limits only
    # catch a text that is mostly something else, or that lost its last word.
    assert share_in(text, said) > 0.5, heard.text
    assert lost_at_the_end(text, said) < 2, f"the end is missing: {heard.text}"
