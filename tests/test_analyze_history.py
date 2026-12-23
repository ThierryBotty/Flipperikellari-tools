import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from analysis import analyze_history


class TestAnalyzeHistory(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "history.db"
        self.connection = sqlite3.connect(self.database_path)
        self.addCleanup(self.connection.close)
        self.connection.executescript("""
            CREATE TABLE snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                captured_at TEXT NOT NULL,
                source_folder TEXT NOT NULL
            );
            CREATE TABLE machine_observations (
                snapshot_id INTEGER NOT NULL,
                machine_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                PRIMARY KEY (snapshot_id, machine_id)
            );
            CREATE TABLE scores (
                snapshot_id INTEGER NOT NULL,
                machine_id INTEGER NOT NULL,
                tag TEXT NOT NULL,
                rank INTEGER NOT NULL,
                score INTEGER NOT NULL,
                PRIMARY KEY (snapshot_id, machine_id, tag)
            );
        """)

    def add_snapshot(self, snapshot_id, captured_at, machine=None, scores=()):
        self.connection.execute(
            "INSERT INTO snapshots VALUES (?, ?, ?)",
            (snapshot_id, captured_at, f"snapshot-{snapshot_id}"),
        )
        if machine is not None:
            machine_id, machine_name = machine
            self.connection.execute(
                "INSERT INTO machine_observations VALUES (?, ?, ?, '')",
                (snapshot_id, machine_id, machine_name),
            )
            self.connection.executemany(
                "INSERT INTO scores VALUES (?, ?, ?, ?, ?)",
                [
                    (snapshot_id, machine_id, tag, rank, score)
                    for tag, rank, score in scores
                ],
            )
        return snapshot_id, captured_at, f"snapshot-{snapshot_id}"

    def create_history(self):
        snapshots = [
            self.add_snapshot(
                1,
                "2026-01-01 08:00:00",
                (100, "Vector"),
                [("AAA", 1, 1000), ("TMB", 2, 900), ("CCC", 3, 800)],
            ),
            self.add_snapshot(
                2,
                "2026-01-01 21:00:00",
                (100, "Vector"),
                [("AAA", 1, 1000), ("CCC", 2, 800)],
            ),
            self.add_snapshot(3, "2026-01-02 10:00:00", (100, "Vector")),
            self.add_snapshot(4, "2026-01-03 10:00:00"),
        ]
        self.connection.commit()
        return snapshots

    def test_selects_latest_snapshot_per_day_or_every_snapshot(self):
        snapshots = self.create_history()
        self.assertEqual(
            analyze_history.select_snapshots(snapshots),
            snapshots[1:],
        )
        self.assertEqual(
            analyze_history.select_snapshots(snapshots, include_all=True),
            snapshots,
        )

    def test_resolves_machine_by_name_or_id(self):
        self.create_history()
        self.assertEqual(
            analyze_history.find_machine(self.connection, "Vector"),
            (100, "Vector"),
        )
        self.assertEqual(
            analyze_history.find_machine(self.connection, "100"),
            (100, "Vector"),
        )

    def test_ambiguous_machine_name_reports_matching_ids(self):
        self.add_snapshot(1, "2026-01-01 10:00:00", (100, "Vector"))
        self.add_snapshot(2, "2026-01-02 10:00:00", (200, "Vector"))
        with self.assertRaisesRegex(ValueError, r"ambiguous.*100, 200"):
            analyze_history.find_machine(self.connection, "Vector")

    def test_history_separates_recorded_score_missing_score_and_unavailable(self):
        snapshots = self.create_history()
        history = analyze_history.load_history(
            self.connection, 100, "TMB", snapshots
        )

        self.assertEqual(len(history), 4)
        recorded = history[0]
        self.assertEqual(recorded[2:5], (2, 900, 3))
        self.assertAlmostEqual(recorded[5], 50.0)

        no_score = history[1]
        self.assertEqual(no_score[1], "Vector")
        self.assertEqual(no_score[2:4], (None, None))
        self.assertEqual(no_score[4], 2)
        self.assertIsNone(no_score[5])

        unavailable = history[3]
        self.assertIsNone(unavailable[1])
        self.assertEqual(unavailable[2:4], (None, None))
        self.assertIsNone(unavailable[5])

    def test_zero_score_remains_numeric_zero(self):
        snapshots = [
            self.add_snapshot(
                1,
                "2026-01-01 10:00:00",
                (100, "Vector"),
                [("TMB", 1, 0), ("AAA", 2, 0)],
            )
        ]
        history = analyze_history.load_history(
            self.connection, 100, "TMB", snapshots
        )
        self.assertEqual(history[0][3], 0)
        self.assertEqual(history[0][5], 100.0)

        self.connection.commit()
        output = io.StringIO()
        with patch.object(analyze_history, "DATABASE", self.database_path):
            with patch("sys.argv", ["analyze_history", "--machine", "100", "--player", "TMB"]):
                with redirect_stdout(output):
                    analyze_history.main()
        self.assertRegex(output.getvalue(), r"Recorded\s+1\s+2\s+0\s+100\.0%")

    def test_cli_defaults_to_daily_history_and_all_restores_full_history(self):
        self.create_history()
        output = io.StringIO()
        with patch.object(analyze_history, "DATABASE", self.database_path):
            with patch("sys.argv", ["analyze_history", "--machine", "Vector", "--player", "TMB"]):
                with redirect_stdout(output):
                    analyze_history.main()
        daily_output = output.getvalue()
        self.assertIn("Total snapshots:       3", daily_output)
        self.assertNotIn("2026-01-01 08:00:00", daily_output)
        self.assertIn("No personal score", daily_output)
        self.assertIn("Unavailable", daily_output)
        self.assertIn("Percentile", daily_output)

        output = io.StringIO()
        with patch.object(analyze_history, "DATABASE", self.database_path):
            with patch("sys.argv", ["analyze_history", "--machine", "100", "--player", "TMB", "--all"]):
                with redirect_stdout(output):
                    analyze_history.main()
        full_output = output.getvalue()
        self.assertIn("Total snapshots:       4", full_output)
        self.assertIn("2026-01-01 08:00:00", full_output)
        self.assertIn("50.0%", full_output)

    def test_cli_uses_configured_player_and_accepts_override(self):
        self.add_snapshot(
            1,
            "2026-01-01 10:00:00",
            (100, "Vector"),
            [("TMB", 1, 100), ("AAA", 2, 50)],
        )
        self.connection.commit()
        config_path = Path(self.temp_dir.name) / "config.json"
        config_path.write_text('{"default_player": "TMB"}', encoding="utf-8")

        output = io.StringIO()
        with patch.object(analyze_history, "DATABASE", self.database_path):
            with patch("config.CONFIG_FILE", config_path):
                with patch("sys.argv", ["analyze_history", "--machine", "100"]):
                    with redirect_stdout(output):
                        analyze_history.main()
        self.assertIn("Player: TMB", output.getvalue())

        output = io.StringIO()
        with patch.object(analyze_history, "DATABASE", self.database_path):
            with patch("sys.argv", ["analyze_history", "--machine", "Vector", "--player", "AAA"]):
                with redirect_stdout(output):
                    analyze_history.main()
        self.assertIn("Player: AAA", output.getvalue())
        self.assertIn("Recorded", output.getvalue())


if __name__ == "__main__":
    unittest.main()
