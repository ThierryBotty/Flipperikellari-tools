import csv
import hashlib
import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import database
from data_management import rebuild_database
from diagnostics import check_database_consistency


class TestRebuildDatabase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.snapshots_dir = self.root / "snapshots"
        self.snapshots_dir.mkdir()
        self.active_database = self.root / "flipperikellari.db"
        self.database_patcher = patch.object(
            database,
            "DATABASE_PATH",
            self.active_database,
        )
        self.database_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        database.initialize_database(self.active_database)
        with closing(sqlite3.connect(self.active_database)) as connection:
            with connection:
                connection.execute(
                    """
                    INSERT INTO snapshots (captured_at, source_folder)
                    VALUES ('2026-01-01 00:00:00', 'preserve-active-database')
                    """
                )
        self.original_hash = self._file_hash(self.active_database)

    @staticmethod
    def _file_hash(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def write_snapshot(self, folder_name, invalid_score=False):
        folder = self.snapshots_dir / folder_name
        folder.mkdir()
        self._write_csv(
            folder / "machines.csv",
            ["machine_id", "name", "url"],
            [{"machine_id": "100", "name": "Vector",
              "url": "https://example.com/100"}],
        )
        self._write_csv(
            folder / "scores.csv",
            ["machine_id", "rank", "tag", "score"],
            [{"machine_id": "100", "rank": "1", "tag": "TMB",
              "score": "invalid" if invalid_score else "200"}],
        )
        self._write_csv(
            folder / "overall.csv",
            ["rank", "tag", "points"],
            [{"rank": "1", "tag": "TMB", "points": "100"}],
        )
        return folder

    @staticmethod
    def _write_csv(path, fieldnames, rows):
        with open(path, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def assert_active_database_unchanged(self):
        self.assertEqual(self._file_hash(self.active_database), self.original_hash)
        with closing(sqlite3.connect(self.active_database)) as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT source_folder FROM snapshots"
                ).fetchall(),
                [("preserve-active-database",)],
            )

    def assert_no_failed_build_artifacts(self):
        self.assertEqual(
            list(self.root.glob("flipperikellari-rebuild-*")),
            [],
        )

    def test_rebuilds_all_snapshots_verifies_and_is_repeatable(self):
        self.write_snapshot("2026-12-10_220000")
        self.write_snapshot("2026-12-11_220508")

        with redirect_stdout(io.StringIO()):
            first_rebuild = rebuild_database.rebuild_database(
                self.snapshots_dir
            )
            second_rebuild = rebuild_database.rebuild_database(
                self.snapshots_dir
            )

        self.assertNotEqual(first_rebuild, second_rebuild)
        for rebuilt_database in (first_rebuild, second_rebuild):
            with closing(
                check_database_consistency.connect_read_only(rebuilt_database)
            ) as connection:
                self.assertEqual(
                    connection.execute(
                        "SELECT source_folder FROM snapshots "
                        "ORDER BY source_folder"
                    ).fetchall(),
                    [
                        ("2026-12-10_220000",),
                        ("2026-12-11_220508",),
                    ],
                )
                self.assertEqual(
                    check_database_consistency.verify_database(
                        connection,
                        self.snapshots_dir,
                    ),
                    [],
                )

        output = io.StringIO()
        with redirect_stdout(output):
            result = check_database_consistency.cli(
                [
                    "--database",
                    str(first_rebuild),
                    "--snapshots",
                    str(self.snapshots_dir),
                ]
            )

        self.assertEqual(result, 0)
        self.assertIn("consistent", output.getvalue())
        self.assert_active_database_unchanged()

    def test_invalid_snapshot_preserves_active_database_and_cleans_build(self):
        self.write_snapshot("2026-12-10_220000")
        self.write_snapshot("2026-12-11_220508", invalid_score=True)

        with redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, "failed CSV validation"):
                rebuild_database.rebuild_database(self.snapshots_dir)

        self.assert_active_database_unchanged()
        self.assert_no_failed_build_artifacts()

    def test_verification_failure_preserves_active_database_and_cleans_build(self):
        self.write_snapshot("2026-12-10_220000")

        with patch.object(
            rebuild_database,
            "verify_database",
            return_value=["forced verification failure"],
        ) as verify:
            with self.assertRaisesRegex(
                rebuild_database.RebuildVerificationError,
                "forced verification failure",
            ):
                rebuild_database.rebuild_database(self.snapshots_dir)

        verify.assert_called_once()
        self.assert_active_database_unchanged()
        self.assert_no_failed_build_artifacts()


if __name__ == "__main__":
    unittest.main()
