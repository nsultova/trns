# trns

Translate a word into several languages at once, from the terminal.
A second mode adds origin, usage and an example sentence per language.

```
$ trns food
en  food
de  Essen, Lebensmittel
ru  еда, пища
bg  храна
ja  食  べ  物
    ta  be  mono
```

Japanese shows the Hepburn romanisation under each symbol.

![trns tangible, then trns --help](img/trns-basic.png)

## Install

Needs Python 3.11+ and [Claude Code](https://claude.com/claude-code), installed
and logged in. No other dependencies.

```
ln -s "$PWD/trns.py" ~/.local/bin/trns
```

## Usage

```
trns [-c] [-f LANG] [-t LANG,LANG,...] WORD...
```

| Flag | Meaning |
|------|---------|
| `-c` | context mode: origin, usage, one example per language |
| `-f LANG` | source language (default: detected) |
| `-t LANG,LANG` | target languages for this call |

![trns -c tangible: origin, usage and an example per language](img/trns-context.png)

In a terminal, long context lines wrap to the window width; piped output
keeps one line per field.

Several words are treated as one short phrase. Put `--` before a word that
starts with a dash: `trns -- -ness`.

## Config

`~/.config/trns/config.toml` is created on first run.

| Key | Default | Meaning |
|-----|---------|---------|
| `provider` | `"claude_cli"` | which provider function answers |
| `model` | `"haiku"` | model for plain mode |
| `context_model` | `"sonnet"` | model for context mode |
| `languages` | `["en", "de", "ru", "bg", "ja"]` | languages shown, in this order |
| `explain_in` | `"source"` | language of the explanations: the input word's language, or a fixed code such as `"de"` |

## Adding a provider

A provider is a function `(system_prompt, user_prompt, model) -> str` in
`trns.py`. Write one, add it to the `PROVIDERS` dict, and set `provider` in the
config. Prompts, reply checking and formatting are shared.

The `claude_cli` provider calls `claude -p` with tools off, no saved session and
`--setting-sources ""`, so personal hooks and plugins do not load.

## Speed

Measured on a Ryzen 5 5500U laptop, 2026-12-02, one run each: plain mode about
5.5 s, context mode about 8 s. Most of that is the model call.

## Tests

```
python -m unittest discover -s tests
```

## Wanna-do

- passages and song lyrics
- use from the phone
- offline provider (local model via Ollama)
- Anthropic API provider (faster, billed separately)
- lookup history file: repeated words answer instantly, and the file doubles
  as a vocabulary list
