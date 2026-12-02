import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import trns  # noqa: E402


class ConfigTest(unittest.TestCase):
    def test_first_run_writes_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trns" / "config.toml"
            cfg = trns.load_config(p)
            self.assertTrue(p.exists())
            self.assertEqual(cfg, trns.DEFAULT_CONFIG)
            self.assertEqual(trns.load_config(p), trns.DEFAULT_CONFIG)  # round-trips

    def test_file_overrides_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text('languages = ["en", "ja"]\n')
            cfg = trns.load_config(p)
            self.assertEqual(cfg["languages"], ["en", "ja"])
            self.assertEqual(cfg["model"], "haiku")

    def test_malformed_config_is_trns_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text("languages = [\n")
            with self.assertRaises(trns.TrnsError) as e:
                trns.load_config(p)
            self.assertIn(str(p), str(e.exception))


class ArgsTest(unittest.TestCase):
    def test_defaults(self):
        a = trns.parse_args(["food"])
        self.assertEqual((a.context, a.source, a.to, a.words), (False, None, None, ["food"]))

    def test_flags(self):
        a = trns.parse_args(["-c", "-f", "de", "-t", "en, ja", "guten", "Tag"])
        self.assertEqual((a.context, a.source, a.to, a.words), (True, "de", ["en", "ja"], ["guten", "Tag"]))

    def test_word_starting_with_dash_after_double_dash(self):
        self.assertEqual(trns.parse_args(["--", "-ness"]).words, ["-ness"])


GOOD = {"source": "en", "entries": [
    {"lang": "ja", "terms": [[["食", "ta"], ["べ", "be"], ["物", "mono"]]]},
    {"lang": "de", "terms": ["Essen", "Nahrung"]},
    {"lang": "fr", "terms": ["nourriture"]},
]}


class ParseReplyTest(unittest.TestCase):
    def test_good_reply_ordered_and_filtered(self):
        r = trns.parse_reply(json.dumps(GOOD), ["de", "ja"], context=False)
        self.assertEqual([e["lang"] for e in r["entries"]], ["de", "ja"])
        self.assertEqual(r["entries"][0]["terms"], ["Essen", "Nahrung"])

    def test_fenced_reply_with_prose(self):
        raw = "Here you go:\n```json\n" + json.dumps(GOOD) + "\n```\n"
        self.assertEqual(len(trns.parse_reply(raw, ["de", "ja"], False)["entries"]), 2)

    def test_not_json(self):
        with self.assertRaises(trns.TrnsError):
            trns.parse_reply("sorry, I cannot", ["de"], False)

    def test_missing_language_named_in_error(self):
        with self.assertRaises(trns.TrnsError) as e:
            trns.parse_reply(json.dumps(GOOD), ["de", "ru"], False)
        self.assertIn("ru", str(e.exception))

    def test_ja_term_must_be_pairs(self):
        bad = {"source": "en", "entries": [{"lang": "ja", "terms": ["食べ物"]}]}
        with self.assertRaises(trns.TrnsError):
            trns.parse_reply(json.dumps(bad), ["ja"], False)

    def test_empty_terms_rejected(self):
        bad = {"source": "en", "entries": [{"lang": "de", "terms": []}]}
        with self.assertRaises(trns.TrnsError):
            trns.parse_reply(json.dumps(bad), ["de"], False)

    def test_context_required_in_context_mode(self):
        with self.assertRaises(trns.TrnsError):
            trns.parse_reply(json.dumps(GOOD), ["de"], context=True)

    def test_context_labels_default_to_english(self):
        d = {"source": "en", "entries": [{"lang": "de", "terms": ["Essen"],
             "context": {"origin": "o", "usage": "u", "example": "x"}}]}
        r = trns.parse_reply(json.dumps(d), ["de"], context=True)
        self.assertEqual(r["labels"], {"origin": "Origin", "usage": "Usage", "example": "Example"})


class PromptTest(unittest.TestCase):
    def test_user_prompt_carries_text_verbatim(self):
        _, user = trns.build_prompts('a "b" $c', ["en", "de"], None, False, "source")
        self.assertIn('<text>a "b" $c</text>', user)

    def test_system_prompt_lists_languages_and_mode(self):
        sys_plain, _ = trns.build_prompts("x", ["en", "bg"], None, False, "source")
        sys_ctx, _ = trns.build_prompts("x", ["en", "bg"], "de", True, "de")
        self.assertIn("bg", sys_plain)
        self.assertNotIn("origin", sys_plain)
        self.assertIn("origin", sys_ctx)


class FormatTest(unittest.TestCase):
    def test_plain_table(self):
        r = {"source": "en", "entries": [
            {"lang": "de", "terms": ["Essen", "Nahrung"]},
            {"lang": "ja", "terms": [[["食", "ta"], ["べ", "be"], ["物", "mono"]]]}]}
        self.assertEqual(trns.format_result(r, False),
            "de  Essen, Nahrung\n"
            "ja  食  べ  物\n"
            "    ta  be  mono")

    def test_wide_group_and_long_romaji(self):
        r = {"source": "en", "entries": [{"lang": "ja", "terms": [
            [["きょ", "kyo"], ["う", "u"]],
            [["私", "watashi"], ["、", ""]]]}]}
        self.assertEqual(trns.format_result(r, False),
            "ja  きょ  う\n"
            "    kyo   u\n"
            "    私       、\n"
            "    watashi")

    def test_no_trailing_whitespace(self):
        r = {"source": "en", "entries": [{"lang": "ja", "terms": [[["物", "mono"], ["。", ""]]]}]}
        for line in trns.format_result(r, False).splitlines():
            self.assertEqual(line, line.rstrip())

    def test_context_block(self):
        r = {"source": "de",
             "labels": {"origin": "Herkunft", "usage": "Gebrauch", "example": "Beispiel"},
             "entries": [{"lang": "de", "terms": ["Essen"],
                          "context": {"origin": "ahd. ezzan", "usage": "neutral",
                                      "example": "Das Essen ist fertig."}}]}
        self.assertEqual(trns.format_result(r, True),
            "de  Essen\n"
            "\n"
            "de  Essen\n"
            "    Herkunft   ahd. ezzan\n"
            "    Gebrauch   neutral\n"
            "    Beispiel   Das Essen ist fertig.")


if __name__ == "__main__":
    unittest.main()
