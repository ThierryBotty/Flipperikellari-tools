import csv
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import database
from diagnostics import check_database_consistency


class TestDatabaseConsistency(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "test.db"
        self.snapshots_dir = self.root / "snapshots"
        self.snapshots_dir.mkdir()
        self.snapshot_name = "2026-12-11_220508"
        self.snapshot_dir = self.snapshots_dir / self.snapshot_name
        self.snapshot_dir.mkdir()
        self._write_snapshot_csvs()

        with patch.object(database, "DATABASE_PATH", self.database_path):
            database.initialize_database()

        self.connection = sqlite3.connect(self.database_path)
        self.addCleanup(self.connection.close)
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT INTO snapshots (captured_at, source_folder)
                VALUES (?, ?)
                """,
                ("2026-12-11 22:05:08", self.snapshot_name),
            )
            self.snapshot_id = cursor.lastrowid
            self.connection.execute("INSERT INTO machines VALUES (100)")
            self.connection.execute("INSERT INTO players VALUES ('TMB')")
            self.connection.execute(
                """
                INSERT INTO machine_observations
                    (snapshot_id, machine_id, name, url)
                VALUES (?, 100, 'Vector', 'https://example.com/100')
                """,
                (self.snapshot_id,),
            )
            self.connection.execute(
                """
                INSERT INTO scores
                    (snapshot_id, machine_id, tag, rank, score)
                VALUES (?, 100, 'TMB', 1, 200)
                """,
                (self.snapshot_id,),
            )
            self.connection.execute(
                """
                INSERT INTO overall_rankings (snapshot_id, tag, rank, points)
                VALUES (?, 'TMB', 1, 20)
                """,
                (self.snapshot_id,),
            )

    def _write_snapshot_csvs(self):
        self._write_csv(
            "machines.csv",
            ["machine_id", "name", "url"],
            [{"machine_id": "100", "name": "Vector",
              "url": "https://example.com/100"}],
        )
        self._write_csv(
            "scores.csv",
            ["machine_id", "rank", "tag", "score"],
            [{"machine_id": "100", "rank": "1", "tag": "TMB", "score": "200"}],
        )
        self._write_csv(
            "overall.csv",
            ["rank", "tag", "points"],
            [{"rank": "1", "tag": "TMB", "points": "20"}],
        )

    def _write_csv(self, filename, fieldnames, rows):
        with open(
            self.snapshot_dir / filename,
            "w",
            newline="",
            encoding="utf-8",
        ) as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def test_matching_snapshot_passes(self):
        self.assertEqual(
            check_database_consistency.verify_database(
                self.connection,
                self.snapshots_dir,
            ),
            [],
        )

    def test_detects_database_rows_that_differ_from_csv(self):
        self.connection.execute(
            "UPDATE scores SET score = 201 WHERE snapshot_id = ?",
            (self.snapshot_id,),
        )

        errors = check_database_consistency.verify_database(
            self.connection,
            self.snapshots_dir,
        )

        self.assertTrue(any("scores differ" in error for error in errors))

    def test_detects_machine_observation_mismatch(self):
        self.connection.execute(
            "UPDATE machine_observations SET url = ? WHERE snapshot_id = ?",
            ("https://example.com/changed", self.snapshot_id),
        )

        errors = check_database_consistency.verify_database(
            self.connection,
            self.snapshots_dir,
        )

        self.assertTrue(
            any("machine observations differ" in error for error in errors)
        )

    def test_detects_overall_ranking_mismatch(self):
        self.connection.execute(
            "UPDATE overall_rankings SET points = 21 WHERE snapshot_id = ?",
            (self.snapshot_id,),
        )

        errors = check_database_consistency.verify_database(
            self.connection,
            self.snapshots_dir,
        )

        self.assertTrue(
            any("overall rankings differ" in error for error in errors)
        )

    def test_detects_foreign_key_violations(self):
        self.connection.execute(
            """
            INSERT INTO scores (snapshot_id, machine_id, tag, rank, score)
            VALUES (?, 999, 'MISSING', 2, 100)
            """,
            (self.snapshot_id,),
        )

        errors = check_database_consistency.verify_database(
            self.connection,
            self.snapshots_dir,
        )

        self.assertTrue(any("foreign key check" in error for error in errors))

    def test_missing_database_does_not_create_file(self):
        missing_database = self.root / "missing.db"

        with self.assertRaises(FileNotFoundError):
            check_database_consistency.connect_read_only(missing_database)

        self.assertFalse(missing_database.exists())

    def test_missing_source_snapshot_is_reported(self):
        missing_snapshots_dir = self.root / "not_snapshots"
        missing_snapshots_dir.mkdir()

        errors = check_database_consistency.verify_database(
            self.connection,
            missing_snapshots_dir,
        )

        self.assertTrue(any("source snapshot folder is missing" in error
                            for error in errors))

    def test_unimported_eligible_snapshot_is_an_error_and_is_not_imported(self):
        missing_snapshot_name = "2026-12-12_220508"
        missing_snapshot = self.snapshots_dir / missing_snapshot_name
        missing_snapshot.mkdir()
        for filename in ("machines.csv", "scores.csv", "overall.csv"):
            (missing_snapshot / filename).touch()

        errors = check_database_consistency.verify_database(
            self.connection,
            self.snapshots_dir,
        )

        self.assertTrue(
            any(
                missing_snapshot_name in error and "has not been imported" in error
                for error in errors
            )
        )
        with redirect_stdout(io.StringIO()):
            result = check_database_consistency.main(
                self.database_path,
                self.snapshots_dir,
            )
        self.assertEqual(result, 1)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0],
            1,
        )


if __name__ == "__main__":
    unittest.main()
