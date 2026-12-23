import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from analysis import analyze_progress


class TestAnalyzeProgress(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "progress.db"
        self.connection = sqlite3.connect(self.database_path)
        self.addCleanup(self.connection.close)
        self.connection.executescript("""
            CREATE TABLE snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                captured_at TEXT NOT NULL,
                source_folder TEXT NOT NULL
            );
            CREATE TABLE machine_observations (
                snapshot_id INTEGER,
                machine_id INTEGER,
                name TEXT,
                url TEXT
            );
            CREATE TABLE scores (
                snapshot_id INTEGER,
                machine_id INTEGER,
                tag TEXT,
                rank INTEGER,
                score INTEGER
            );
        """)

    def add_snapshot(self, snapshot_id, captured_at, source_folder):
        self.connection.execute(
            "INSERT INTO snapshots VALUES (?, ?, ?)",
            (snapshot_id, captured_at, source_folder),
        )
        return snapshot_id, captured_at, source_folder

    def add_machine_scores(
        self, snapshot_id, machine_id, name, player_rank, total_players
    ):
        self.connection.execute(
            "INSERT INTO machine_observations VALUES (?, ?, ?, '')",
            (snapshot_id, machine_id, name),
        )
        for rank in range(1, total_players + 1):
            tag = (
                "TMB"
                if rank == player_rank
                else f"P{machine_id}_{rank}"
            )
            self.connection.execute(
                "INSERT INTO scores VALUES (?, ?, ?, ?, ?)",
                (snapshot_id, machine_id, tag, rank, 100000 - rank),
            )

    def add_scores_without_player(self, snapshot_id, machine_id, name, count):
        self.connection.execute(
            "INSERT INTO machine_observations VALUES (?, ?, ?, '')",
            (snapshot_id, machine_id, name),
        )
        for rank in range(1, count + 1):
            self.connection.execute(
                "INSERT INTO scores VALUES (?, ?, ?, ?, ?)",
                (
                    snapshot_id,
                    machine_id,
                    f"P{machine_id}_{rank}",
                    rank,
                    100000 - rank,
                ),
            )

    def test_selects_latest_snapshot_per_day_unless_all_is_requested(self):
        snapshots = [
            (1, "2026-01-01 08:00:00", "morning"),
            (2, "2026-01-01 22:00:00", "evening"),
            (3, "2026-01-02 08:00:00", "next-day"),
        ]

        self.assertEqual(
            analyze_progress.select_snapshots(snapshots),
            [snapshots[1], snapshots[2]],
        )
        self.assertEqual(
            analyze_progress.select_snapshots(snapshots, include_all=True),
            snapshots,
        )

    def test_preserves_all_recorded_machine_metrics_and_distribution(self):
        self.add_machine_scores(1, 10, "Machine 10", 1, 4)
        self.add_machine_scores(1, 20, "Machine 20", 2, 2)

        progress = analyze_progress.load_snapshot_progress(
            self.connection, 1, "TMB"
        )

        self.assertEqual(progress["machines"], 2)
        self.assertAlmostEqual(progress["average"], 50)
        self.assertAlmostEqual(progress["median"], 50)
        self.assertEqual(progress["top_10"], 1)
        self.assertEqual(progress["top_25"], 1)
        self.assertEqual(progress["top_50"], 1)

    def create_cohort_history(self):
        snapshots = [
            self.add_snapshot(1, "2026-01-01 10:00:00", "first"),
            self.add_snapshot(2, "2026-01-02 10:00:00", "middle"),
            self.add_snapshot(3, "2026-01-03 10:00:00", "latest"),
        ]

        self.add_machine_scores(1, 10, "Machine 10", 3, 4)
        self.add_machine_scores(1, 20, "Machine 20", 1, 4)
        self.add_machine_scores(1, 30, "Machine 30", 2, 2)
        self.add_machine_scores(1, 40, "First-only machine", 1, 2)

        self.add_machine_scores(2, 10, "Machine 10", 2, 4)
        self.add_scores_without_player(2, 20, "Machine 20", 3)
        self.add_machine_scores(2, 30, "Machine 30", 1, 2)

        self.add_machine_scores(3, 10, "Machine 10", 1, 4)
        self.add_machine_scores(3, 20, "Machine 20", 4, 4)
        self.add_machine_scores(3, 30, "Machine 30", 2, 2)
        self.add_machine_scores(3, 50, "Latest-only machine", 1, 2)
        self.connection.commit()
        return snapshots

    def test_fixed_cohort_uses_endpoints_and_reports_missing_intermediate(self):
        snapshots = self.create_cohort_history()

        progress = analyze_progress.compare_fixed_cohort(
            self.connection, snapshots, "TMB"
        )

        self.assertEqual(progress["cohort_size"], 3)
        self.assertEqual(
            [machine["machine_id"] for machine in progress["machines"]],
            [10, 20, 30],
        )
        self.assertAlmostEqual(progress["average_change"], -100 / 9)
        self.assertAlmostEqual(progress["median_change"], 0)
        self.assertEqual(progress["improved"], 1)
        self.assertEqual(progress["declined"], 1)
        self.assertEqual(progress["unchanged"], 1)
        self.assertEqual(
            [
                (item["source_folder"], item["machine_id"])
                for item in progress["missing_intermediate"]
            ],
            [("middle", 20)],
        )

        output = io.StringIO()
        with patch.object(analyze_progress, "DATABASE", self.database_path):
            with patch(
                "sys.argv",
                ["analyze_progress", "--player", "TMB", "--all"],
            ):
                with redirect_stdout(output):
                    analyze_progress.main()

        self.assertIn("Cohort machines: 3", output.getvalue())
        self.assertIn("Improved: 1 | Declined: 1 | Unchanged: 1", output.getvalue())
        self.assertIn("middle: Machine 20 (ID 20)", output.getvalue())

    def test_fixed_cohort_is_empty_without_shared_endpoint_scores(self):
        snapshots = [
            self.add_snapshot(1, "2026-01-01 10:00:00", "first"),
            self.add_snapshot(2, "2026-01-02 10:00:00", "latest"),
        ]
        self.add_machine_scores(1, 10, "First-only", 1, 2)
        self.add_machine_scores(2, 20, "Latest-only", 1, 2)

        progress = analyze_progress.compare_fixed_cohort(
            self.connection, snapshots, "TMB"
        )

        self.assertEqual(progress["cohort_size"], 0)
        self.assertIsNone(progress["average_change"])
        self.assertEqual(progress["improved"], 0)
        self.assertEqual(progress["declined"], 0)
        self.assertEqual(progress["unchanged"], 0)

    def test_fixed_cohort_requires_two_selected_snapshots(self):
        snapshot = self.add_snapshot(1, "2026-01-01 10:00:00", "only")

        self.assertIsNone(
            analyze_progress.compare_fixed_cohort(
                self.connection, [snapshot], "TMB"
            )
        )


if __name__ == "__main__":
    unittest.main()
