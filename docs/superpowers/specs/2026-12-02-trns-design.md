# trns — design

Date: 2026-12-02 · Status: awaiting approval

## Intent

A small command-line translator for a language learner. Type a word, see it in
several languages at once. A second mode adds where the word comes from and how
it is used, in the spirit of an etymological dictionary. Replaces
translate-shell, which stopped working well.

## Goals

- `trns <word>` prints the word in every configured language.
- `trns -c <word>` adds origin, usage and an example per language.
- Starting languages: English, German, Russian, Bulgarian, Japanese.
- Japanese shows the Latin pronunciation under each symbol.
- The language model behind it can be exchanged by editing one config line.
- Runs on another Linux machine with nothing more than Python and the provider.
- Clean, plain terminal output. KISS.

## Non-goals (wanna-do list, not built now)

- Passages and song lyrics.
- Phone access.
- Offline provider (local model via Ollama).
- Anthropic API provider.

## Anti-goals

- Lock screen integration: rejected on security grounds.
- Shadowing the coreutils `tr` command.
- Dependencies beyond the Python standard library.

## Constraints

- Arch Linux, Python 3.11+ (for `tomllib`).
- Claude Max covers the `claude` program, not the API. The first provider
  therefore calls `claude -p`.
- This laptop (Ryzen 5 5500U, no dedicated GPU) is too slow and small models
  too unreliable for context mode, so local is deferred.

## Approaches

| | A. `claude -p` | B. Anthropic API | C. Ollama local |
|---|---|---|---|
| Cost | covered by Max | separate bill | free |
| Speed | a few seconds startup | about a second | slow here |
| Other machine | needs Claude Code logged in | needs a key | needs model |

Chosen: **A**, because the subscription is already paid for. B and C must stay
drop-in additions.

## Design

### Shape

One Python script, `trns`, linked into `~/.local/bin`. Three parts inside it:

1. **Provider**: a function `(system_prompt, user_prompt, model) -> text`.
   Providers live in a dict keyed by name. Only `claude_cli` exists now. Adding
   one means adding one function and one dict entry.
2. **Prompt and parsing**: shared by all providers. The model is asked for JSON
   only; the script validates it.
3. **Formatter**: turns the parsed result into terminal text.

### Config

`~/.config/trns/config.toml`, created with defaults on first run:

```toml
provider = "claude_cli"
model = "haiku"            # plain mode
context_model = "sonnet"   # context mode
languages = ["en", "de", "ru", "bg", "ja"]
explain_in = "source"      # or a fixed language code such as "de"
```

### Command line

```
trns [-c] [-f LANG] [-t LANG,LANG,...] WORD...
```

- `-c` context mode.
- `-f` force the source language (default: detected by the model).
- `-t` override the target languages for one call.
- Several words are joined and treated as one short phrase.

### Output

Plain mode:

```
$ trns food
en  food
de  Essen, Nahrung
ru  еда
bg  храна
ja  食  べ  物
    ta  be  mono
```

Context mode prints the same table, then one block per language:

```
de  Essen
    Herkunft   ahd. ezzan, germ. *etaną, idg. *h₁ed- "essen"
    Gebrauch   neutral; substantivierter Infinitiv
    Beispiel   Das Essen ist fertig.
```

- All configured languages are listed, including the source language.
- Up to three alternatives per language, comma separated.
- No colour.

### Japanese pronunciation

- Hepburn romanisation, in both modes.
- The model returns Japanese as a list of `[symbol, romaji]` pairs. A pair is
  normally one character. Characters that cannot be read apart stay together
  in one pair: small-kana combinations (きょ → kyo) and compounds with an
  indivisible reading (今日 → kyō).
- The formatter prints two lines in columns. Each column is as wide as the
  wider of the symbol (East Asian wide characters count as two cells) and its
  romaji, plus two spaces.
- With several alternatives, each alternative gets its own pair of lines.

### Errors

One line on stderr and a non-zero exit code for: `claude` not installed, not
logged in, timeout (60 s), or a reply that is not valid JSON in the expected
shape. No automatic retry.

### Tests

Standard-library `unittest`, run with a fake provider, no network:

- column alignment of the Japanese lines, including wide characters
- JSON validation: good reply, malformed reply, missing language
- config defaults and `-t` / `-f` overrides

## Calls made by Claude, not decided by the user

- Python, single file, standard library only.
- Haiku for plain mode, Sonnet for context mode.
- Explanations written in the language of the input word by default.
- Hepburn romanisation; no transliteration for Russian or Bulgarian.
- Flags `-f` and `-t`; no colour; up to three alternatives.
- Content of a context block: origin, usage, one example sentence.

## Left to the builder

- Exact `claude -p` flags. Requirements: no tools, no session saved, and the
  user's hooks and plugins must not load (they add seconds and a large
  context to every call). Verify that the chosen flags still authenticate
  with the Max login.
- Exact prompt wording and JSON schema.
- Measure real latency of both modes and report it.
