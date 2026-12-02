#!/usr/bin/env python3
"""trns: translate a word into several languages at once."""
import argparse
import os
import tomllib
from pathlib import Path


class TrnsError(Exception):
    """Any failure the user should see as a single line."""


DEFAULT_CONFIG = {
    "provider": "claude_cli",
    "model": "haiku",
    "context_model": "sonnet",
    "languages": ["en", "de", "ru", "bg", "ja"],
    "explain_in": "source",
}

# tomllib cannot write, so the default file is a literal that mirrors DEFAULT_CONFIG.
DEFAULT_CONFIG_TOML = """\
provider = "claude_cli"
model = "haiku"            # plain mode
context_model = "sonnet"   # context mode (-c)
languages = ["en", "de", "ru", "bg", "ja"]
explain_in = "source"      # or a fixed language code such as "de"
"""

CONFIG_PATH = (
    Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "trns" / "config.toml"
)


def load_config(path: Path) -> dict:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")
    try:
        with open(path, "rb") as f:
            return {**DEFAULT_CONFIG, **tomllib.load(f)}
    except (tomllib.TOMLDecodeError, OSError) as e:
        raise TrnsError(f"cannot read config {path}: {e}") from e


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="trns", description="Translate a word into several languages at once."
    )
    p.add_argument("-c", "--context", action="store_true",
                   help="add origin, usage and an example per language")
    p.add_argument("-f", "--from", dest="source", metavar="LANG",
                   help="source language (default: detected)")
    p.add_argument("-t", "--to", metavar="LANG,LANG",
                   type=lambda s: [x.strip() for x in s.split(",") if x.strip()],
                   help="target languages for this call")
    p.add_argument("words", nargs="+", metavar="WORD")
    return p.parse_args(argv)
