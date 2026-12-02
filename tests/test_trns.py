import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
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


REPLY = json.dumps({"source": "en", "entries": [{"lang": "de", "terms": ["Essen"]}]})


def run(argv, cfg_text='languages = ["de"]\n', provider=None):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "config.toml"
        p.write_text(cfg_text)
        out, err = io.StringIO(), io.StringIO()
        fake = provider or (lambda s, u, m: REPLY)
        with mock.patch.dict(trns.PROVIDERS, {"claude_cli": fake}), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = trns.main(argv, config_path=p)
        return code, out.getvalue(), err.getvalue()


class MainTest(unittest.TestCase):
    def test_happy_path(self):
        self.assertEqual(run(["food"]), (0, "de  Essen\n", ""))

    def test_model_per_mode(self):
        seen = []

        def fake(s, u, m):
            seen.append(m)
            return REPLY
        run(["food"], provider=fake)
        run(["-c", "food"], provider=fake)   # fails validation, model still recorded
        self.assertEqual(seen, ["haiku", "sonnet"])

    def test_words_joined_and_passed_verbatim(self):
        seen = []

        def fake(s, u, m):
            seen.append(u)
            return REPLY
        run(["--", "-rf", "$(x)", "`y`"], provider=fake)
        self.assertIn("<text>-rf $(x) `y`</text>", seen[0])

    def test_bad_reply_is_one_line_error(self):
        code, out, err = run(["food"], provider=lambda s, u, m: "nope")
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.startswith("trns: "))
        self.assertEqual(err.count("\n"), 1)

    def test_unknown_provider(self):
        code, _, err = run(["food"], cfg_text='provider = "nope"\n')
        self.assertEqual(code, 1)
        self.assertIn("claude_cli", err)

    def test_malformed_config(self):
        code, _, err = run(["food"], cfg_text="languages = [\n")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("trns: "))

    def test_blank_text_is_error_without_calling_provider(self):
        called = []
        code, _, err = run(["  "], provider=lambda s, u, m: called.append(1) or REPLY)
        self.assertEqual((code, called), (1, []))
        self.assertTrue(err.startswith("trns: "))

    def test_languages_must_be_list_of_strings(self):
        code, _, err = run(["food"], cfg_text='languages = "en"\n')
        self.assertEqual(code, 1)
        self.assertIn("languages", err)

    def test_uppercase_codes_match_lowercase_reply(self):
        seen = []

        def fake(s, u, m):
            seen.append(s)
            return REPLY
        code, out, _ = run(["-t", "DE", "food"], cfg_text='languages = ["EN"]\n', provider=fake)
        self.assertEqual((code, out), (0, "de  Essen\n"))
        self.assertNotIn("EN", seen[0])  # -t replaced the configured languages

    def test_reply_codes_are_case_insensitive(self):
        raw = json.dumps({"source": "en", "entries": [{"lang": "DE", "terms": ["Essen"]}]})
        self.assertEqual(run(["food"], provider=lambda s, u, m: raw)[:2], (0, "de  Essen\n"))

    def test_provider_of_wrong_type_is_one_line_error(self):
        code, _, err = run(["food"], cfg_text='provider = ["claude_cli"]\n')
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("trns: "))

    def test_config_not_utf8_is_one_line_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_bytes(b'model = "\xff"\n')
            with self.assertRaises(trns.TrnsError):
                trns.load_config(p)

    def test_unwritable_config_dir_is_trns_error(self):
        with tempfile.TemporaryDirectory() as d:
            blocker = Path(d) / "file"
            blocker.write_text("x")
            with self.assertRaises(trns.TrnsError):
                trns.load_config(blocker / "trns" / "config.toml")


class ClaudeCliTest(unittest.TestCase):
    def test_no_shell_and_text_on_stdin(self):
        with mock.patch("subprocess.run") as r:
            r.return_value = mock.Mock(returncode=0, stdout="{}", stderr="")
            trns.claude_cli("SYS", "<text>-rf $(x) `y`</text>", "haiku")
        args, kw = r.call_args
        self.assertIsInstance(args[0], list)
        self.assertNotIn("shell", {k for k, v in kw.items() if v})
        self.assertEqual(kw["input"], "<text>-rf $(x) `y`</text>")
        self.assertEqual(kw["timeout"], 60)

    def test_missing_binary(self):
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(trns.TrnsError):
                trns.claude_cli("s", "u", "haiku")

    def test_unrunnable_binary(self):
        with mock.patch("subprocess.run", side_effect=PermissionError):
            with self.assertRaises(trns.TrnsError):
                trns.claude_cli("s", "u", "haiku")

    def test_timeout(self):
        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("claude", 60)):
            with self.assertRaises(trns.TrnsError):
                trns.claude_cli("s", "u", "haiku")

    def test_nonzero_exit_uses_first_stderr_line(self):
        with mock.patch("subprocess.run") as r:
            r.return_value = mock.Mock(returncode=1, stdout="", stderr="Not logged in\nmore\n")
            with self.assertRaises(trns.TrnsError) as e:
                trns.claude_cli("s", "u", "haiku")
        self.assertEqual(str(e.exception), "Not logged in")


JA_CTX = {"source": "de", "entries": [{"lang": "ja", "terms": [[["猫", "neko"]]],
          "context": {"origin": "o", "usage": "u", "example": "猫が寝ています。 (Die Katze schläft.)",
                      "romaji": "Neko ga  nete imasu."}}]}


class ExampleRomajiTest(unittest.TestCase):
    def test_romaji_line_under_japanese_example(self):
        r = trns.parse_reply(json.dumps(JA_CTX), ["ja"], context=True)
        self.assertEqual(trns.format_result(r, True).splitlines()[-2:], [
            "    Example   猫が寝ています。 (Die Katze schläft.)",
            "              Neko ga nete imasu."])

    def test_missing_romaji_is_tolerated(self):
        d = json.loads(json.dumps(JA_CTX))
        del d["entries"][0]["context"]["romaji"]
        r = trns.parse_reply(json.dumps(d), ["ja"], context=True)
        self.assertTrue(trns.format_result(r, True).endswith("(Die Katze schläft.)"))

    def test_prompt_asks_for_example_romaji_only_with_ja(self):
        with_ja, _ = trns.build_prompts("x", ["de", "ja"], None, True, "source")
        without, _ = trns.build_prompts("x", ["de", "ru"], None, True, "source")
        self.assertIn('"romaji"', with_ja)
        self.assertNotIn('"romaji"', without)


class WrapTest(unittest.TestCase):
    def ctx(self, origin):
        return {"source": "de", "labels": dict(trns.DEFAULT_LABELS),
                "entries": [{"lang": "de", "terms": ["Essen"],
                             "context": {"origin": origin, "usage": "u", "example": "x"}}]}

    def test_long_line_wraps_with_hanging_indent(self):
        words = ["wort%d" % i for i in range(20)]
        out = trns.format_result(self.ctx(" ".join(words)), True, width=40).splitlines()
        body = out[3:-2]                      # the origin lines
        self.assertGreater(len(body), 1)
        self.assertTrue(body[0].startswith("    Origin    wort0 "))
        for line in body:
            self.assertLessEqual(trns.cell_width(line), 40)
            self.assertEqual(line, line.rstrip())
        for line in body[1:]:
            self.assertTrue(line.startswith(" " * 14) and line[14] != " ")
        self.assertEqual(" ".join(" ".join(body).split()[1:]), " ".join(words))

    def test_text_without_spaces_breaks_between_characters(self):
        text = "猫" * 30                      # 60 cells, no spaces
        out = trns.format_result(self.ctx(text), True, width=40).splitlines()
        body = out[3:-2]
        self.assertGreater(len(body), 1)
        for line in body:
            self.assertLessEqual(trns.cell_width(line), 40)
        self.assertEqual("".join(body).replace("Origin", "").replace(" ", ""), text)

    def test_no_width_means_no_wrapping(self):
        out = trns.format_result(self.ctx("a " * 200), True).splitlines()
        self.assertEqual(len(out), 6)

    def test_very_narrow_terminal_is_left_unwrapped(self):
        out = trns.format_result(self.ctx("a " * 50), True, width=16).splitlines()
        self.assertEqual(len(out), 6)


class TrailingProseTest(unittest.TestCase):
    def test_brace_in_prose_after_reply(self):
        raw = "```json\n" + REPLY + "\n```\nNote: {x} is a placeholder."
        self.assertEqual(trns.parse_reply(raw, ["de"], False)["entries"][0]["terms"], ["Essen"])


CTX_REPLY = json.dumps({"source": "en", "entries": [
    {"lang": "de", "terms": ["Essen"],
     "context": {"origin": "ahd. ezzan", "usage": "neutral", "example": "Das Essen ist fertig."}},
    {"lang": "ja", "terms": [[["食", "ta"], ["べ", "be"], ["物", "mono"]]],
     "context": {"origin": "o", "usage": "u", "example": "食べ物です。", "romaji": "tabemono desu"}},
]})


class SaveTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "words"
        self.cfg = f'languages = ["de", "ja"]\nsave_dir = "{self.dir}"\n'

    def run_ctx(self, argv):
        return run(argv, cfg_text=self.cfg, provider=lambda s, u, m: CTX_REPLY)

    def test_off_by_default(self):
        self.assertNotIn("save_dir", trns.DEFAULT_CONFIG_TOML.replace("# save_dir", ""))
        self.assertEqual(trns.DEFAULT_CONFIG["save_dir"], "")

    def test_plain_lookup_writes_note(self):
        code, _, err = self.run_ctx(["food"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual((self.dir / "food.md").read_text(encoding="utf-8"),
            "# food\n"
            "\n"
            "#en\n"
            "\n"
            "- **de** Essen\n"
            "- **ja** 食べ物 (ta be mono)\n")

    def test_context_lookup_writes_context_section(self):
        self.run_ctx(["-c", "food"])
        note = (self.dir / "food.md").read_text(encoding="utf-8")
        self.assertIn("\n## Context\n", note)
        self.assertIn("### de · Essen\n"
                      "- **Origin** ahd. ezzan\n"
                      "- **Usage** neutral\n"
                      "- **Example** Das Essen ist fertig.\n", note)
        self.assertIn("- **Example** 食べ物です。\n  tabemono desu\n", note)

    def test_repeat_lookup_keeps_hand_written_notes(self):
        self.run_ctx(["food"])
        path = self.dir / "food.md"
        mine = path.read_text(encoding="utf-8") + "\nmy mnemonic\n"
        path.write_text(mine, encoding="utf-8")
        self.run_ctx(["food"])                      # plain again: untouched
        self.assertEqual(path.read_text(encoding="utf-8"), mine)
        self.run_ctx(["-c", "food"])                # context: appended once
        after = path.read_text(encoding="utf-8")
        self.assertTrue(after.startswith(mine))
        self.assertEqual(after.count("## Context"), 1)
        self.run_ctx(["-c", "food"])                # context again: untouched
        self.assertEqual(path.read_text(encoding="utf-8"), after)

    def test_no_save_flag(self):
        self.run_ctx(["-n", "food"])
        self.assertFalse(self.dir.exists())

    def test_file_name_cannot_leave_the_folder(self):
        self.run_ctx(["../a/b"])
        self.assertEqual([p.name for p in self.dir.iterdir()], ["-a-b.md"])
        self.run_ctx(["--", ".hidden"])
        self.assertTrue((self.dir / "hidden.md").exists())

    def test_odd_source_code_gives_no_tag(self):
        reply = json.dumps({"source": "x y](z", "entries": json.loads(CTX_REPLY)["entries"]})
        run(["food"], cfg_text=self.cfg, provider=lambda s, u, m: reply)
        self.assertNotIn("#", (self.dir / "food.md").read_text(encoding="utf-8")[1:])

    def test_save_failure_still_prints_translation(self):
        self.dir.parent.joinpath("words").write_text("a file, not a folder")
        code, out, err = self.run_ctx(["food"])
        self.assertEqual(code, 0)
        self.assertIn("de  Essen", out)
        self.assertTrue(err.startswith("trns: cannot save"))
        self.assertEqual(err.count("\n"), 1)

    def test_save_dir_must_be_string(self):
        code, _, err = run(["food"], cfg_text='languages = ["de"]\nsave_dir = 3\n')
        self.assertEqual(code, 1)
        self.assertIn("save_dir", err)


if __name__ == "__main__":
    unittest.main()
