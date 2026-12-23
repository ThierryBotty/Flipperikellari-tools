import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import database
from analysis import compare_snapshots
from data_management import import_snapshots, verify_snapshot_import


class TestImportSnapshots(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.snapshot_dir = self.root / "snapshots"
        self.snapshot_dir.mkdir()
        self.database_path = self.root / "test.db"
        self.database_patcher = patch.object(
            database, "DATABASE_PATH", self.database_path
        )
        self.snapshot_patcher = patch.object(
            import_snapshots, "SNAPSHOT_DIR", self.snapshot_dir
        )
        self.database_patcher.start()
        self.snapshot_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.snapshot_patcher.stop)

    def write_snapshot(self, folder_name, player_rank=1, score=200,
                       include_url=True, invalid_score=False):
        folder = self.snapshot_dir / folder_name
        folder.mkdir()

        machine_fields = ["machine_id", "name"]
        machine_row = {"machine_id": "100", "name": "Vector"}
        if include_url:
            machine_fields.append("url")
            machine_row["url"] = "https://example.com/100"

        self.write_csv(folder / "machines.csv", machine_fields, [machine_row])

        scores = [
            {"machine_id": "100", "rank": "1", "tag": "AAA", "score": "300"},
            {
                "machine_id": "100",
                "rank": str(player_rank),
                "tag": "TMB",
                "score": "not-a-score" if invalid_score else str(score),
            },
        ]
        if player_rank == 1:
            scores = [
                {"machine_id": "100", "rank": "1", "tag": "TMB", "score": str(score)},
                {"machine_id": "100", "rank": "2", "tag": "AAA", "score": "100"},
            ]
        self.write_csv(
            folder / "scores.csv",
            ["machine_id", "rank", "tag", "score"],
            scores,
        )
        self.write_csv(
            folder / "overall.csv",
            ["rank", "tag", "points"],
            [{"rank": "1", "tag": "TMB", "points": "100"}],
        )
        return folder

    @staticmethod
    def write_csv(path, fieldnames, rows):
        with open(path, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def database_rows(self, query):
        with closing(sqlite3.connect(self.database_path)) as connection:
            return connection.execute(query).fetchall()

    def run_importer(self):
        with redirect_stdout(io.StringIO()):
            import_snapshots.main()

    def test_imports_new_snapshot(self):
        self.write_snapshot("2026-12-11_220508")

        self.run_importer()

        self.assertEqual(
            self.database_rows("SELECT source_folder FROM snapshots"),
            [("2026-12-11_220508",)],
        )
        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM scores"), [(2,)])
        self.assertEqual(
            self.database_rows("SELECT COUNT(*) FROM overall_rankings"),
            [(1,)],
        )
        with closing(sqlite3.connect(self.database_path)) as connection:
            self.assertEqual(
                verify_snapshot_import.verify_latest_snapshot_imported(
                    connection, self.snapshot_dir
                ),
                "2026-12-11_220508",
            )

    def test_repeated_import_skips_existing_snapshot(self):
        self.write_snapshot("2026-12-11_220508")

        self.run_importer()
        self.run_importer()

        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM snapshots"), [(1,)])
        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM scores"), [(2,)])

    def test_importer_fails_clearly_when_no_complete_snapshot_exists(self):
        with self.assertRaisesRegex(RuntimeError, "No complete snapshots"):
            self.run_importer()

    def test_newest_snapshot_saved_but_not_imported_is_detected(self):
        self.write_snapshot("2026-12-11_220508")
        self.write_snapshot("2026-12-12_220508")
        self.run_importer()
        newer = self.write_snapshot("2026-12-13_220508")

        with closing(sqlite3.connect(self.database_path)) as connection:
            with self.assertRaisesRegex(ValueError, "eligible=2026-12-13_220508"):
                verify_snapshot_import.verify_latest_snapshot_imported(
                    connection, self.snapshot_dir
                )
        self.assertTrue(newer.is_dir())

    def test_rejects_missing_required_column_before_inserting(self):
        self.write_snapshot(
            "2026-12-11_220508",
            include_url=False,
        )

        with self.assertRaisesRegex(ValueError, "url"):
            self.run_importer()

        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM snapshots"), [(0,)])

    def test_rejects_invalid_data_before_inserting(self):
        self.write_snapshot(
            "2026-12-11_220508",
            player_rank=2,
            invalid_score=True,
        )

        with self.assertRaisesRegex(ValueError, "failed CSV validation"):
            self.run_importer()

        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM snapshots"), [(0,)])
        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM scores"), [(0,)])

    def test_failed_batch_rolls_back_prior_snapshot_in_same_run(self):
        self.write_snapshot("2026-12-10_220000")
        self.write_snapshot(
            "2026-12-11_220508",
            player_rank=2,
            invalid_score=True,
        )

        with self.assertRaisesRegex(ValueError, "failed CSV validation"):
            self.run_importer()

        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM snapshots"), [(0,)])
        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM machines"), [(0,)])
        self.assertEqual(self.database_rows("SELECT COUNT(*) FROM scores"), [(0,)])

    def test_database_comparison_uses_newly_imported_snapshot(self):
        self.write_snapshot(
            "2026-12-10_220000",
            player_rank=2,
            score=100,
        )
        self.write_snapshot(
            "2026-12-11_220508",
            player_rank=1,
            score=400,
        )

        self.run_importer()

        output = io.StringIO()
        with patch.object(compare_snapshots, "DATABASE", self.database_path):
            with patch("sys.argv", ["compare_snapshots", "--player", "TMB"]):
                with redirect_stdout(output):
                    compare_snapshots.main()

        self.assertIn("Current:  2026-12-11_220508", output.getvalue())


if __name__ == "__main__":
    unittest.main()
