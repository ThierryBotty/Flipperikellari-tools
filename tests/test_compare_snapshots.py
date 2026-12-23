
import io
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import analysis.compare_snapshots as compare_snapshots
from analysis.compare_snapshots import (
    compare_rankings,
    load_historical_player_rankings_db,
    load_player_rankings_db,
    load_snapshot_machines,
    resolve_previous_rankings,
)


def make_score(machine, rank, score, players, percentile):
    return {
        "machine": machine,
        "rank": rank,
        "score": score,
        "players": players,
        "percentile": percentile
    }


class TestCompareRankings(unittest.TestCase):

    def create_historical_connection(self):
        connection = sqlite3.connect(":memory:")
        connection.executescript("""
            CREATE TABLE snapshots (
                snapshot_id INTEGER,
                captured_at TEXT,
                source_folder TEXT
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
        connection.executemany(
            "INSERT INTO snapshots VALUES (?, ?, ?)",
            [
                (1, "2026-12-10 12:00:00", "2026-12-10_120000"),
                (2, "2026-12-16 18:30:00", "2026-12-16_183000"),
                (3, "2026-12-18 04:52:27", "2026-12-18_045227"),
                (4, "2026-12-18 04:52:27", "same-time"),
                (5, "2026-12-19 10:00:00", "future"),
            ],
        )
        observations = [
            (snapshot_id, machine_id, f"Game {machine_id}", "")
            for snapshot_id in (1, 2, 3, 4, 5)
            for machine_id in (1, 2, 3, 4)
            if not (snapshot_id == 2 and machine_id == 1)
            and not (snapshot_id in (1, 2, 4, 5) and machine_id == 3)
            and not (snapshot_id == 3 and machine_id == 4)
        ]
        connection.executemany(
            "INSERT INTO machine_observations VALUES (?, ?, ?, ?)",
            observations,
        )

        scores = [
            # Earlier valid historical records for machines 1 and 4.
            (1, 1, "TMB", 3, 100),
            (1, 1, "AAA", 1, 200),
            (1, 1, "BBB", 2, 150),
            (1, 1, "CCC", 4, 50),
            (1, 4, "TMB", 2, 60),
            (1, 4, "AAA", 1, 90),
            (1, 4, "BBB", 3, 50),
            # Machine 1 is absent in snapshot 2. Machine 2 is in baseline.
            (2, 2, "TMB", 2, 90),
            (2, 2, "AAA", 1, 110),
            (2, 2, "BBB", 3, 80),
            (2, 4, "TMB", 1, 100),
            (2, 4, "AAA", 2, 90),
            # Current standings: improvement on 1, direct comparison on 2,
            # and no previous record for machine 3.
            (3, 1, "TMB", 2, 300),
            (3, 1, "AAA", 1, 400),
            (3, 1, "BBB", 3, 250),
            (3, 1, "CCC", 4, 200),
            (3, 1, "DDD", 5, 150),
            (3, 1, "EEE", 6, 100),
            (3, 2, "TMB", 1, 120),
            (3, 2, "AAA", 2, 100),
            (3, 3, "TMB", 1, 50),
            (3, 3, "AAA", 2, 40),
            # Equal-timestamp and future rows must never become baselines.
            (4, 1, "TMB", 1, 999),
            (4, 1, "AAA", 2, 900),
            (5, 1, "TMB", 1, 1000),
            (5, 1, "AAA", 2, 950),
        ]
        connection.executemany(
            "INSERT INTO scores VALUES (?, ?, ?, ?, ?)", scores
        )
        self.addCleanup(connection.close)
        return connection

    def test_historical_fallback_is_per_machine_and_uses_latest_prior_row(self):
        connection = self.create_historical_connection()
        baseline = load_player_rankings_db(connection, 2, "TMB")

        previous = resolve_previous_rankings(
            connection,
            baseline,
            {"1", "2", "3", "4"},
            "TMB",
            "2026-12-18 04:52:27",
            "2026-12-16 18:30:00",
        )

        self.assertEqual(previous["1"]["score"], 100)
        self.assertEqual(previous["1"]["rank"], 3)
        self.assertEqual(previous["1"]["players"], 4)
        self.assertAlmostEqual(previous["1"]["percentile"], 100 / 3)
        self.assertEqual(previous["1"]["baseline_source"], "Historical fallback")
        self.assertEqual(previous["1"]["observed_at"], "2026-12-10 12:00:00")

        self.assertEqual(previous["2"]["score"], 90)
        self.assertEqual(previous["2"]["baseline_source"], "Daily baseline")
        self.assertEqual(previous["2"]["observed_at"], "2026-12-16 18:30:00")
        self.assertEqual(previous["4"]["baseline_source"], "Daily baseline")
        self.assertNotIn("3", previous)

    def test_historical_query_excludes_equal_and_future_timestamps(self):
        connection = self.create_historical_connection()

        previous = load_historical_player_rankings_db(
            connection, "TMB", "2026-12-18 04:52:27", {"1"}
        )

        self.assertEqual(previous["1"]["snapshot_id"], 1)
        self.assertEqual(previous["1"]["score"], 100)

    def test_fallback_comparison_uses_stored_rank_score_and_population(self):
        connection = self.create_historical_connection()
        baseline = load_player_rankings_db(connection, 2, "TMB")
        current = load_player_rankings_db(connection, 3, "TMB")
        previous = resolve_previous_rankings(
            connection,
            baseline,
            {"1", "2", "3", "4"},
            "TMB",
            "2026-12-18 04:52:27",
            "2026-12-16 18:30:00",
        )

        comparable, no_history, missing = compare_rankings(
            previous, current, {"1", "2", "3", "4"}, {"1", "2", "3"},
            include_offline=True,
        )
        by_machine = {row["machine"]: row for row in comparable}

        fallback = by_machine["Game 1"]
        self.assertEqual(fallback["baseline_source"], "Historical fallback")
        self.assertEqual(fallback["rank_change"], 1)
        self.assertEqual(fallback["score_change"], 200)
        self.assertEqual(fallback["old_players"], 4)
        self.assertEqual(fallback["new_players"], 6)
        self.assertAlmostEqual(fallback["percentile_change"], 80 - 100 / 3)
        self.assertEqual(fallback["baseline_observed_at"], "2026-12-10 12:00:00")

        self.assertEqual(by_machine["Game 2"]["baseline_source"], "Daily baseline")
        self.assertTrue(by_machine["Game 4"]["offline"])
        self.assertEqual([row["machine"] for row in no_history], ["Game 3"])
        self.assertEqual(missing, [])

    def create_report_database(self, database):
        connection = sqlite3.connect(database)
        connection.executescript("""
            CREATE TABLE snapshots (
                snapshot_id INTEGER PRIMARY KEY,
                captured_at TEXT,
                source_folder TEXT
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
        connection.executemany(
            "INSERT INTO snapshots VALUES (?, ?, ?)",
            [
                (1, "2026-12-10 12:00:00", "old"),
                (2, "2026-12-16 18:30:00", "daily-baseline"),
                (3, "2026-12-18 04:52:27", "current"),
            ],
        )
        connection.executemany(
            "INSERT INTO machine_observations VALUES (?, ?, ?, '')",
            [
                (1, 1, "Game 1"),
                (1, 2, "Game 2"),
                (2, 2, "Game 2"),
                (2, 4, "Game 4"),
                (3, 1, "Game 1"),
                (3, 2, "Game 2"),
                (3, 3, "Game 3"),
            ],
        )
        connection.executemany(
            "INSERT INTO scores VALUES (?, ?, ?, ?, ?)",
            [
                (1, 1, "TMB", 2, 100),
                (1, 1, "AAA", 1, 200),
                (1, 2, "TMB", 3, 20),
                (1, 2, "AAA", 1, 40),
                (1, 2, "BBB", 2, 30),
                (2, 2, "TMB", 2, 90),
                (2, 2, "AAA", 1, 110),
                (2, 4, "TMB", 1, 100),
                (2, 4, "AAA", 2, 90),
                (3, 1, "TMB", 1, 300),
                (3, 1, "AAA", 2, 250),
                (3, 2, "TMB", 1, 120),
                (3, 2, "AAA", 2, 100),
                (3, 3, "TMB", 1, 50),
                (3, 3, "AAA", 2, 40),
            ],
        )
        connection.commit()
        connection.close()

    def test_report_marks_historical_fallback_and_keeps_custom_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "report.db"
            self.create_report_database(database)

            def run_report(arguments):
                output = io.StringIO()
                with patch.object(compare_snapshots, "DATABASE", database), \
                        patch.object(
                            compare_snapshots, "resolve_player", return_value="TMB"
                        ), \
                        patch("sys.argv", ["compare_snapshots", *arguments]), \
                        redirect_stdout(output):
                    compare_snapshots.main()
                return output.getvalue()

            daily_output = run_report([])
            self.assertIn("Game 1*", daily_output)
            self.assertIn("HISTORICAL FALLBACK OBSERVATIONS", daily_output)
            self.assertIn("observed in snapshot 2026-12-10 12:00:00", daily_output)
            self.assertIn("Daily baseline comparisons: 1", daily_output)
            self.assertIn("Historical fallback comparisons: 1", daily_output)
            self.assertIn("NO HISTORICAL RECORD", daily_output)

            all_output = run_report(["--all"])
            self.assertIn("ALL MACHINES IN SELECTED SNAPSHOTS", all_output)
            self.assertIn("Game 4", all_output)
            self.assertIn("-> OFFLINE", all_output)
            game1_row = next(
                line for line in all_output.splitlines()
                if line.startswith("Game 1*")
            )
            self.assertIn("2 -> 1", game1_row)
            self.assertRegex(game1_row, r"\s+200\s+100\.0 pp$")
            self.assertIn(
                "observed in snapshot 2026-12-10 12:00:00", all_output
            )
            no_history_section = all_output.split(
                "\nNO HISTORICAL RECORD\n", 1
            )[1]
            self.assertNotIn("Game 1", no_history_section)
            self.assertIn("Game 3", no_history_section)

            game2_row = next(
                line for line in all_output.splitlines()
                if line.startswith("Game 2 ")
            )
            self.assertNotIn("Game 2*", all_output)
            self.assertIn("2 -> 1", game2_row)
            self.assertRegex(game2_row, r"\s+30\s+100\.0 pp$")

            custom_output = run_report(["--baseline-date", "2026-12-10"])
            self.assertIn("Previous: old (2026-12-10 12:00:00)", custom_output)
            self.assertIn("Selected baseline", custom_output)
            self.assertIn("Selected baseline comparisons: 2", custom_output)
            self.assertIn("Historical fallback comparisons: 0", custom_output)
            self.assertNotIn("Game 1*", custom_output)

    def test_normal_comparison(self):
        old_scores = {
            "100": make_score("Vector", 5, 500000, 12, 63.6)
        }
        new_scores = {
            "100": make_score("Vector", 3, 600000, 14, 84.6)
        }

        comparable, baselines, missing = compare_rankings(
            old_scores, new_scores, {"100"}, {"100"}
        )

        self.assertEqual(len(comparable), 1)
        self.assertEqual(comparable[0]["rank_change"], 2)
        self.assertEqual(comparable[0]["score_change"], 100000)
        self.assertEqual(comparable[0]["player_change"], 2)
        self.assertAlmostEqual(comparable[0]["percentile_change"], 21.0)
        self.assertEqual(baselines, [])
        self.assertEqual(missing, [])

    def test_new_personal_score(self):
        old_scores = {}
        new_scores = {
            "100": make_score("Vector", 8, 404450, 12, 36.4)
        }

        comparable, baselines, missing = compare_rankings(
            old_scores, new_scores, {"100"}, {"100"}
        )

        self.assertEqual(comparable, [])
        self.assertEqual(baselines, [new_scores["100"]])
        self.assertEqual(missing, [])

    def test_missing_personal_score(self):
        old_scores = {
            "100": make_score("Vector", 8, 404450, 12, 36.4)
        }
        new_scores = {}

        comparable, baselines, missing = compare_rankings(
            old_scores, new_scores, {"100"}, {"100"}
        )

        self.assertEqual(comparable, [])
        self.assertEqual(baselines, [])
        self.assertEqual(missing, ["Vector"])

    def test_offline_machine_in_all_mode(self):
        old_scores = {
            "100": make_score("Vector", 8, 404450, 12, 36.4)
        }
        new_scores = {}

        comparable, baselines, missing = compare_rankings(
            old_scores, new_scores, {"100"}, set(),
            include_offline=True
        )

        self.assertEqual(len(comparable), 1)
        self.assertTrue(comparable[0]["offline"])
        self.assertEqual(comparable[0]["machine"], "Vector")
        self.assertEqual(comparable[0]["old_rank"], 8)
        self.assertIsNone(comparable[0]["new_rank"])
        self.assertEqual(baselines, [])
        self.assertEqual(missing, [])

    def test_offline_machine_without_all_mode(self):
        old_scores = {
            "100": make_score("Vector", 8, 404450, 12, 36.4)
        }
        new_scores = {}

        comparable, baselines, missing = compare_rankings(
            old_scores, new_scores, {"100"}, set(),
            include_offline=False
        )

        self.assertEqual(comparable, [])
        self.assertEqual(missing, ["Vector"])

    def test_no_personal_score_in_either_snapshot(self):
        comparable, baselines, missing = compare_rankings(
            {}, {}, {"100"}, {"100"}
        )

        self.assertEqual(comparable, [])
        self.assertEqual(baselines, [])
        self.assertEqual(missing, [])


    def create_connection(self, scores):
        connection = sqlite3.connect(":memory:")
        connection.executescript("""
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
        connection.execute(
            "INSERT INTO machine_observations VALUES (1, 100, 'Vector', '')"
        )
        connection.executemany(
            "INSERT INTO scores VALUES (1, 100, ?, ?, ?)",
            scores,
        )
        self.addCleanup(connection.close)
        return connection

    def test_load_player_rankings(self):
        connection = self.create_connection([
            ("AAA", 1, 900000),
            ("BBB", 2, 800000),
            ("TMB", 3, 700000),
            ("CCC", 4, 600000),
        ])

        rankings = load_player_rankings_db(connection, 1, "TMB")
        self.assertEqual(rankings["100"]["machine"], "Vector")
        self.assertEqual(rankings["100"]["rank"], 3)
        self.assertEqual(rankings["100"]["score"], 700000)
        self.assertEqual(rankings["100"]["players"], 4)
        self.assertAlmostEqual(rankings["100"]["percentile"], 33.3333333)

    def test_load_player_rankings_single_player(self):
        connection = self.create_connection([("TMB", 1, 700000)])
        rankings = load_player_rankings_db(connection, 1, "TMB")
        self.assertEqual(rankings["100"]["players"], 1)
        self.assertEqual(rankings["100"]["percentile"], 100)

    def test_load_player_rankings_player_not_found(self):
        connection = self.create_connection([("AAA", 1, 900000)])
        rankings = load_player_rankings_db(connection, 1, "TMB")
        self.assertEqual(rankings, {})

    def test_load_snapshot_machines(self):
        connection = self.create_connection([("AAA", 1, 900000)])
        self.assertEqual(
            load_snapshot_machines(connection, 1),
            {"100": "Vector"},
        )


if __name__ == "__main__":
    unittest.main()
