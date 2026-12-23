import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from analysis import analyze_overall_history


class TestAnalyzeOverallHistory(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "overall-history.db"
        self.connection = sqlite3.connect(self.database_path)
        self.addCleanup(self.connection.close)
        self.connection.executescript("""
            CREATE TABLE snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                captured_at TEXT NOT NULL,
                source_folder TEXT NOT NULL
            );
            CREATE TABLE overall_rankings (
                snapshot_id INTEGER NOT NULL,
                tag TEXT NOT NULL,
                rank INTEGER NOT NULL,
                points INTEGER NOT NULL,
                PRIMARY KEY (snapshot_id, tag)
            );
        """)

    def add_snapshot(self, snapshot_id, captured_at, source_folder, rank=None,
                     points=None, tag="TMB"):
        self.connection.execute(
            "INSERT INTO snapshots VALUES (?, ?, ?)",
            (snapshot_id, captured_at, source_folder),
        )
        if rank is not None:
            self.connection.execute(
                "INSERT INTO overall_rankings VALUES (?, ?, ?, ?)",
                (snapshot_id, tag, rank, points),
            )
        return snapshot_id, captured_at, source_folder

    def test_selects_latest_snapshot_per_day_or_every_snapshot(self):
        snapshots = [
            (1, "2026-01-01 08:00:00", "morning"),
            (2, "2026-01-01 22:00:00", "evening"),
            (3, "2026-01-02 08:00:00", "next-day"),
        ]
        self.assertEqual(
            analyze_overall_history.select_snapshots(snapshots),
            [snapshots[1], snapshots[2]],
        )
        self.assertEqual(
            analyze_overall_history.select_snapshots(snapshots, include_all=True),
            snapshots,
        )

    def test_loads_official_rank_and_points_for_each_snapshot(self):
        snapshots = [
            self.add_snapshot(1, "2026-01-01 10:00:00", "first", 74, 1377),
            self.add_snapshot(2, "2026-01-02 10:00:00", "latest", 45, 3054),
        ]
        history = analyze_overall_history.load_overall_history(
            self.connection, snapshots, "TMB"
        )
        self.assertEqual(
            [(item["rank"], item["points"]) for item in history],
            [(74, 1377), (45, 3054)],
        )

    def test_computes_separate_rank_and_points_changes(self):
        snapshots = [
            self.add_snapshot(1, "2026-01-01 10:00:00", "first", 74, 1377),
            self.add_snapshot(2, "2026-01-02 10:00:00", "latest", 45, 3054),
        ]
        history = analyze_overall_history.load_overall_history(
            self.connection, snapshots, "TMB"
        )
        changes = analyze_overall_history.compare_endpoints(history)
        self.assertEqual(changes["rank_change"], -29)
        self.assertEqual(changes["points_change"], 1677)

    def test_keeps_missing_records_visible_and_endpoint_change_unavailable(self):
        snapshots = [
            self.add_snapshot(1, "2026-01-01 10:00:00", "first", 74, 1377),
            self.add_snapshot(2, "2026-01-02 10:00:00", "middle"),
            self.add_snapshot(3, "2026-01-03 10:00:00", "latest"),
        ]
        history = analyze_overall_history.load_overall_history(
            self.connection, snapshots, "TMB"
        )
        self.assertIsNone(history[1]["rank"])
        self.assertIsNone(history[1]["points"])
        changes = analyze_overall_history.compare_endpoints(history)
        self.assertIsNone(changes["rank_change"])
        self.assertIsNone(changes["points_change"])

        output = io.StringIO()
        with redirect_stdout(output):
            analyze_overall_history.print_history(history, "TMB")
        self.assertIn("Not listed", output.getvalue())
        self.assertIn("Unavailable: player not listed in latest endpoint", output.getvalue())

    def test_reports_no_comparison_for_one_snapshot(self):
        history = [{
            "snapshot": (1, "2026-01-01 10:00:00", "only"),
            "captured_at": "2026-01-01 10:00:00",
            "source_folder": "only",
            "rank": 8,
            "points": 321,
        }]
        self.assertIsNone(analyze_overall_history.compare_endpoints(history))

    def test_cli_uses_configured_player_and_player_override(self):
        self.add_snapshot(1, "2026-01-01 10:00:00", "first", 7, 100, "CFG")
        self.add_snapshot(2, "2026-01-02 10:00:00", "latest", 4, 150, "CFG")
        self.connection.commit()
        config_path = Path(self.temp_dir.name) / "config.json"
        config_path.write_text('{"default_player": "CFG"}', encoding="utf-8")

        output = io.StringIO()
        with patch.object(analyze_overall_history, "DATABASE", self.database_path):
            with patch("config.CONFIG_FILE", config_path):
                with patch("sys.argv", ["analyze_overall_history"]):
                    with redirect_stdout(output):
                        analyze_overall_history.main()
        self.assertIn("HISTORY: CFG", output.getvalue())

        output = io.StringIO()
        with patch.object(analyze_overall_history, "DATABASE", self.database_path):
            with patch("sys.argv", ["analyze_overall_history", "--player", "TMB"]):
                with redirect_stdout(output):
                    analyze_overall_history.main()
        self.assertIn("HISTORY: TMB", output.getvalue())
        self.assertIn("Not listed", output.getvalue())


if __name__ == "__main__":
    unittest.main()
