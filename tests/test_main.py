import subprocess
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import scrape


class TestMainPipeline(unittest.TestCase):

    @patch("scrape.subprocess.run")
    def test_runs_collection_steps_in_correct_order(self, mock_run):
        output = StringIO()

        with redirect_stdout(output):
            scrape.main()

        self.assertEqual(mock_run.call_count, len(scrape.SCRIPTS))

        executed_scripts = [
            call.args[0][-1]
            for call in mock_run.call_args_list
        ]

        self.assertEqual(executed_scripts, scrape.SCRIPTS)

        for call in mock_run.call_args_list:
            self.assertEqual(call.kwargs["cwd"], scrape.PROJECT_DIR)
            self.assertTrue(call.kwargs["check"])

        self.assertIn(
            "Data collection completed successfully!",
            output.getvalue(),
        )

    @patch("scrape.subprocess.run")
    def test_failure_stops_pipeline(self, mock_run):
        mock_run.side_effect = subprocess.CalledProcessError(
            1, "scraping.scrape_scores"
        )

        output = StringIO()

        with redirect_stdout(output):
            with self.assertRaises(subprocess.CalledProcessError):
                scrape.main()

        self.assertEqual(mock_run.call_count, 1)
        self.assertNotIn(
            "Data collection completed successfully!",
            output.getvalue(),
        )

    @patch("scrape.subprocess.run")
    def test_validation_failure_prevents_snapshot_creation(self, mock_run):
        def simulate_script(command, **kwargs):
            if command[-1] == "validate":
                raise subprocess.CalledProcessError(1, command)

        mock_run.side_effect = simulate_script

        with self.assertRaises(subprocess.CalledProcessError):
            scrape.main()

        executed_scripts = [
            call.args[0][-1]
            for call in mock_run.call_args_list
        ]

        self.assertEqual(executed_scripts, scrape.SCRIPTS[:4])
        self.assertNotIn("data_management.save_snapshot", executed_scripts)

    def test_snapshot_is_imported_and_verified(self):
        save_snapshot = scrape.SCRIPTS.index("data_management.save_snapshot")
        import_snapshot = scrape.SCRIPTS.index("data_management.import_snapshots")
        verify_snapshot = scrape.SCRIPTS.index("data_management.verify_snapshot_import")

        self.assertEqual(import_snapshot, save_snapshot + 1)
        self.assertEqual(verify_snapshot, import_snapshot + 1)

    @patch("scrape.subprocess.run")
    def test_verification_failure_stops_pipeline(self, mock_run):
        def fail_verification(command, **kwargs):
            if command[-1] == "data_management.verify_snapshot_import":
                raise subprocess.CalledProcessError(1, command)

        mock_run.side_effect = fail_verification

        with self.assertRaises(subprocess.CalledProcessError):
            scrape.main()

        executed_scripts = [
            call.args[0][-1] for call in mock_run.call_args_list
        ]
        self.assertIn("data_management.verify_snapshot_import", executed_scripts)
        self.assertEqual(executed_scripts[-1], "data_management.verify_snapshot_import")

    @patch("scrape.subprocess.run")
    def test_import_failure_stops_verification(self, mock_run):
        def fail_import(command, **kwargs):
            if command[-1] == "data_management.import_snapshots":
                raise subprocess.CalledProcessError(1, command)

        mock_run.side_effect = fail_import

        with self.assertRaises(subprocess.CalledProcessError):
            scrape.main()

        executed_scripts = [
            call.args[0][-1] for call in mock_run.call_args_list
        ]
        self.assertIn("data_management.import_snapshots", executed_scripts)
        self.assertNotIn("data_management.verify_snapshot_import", executed_scripts)


if __name__ == "__main__":
    unittest.main()
