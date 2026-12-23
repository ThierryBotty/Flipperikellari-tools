import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config


class TestPlayerConfiguration(unittest.TestCase):

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temporary_directory.name) / "config.json"
        self.config_patch = patch.object(config, "CONFIG_FILE", self.config_path)
        self.config_patch.start()

    def tearDown(self):
        self.config_patch.stop()
        self.temporary_directory.cleanup()

    def write_config(self, value):
        self.config_path.write_text(json.dumps(value), encoding="utf-8")

    def test_reads_and_strips_default_player(self):
        self.write_config({"default_player": "  ABC  "})
        self.assertEqual(config.get_default_player(), "ABC")

    def test_missing_config_explains_how_to_create_it(self):
        with self.assertRaisesRegex(FileNotFoundError, "config.example.json"):
            config.get_default_player()

    def test_invalid_json_has_actionable_error(self):
        self.config_path.write_text("{invalid", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Could not parse config.json"):
            config.get_default_player()

    def test_non_object_configuration_is_rejected(self):
        self.write_config(["ABC"])
        with self.assertRaisesRegex(ValueError, "JSON object"):
            config.get_default_player()

    def test_empty_or_non_string_player_is_rejected(self):
        for value in ("", "   ", None, 123):
            with self.subTest(value=value):
                self.write_config({"default_player": value})
                with self.assertRaisesRegex(ValueError, "non-empty player tag"):
                    config.get_default_player()

    def test_cli_override_does_not_read_config(self):
        args = argparse.Namespace(player="  XYZ  ")
        self.assertEqual(config.resolve_player(args), "XYZ")

    def test_empty_cli_override_is_rejected(self):
        args = argparse.Namespace(player="   ")
        with self.assertRaisesRegex(ValueError, "--player must be"):
            config.resolve_player(args)


if __name__ == "__main__":
    unittest.main()
