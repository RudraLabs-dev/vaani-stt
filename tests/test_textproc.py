from vaani import textproc as tp


def test_commands_whole_utterance():
    assert tp.parse_command("Stop listening.").kind == "stop"
    assert tp.parse_command("Delete that!").kind == "delete_last"
    assert tp.parse_command("New line") == tp.Command("text", "\n")
    assert tp.parse_command("नई लाइन") == tp.Command("text", "\n")
    assert tp.parse_command("go to sleep", ("Go to sleep",)).kind == "stop"
    # A command embedded in a sentence is dictation, not a command.
    assert tp.parse_command("please delete that file") is None


def test_spoken_punctuation():
    assert tp.spoken_punctuation("hello comma how are you question mark") == "hello, how are you?"
    assert tp.spoken_punctuation("Hello, comma, how are you?") == "Hello, how are you?"
    assert tp.spoken_punctuation("dear sir new line thanks full stop") == "dear sir\nthanks."
    assert tp.spoken_punctuation("it was a long period of time") == "it was a long period of time"
    assert tp.spoken_punctuation("that is all period") == "that is all."
    assert tp.spoken_punctuation("he said open quote hi close quote") == "he said “hi”"


def test_fillers_and_dedupe():
    assert tp.polish("um so I I think uh the the plan works") == "So I think the plan works."
    # Intentional repetition (very common in Hindi/Hinglish) is kept.
    assert "dheere dheere" in tp.polish("chalo dheere dheere chalte hain")


def test_pronoun_i_and_spacing():
    assert tp.polish("i think i'm right ,but i am not sure") == "I think I'm right, but I am not sure."


def test_capitalisation_follows_context():
    assert tp.polish("market yesterday", context="I went to the") == "market yesterday"
    assert tp.polish("Market yesterday and bought apples", context="I went to the") \
        == "Market yesterday and bought apples."  # not a common word: left alone
    assert tp.polish("The market was busy", context="I went out. ") == "The market was busy."
    assert tp.polish("And then we left", context="We ate") == "and then we left."
    assert tp.polish("what time is the meeting") == "What time is the meeting?"


def test_trailing_ellipsis_removed_and_devanagari_danda():
    assert tp.polish("I was thinking that...") == "I was thinking that"
    assert tp.polish("मैं कल बाजार जाऊंगा") == "मैं कल बाजार जाऊंगा।"


def test_replacements():
    assert tp.polish("send it to vaani team", replacements={"vaani": "Vaani"}) == "Send it to Vaani team."


def test_join_for_typing():
    assert tp.join_for_typing("", "Hello.", trailing_space=True) == "Hello. "
    assert tp.join_for_typing("Hello.", "How are you?", trailing_space=False) == " How are you?"
    assert tp.join_for_typing("Hi\n", "there", trailing_space=False) == "there"
    assert tp.join_for_typing("Hi", "\n", trailing_space=True) == "\n"


def test_wake_phrase_matching():
    ok, rest, _ = tp.match_wake_phrase("Wake up. Write an email to Ravi.", "wake up", 0.75)
    assert ok and rest == "Write an email to Ravi."
    assert tp.match_wake_phrase("Wakeup!", "wake up", 0.75)[0]
    assert tp.match_wake_phrase("Hey Vaani", "hey vani", 0.75)[0]
    assert not tp.match_wake_phrase("I had breakfast early", "wake up", 0.75)[0]
