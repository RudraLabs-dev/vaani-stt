# Voice Commands

Vaani understands two kinds of spoken instructions while you dictate:

- **Commands** are whole phrases on their own, like “delete that”. Pause before and after them.
- **Spoken punctuation** works inside a sentence: “hello comma how are you question mark”
  becomes “Hello, how are you?”.

Turn either off in **Settings → Grammar → Built-in rules**.

## Commands

Say the command as a phrase by itself. If you say it inside a sentence, it is typed as
normal text.

| Say | What happens |
|---|---|
| “stop listening”, “stop dictation”, “stop voice typing”, “stop typing”, “sunna band karo”, “बंद करो” | Stops voice typing |
| your own stop phrase (Settings → Wake word → Stop phrase) | Stops voice typing, even when the wake phrase is off |
| “delete that”, “scratch that”, “undo that”, “erase that”, “delete karo”, “ise mitao”, “इसे मिटाओ” | Deletes the last phrase Vaani typed (once) |
| “new line”, “next line”, “newline”, “nayi line”, “नई लाइन”, “अगली लाइन” | Line break |
| “new paragraph”, “next paragraph”, “naya paragraph”, “नया पैराग्राफ” | Two line breaks |
| “press enter”, “enter”, “hit enter”, “send it” | Presses Enter |
| “press tab”, “tab key” | Presses Tab |
| “backspace”, “press backspace” | Presses Backspace |

Short commands are easy to mishear. When a phrase is shorter than two seconds and is not a
command, Vaani listens to it a second time with a bias towards command words, and uses that
result only if it is an exact command.

## Spoken punctuation

| Say | Typed |
|---|---|
| “comma”, “अल्प विराम” | , |
| “full stop”, “पूर्ण विराम” | . |
| “period” (only at the very end of a phrase) | . |
| “question mark”, “प्रश्नवाचक चिह्न”, “सवालिया निशान” | ? |
| “exclamation mark”, “exclamation point”, “विस्मयादिबोधक चिह्न” | ! |
| “colon” | : |
| “semicolon”, “semi colon” | ; |
| “hyphen” | - |
| “ellipsis”, “dot dot dot” | … |
| “open bracket”, “open parenthesis” / “close bracket”, “close parenthesis” | ( ) |
| “open quote”, “begin quote” / “close quote”, “end quote”, “unquote” | “ ” |
| “new line”, “next line”, “नई लाइन” | line break |
| “new paragraph”, “नया पैराग्राफ” | two line breaks |

“Period” counts only at the end of a phrase, so “a period of time” is typed as words.

## Automatic clean-up (built-in rules)

These rules run on every phrase, offline and instantly. Each one can be turned off in
**Settings → Grammar**.

| Rule | Example |
|---|---|
| Capitalise the start of each sentence and the word “I” | “i think so” → “I think so” |
| Keep a continuing sentence in lower case | after “I went to”, the next phrase “The market” → “the market” |
| Add a full stop at the end of sentences of four or more words | “I will call you tomorrow” → “I will call you tomorrow.” |
| Add a question mark when the sentence starts with a question word | “what time is the meeting” → “What time is the meeting?” |
| End Hindi sentences in Devanagari with a danda | “मैं घर जा रहा हूँ” → “मैं घर जा रहा हूँ।” |
| Remove fillers | “um”, “uh”, “hmm”, “erm” are dropped |
| Remove accidental repeats of small words | “the the report” → “the report” |
| Fix spacing around punctuation | “hello , world” → “hello, world” |

Whisper writes “…” when you trail off mid-sentence. Vaani removes it and treats the pause
as a continuation, not the end of a sentence.

## My words

**Settings → Grammar → My words** is a list of “when I say this, type that” pairs, for
example `vaani` → `Vaani` or `rudra labs` → `Rudra Labs`. Matching ignores case and only
replaces whole words. The list is applied last, after every grammar engine.

## Hands-free start

To start dictation by voice instead of the shortcut, see [Wake Phrase](Wake-Phrase).
