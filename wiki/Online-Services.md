# Online Services

Vaani works fully offline. Online services are optional: they make recognition faster and
more accurate on a slow CPU, and give better grammar correction.

## What each mode does

| Mode | Speech recognition | Grammar engines |
|---|---|---|
| **Offline only** | Local Whisper only. Online providers are skipped even if configured | Only local ones: Ollama, and LanguageTool if its URL is `localhost` |
| **Hybrid** (default) | The online provider when a key is set and the service answers; local Whisper otherwise | All engines allowed |
| **Online only** | The online provider only. Without a key, or when it fails, the phrase is not typed and Vaani shows an error | All engines allowed |

**Fallback in hybrid mode:** when the online provider fails (no network, timeout, bad key,
server error), that phrase is recognised offline, and Vaani stays offline for the next
90 seconds instead of waiting for a timeout on every phrase. You do not have to do anything.

## Speech providers

Any service with an OpenAI-compatible `/audio/transcriptions` endpoint works.

| Provider | Base URL | Default model | Key from |
|---|---|---|---|
| **Groq** (default) | `https://api.groq.com/openai/v1` | `whisper-large-v3-turbo` | Settings, or `GROQ_API_KEY` |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini-transcribe` | Settings, or `OPENAI_API_KEY` |
| **Custom** | yours | yours | Settings |

Set it up in **Settings → Speech → Online recognition**: choose the provider and paste the
API key. Leave *Base URL* and *Model* empty to use the provider defaults.

A key pasted in Settings is used first. Environment variables work only if the Vaani
process can see them. Vaani started from the app grid or at login does not see variables
exported in `~/.bashrc`, so pasting the key in Settings is the most reliable way.

Check it with `vaani doctor`: the line *Online speech* shows ✔ when a key is found.

**What is sent for each phrase:** the audio of that phrase (as WAV), the language if you
set one, and a short text hint made of your *My vocabulary* words and the last 200 or so
characters you dictated in this session (it helps with names and continuity).

## Grammar engines

The built-in rules always run first, offline. Then **one** engine can improve the phrase.
Grammar engines only see phrases of two or more words.

| Engine | Runs | Set up |
|---|---|---|
| `rules` | Built-in rules only | Nothing |
| `claude` | Online | Credentials (below) |
| `languagetool` | Online (public server) or local (your own server) | Nothing for the public server |
| `ollama` | Local | Install Ollama and a model |
| `auto` (default) | The best engine you have set up, allowed by the mode | |

**Automatic** only uses services you have set up. It never sends your text to a service
just because it is reachable. It tries, in order:

- in **hybrid** and **online** mode: Claude (only if you set up Claude credentials) →
  LanguageTool (only if its URL is `localhost`) → Ollama;
- in **offline** mode: Ollama → LanguageTool (only if its URL is `localhost`).

So with the defaults and no Claude credentials, Automatic keeps all text on your computer:
it uses Ollama if it runs, and the built-in rules otherwise. The public LanguageTool server
is used only when you choose **LanguageTool** as the engine yourself.

Claude credentials count as set up wherever they come from: a key in Settings, an
`ANTHROPIC_API_KEY` in Vaani's environment, or an `ant auth login` sign-in, even one made
for another tool. `vaani doctor` shows whether Vaani finds them. If you do not want Claude,
choose another engine instead of Automatic.

It uses the first engine that works. If an engine fails (no network, no credentials,
timeout), Vaani skips it for 2 minutes, or for an hour when the credentials are wrong, and
types the rules-only result in the meantime. Dictation never waits on a broken service.

### Claude

Best quality. Vaani needs one of these:

- `ant auth login` (sign in with the Claude Console), or
- the `ANTHROPIC_API_KEY` environment variable, or
- a key in **Settings → Grammar → Claude API key**.

The default model is **Claude Opus 5.5** at low effort, to keep each correction quick.
Choose **Claude Haiku 5.5** for the lowest cost and latency, or Sonnet 5.5 in between.
For the models that support it, Vaani turns on Anthropic's server-side refusal fallback.
If Claude still declines a phrase, Vaani moves on to the next engine, or types the
rules-only result.

Claude receives the phrase and up to 400 characters of the text typed just before it (for
capitalisation and continuity). The prompt treats your dictation as text to correct, never
as instructions. Answers that are clearly not a correction (much longer or shorter than the
phrase) are thrown away.

### LanguageTool

- Choose **LanguageTool** as the engine to use the free public server
  `https://api.languagetool.org/v2`. It has rate limits, and your text leaves the computer.
  Automatic never uses the public server.
- To keep it on your computer, run your own LanguageTool server and enter its URL, for
  example `http://localhost:8081/v2`. Automatic then uses it too, in every mode.
- LanguageTool does not support Hindi, so Devanagari phrases are skipped.
- Spelling changes are off by default, because they often “correct” names. Turn on *Let
  LanguageTool change spelling too* if you want them.

### Ollama (local LLM)

```bash
ollama pull llama3.2
```

Then choose **Local LLM via Ollama** as the engine (or keep Automatic). The default server is
`http://localhost:11434`. Any chat model works. Bigger models correct better but are
slower. Vaani checks whether Ollama is running at most once a minute and skips it when it
is not.

## Cost

Vaani sends one request per phrase to each online service it uses. Check your provider's
pricing. Groq and Claude Haiku are the cheapest choices. To spend nothing, use offline mode.
