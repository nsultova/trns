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


if __name__ == "__main__":
    unittest.main()
