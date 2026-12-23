import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import database
from analysis import analyze_player


class TestAnalyzePlayer(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.database_path = self.root / "history.db"
        database.initialize_database(self.database_path)
        self.connection = sqlite3.connect(self.database_path)
        self.addCleanup(self.connection.close)
        self.add_history()
        self.config_path = self.root / "config.json"
        self.config_path.write_text(
            json.dumps({"default_player": "TMB"}), encoding="utf-8"
        )

    def add_snapshot(self, snapshot_id, captured_at, machines, scores):
        self.connection.execute(
            "INSERT INTO snapshots (snapshot_id, captured_at, source_folder) "
            "VALUES (?, ?, ?)",
            (snapshot_id, captured_at, f"snapshot-{snapshot_id}"),
        )
        for machine_id, _ in machines:
            self.connection.execute(
                "INSERT OR IGNORE INTO machines (machine_id) VALUES (?)",
                (machine_id,),
            )
        self.connection.executemany(
            "INSERT INTO machine_observations "
            "(snapshot_id, machine_id, name, url) VALUES (?, ?, ?, '')",
            [
                (snapshot_id, machine_id, name)
                for machine_id, name in machines
            ],
        )
        for _, tag, _, _ in scores:
            self.connection.execute(
                "INSERT OR IGNORE INTO players (tag) VALUES (?)", (tag,)
            )
        self.connection.executemany(
            "INSERT INTO scores "
            "(snapshot_id, machine_id, tag, rank, score) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (snapshot_id, machine_id, tag, rank, score)
                for machine_id, tag, rank, score in scores
            ],
        )

    def add_history(self):
        self.add_snapshot(
            1,
            "2026-01-01 10:00:00",
            [(1, "Old One"), (2, "Offline Machine"), (4, "Repeat Best")],
            [
                (1, "TMB", 2, 1000),
                (1, "AAA", 1, 1500),
                (1, "BBB", 3, 500),
                (2, "TMB", 1, 700),
                (2, "AAA", 2, 300),
                (4, "TMB", 2, 500),
                (4, "AAA", 1, 800),
            ],
        )
        self.add_snapshot(
            2,
            "2026-01-02 10:00:00",
            [
                (1, "Updated One"),
                (3, "No Personal Score"),
                (4, "Repeat Best"),
                (5, "Recent Best"),
            ],
            [
                (1, "TMB", 1, 1000),
                (1, "AAA", 2, 800),
                (4, "TMB", 1, 500),
                (4, "AAA", 2, 400),
                (3, "AAA", 1, 100),
                (5, "TMB", 2, 300),
                (5, "AAA", 1, 400),
            ],
        )
        self.connection.commit()

    def load_results(self):
        with closing(analyze_player.open_read_only_connection(self.database_path)) as connection:
            return analyze_player.load_personal_bests(connection, "TMB")

    def run_cli(self, *arguments):
        output = io.StringIO()
        with patch.object(analyze_player, "DATABASE", self.database_path):
            with patch("config.CONFIG_FILE", self.config_path):
                with patch("sys.argv", ["analyze_player", *arguments]):
                    with redirect_stdout(output):
                        analyze_player.main()
        return output.getvalue()

    @staticmethod
    def get_result(results, machine_id):
        return next(item for item in results if item["machine_id"] == machine_id)

    @staticmethod
    def output_machine_ids(output):
        return [
            int(line.split()[0])
            for line in output.splitlines()
            if line.split() and line.split()[0].isdigit()
        ]

    def test_best_score_context_and_availability_use_separate_snapshots(self):
        result = self.get_result(self.load_results(), 1)

        self.assertEqual(result["machine"], "Updated One")
        self.assertTrue(result["available"])
        self.assertEqual(
            (result["rank"], result["players"], result["score"]),
            (2, 3, 1000),
        )
        self.assertEqual(result["percentile"], 50.0)
        self.assertEqual(result["snapshot"], "2026-01-01 10:00:00")
        self.assertNotIn("2026-01-01 10:00:00", self.run_cli())

    def test_unavailable_machine_keeps_historical_personal_best(self):
        result = self.get_result(self.load_results(), 2)

        self.assertFalse(result["available"])
        self.assertEqual(result["machine"], "Offline Machine")
        self.assertEqual(
            (result["rank"], result["players"], result["score"]),
            (1, 2, 700),
        )
        self.assertEqual(result["percentile"], 100.0)
        self.assertEqual(result["snapshot"], "2026-01-01 10:00:00")

    def test_known_machine_without_personal_score_has_missing_values(self):
        result = self.get_result(self.load_results(), 3)

        self.assertTrue(result["available"])
        self.assertIsNone(result["rank"])
        self.assertIsNone(result["players"])
        self.assertIsNone(result["score"])
        self.assertIsNone(result["percentile"])
        self.assertIsNone(result["snapshot"])

    def test_repeated_best_score_uses_oldest_observation_context(self):
        result = self.get_result(self.load_results(), 4)

        self.assertEqual(result["score"], 500)
        self.assertEqual(result["rank"], 2)
        self.assertEqual(result["players"], 2)
        self.assertEqual(result["percentile"], 0.0)
        self.assertEqual(result["snapshot"], "2026-01-01 10:00:00")

    def test_default_sort_is_percentile_descending_with_missing_last(self):
        output = self.run_cli()

        self.assertIn("PLAYER PERFORMANCE: TMB", output)
        self.assertRegex(output.splitlines()[3], r"Percentile\s*$")
        self.assertNotIn("Available", output)
        self.assertNotIn("Observed", output)
        self.assertEqual(self.output_machine_ids(output), [2, 1, 4, 5, 3])
        self.assertNotIn("01 Jan 2026", output)
        self.assertIn("No Personal Score", output)
        self.assertFalse((self.root / "player_rankings.csv").exists())

    def test_all_shows_availability_and_formatted_earliest_observation(self):
        output = self.run_cli("--all")

        self.assertRegex(output, r"Available.*Observed")
        self.assertIn("earliest snapshot containing the personal best", output)
        self.assertIn("not its achievement date", output)
        self.assertIn("01 Jan 2026", output)
        self.assertNotIn("2026-01-01 10:00:00", output)
        machine_one = next(
            line for line in output.splitlines()
            if line.split() and line.split()[0] == "1"
        )
        self.assertIn("2", machine_one)
        self.assertIn("01 Jan 2026", machine_one)
        header = next(line for line in output.splitlines() if "Available" in line)
        available_start = header.index("Available")
        self.assertEqual(machine_one[available_start:available_start + 9], " " * 9)

        machine_two = next(
            line for line in output.splitlines()
            if line.split() and line.split()[0] == "2"
        )
        self.assertEqual(machine_two[available_start:available_start + 9], "       No")

    def test_standard_view_can_sort_by_observed_date(self):
        output = self.run_cli("--sort", "observed")
        alias_output = self.run_cli("--sort", "snapshot")

        self.assertEqual(self.output_machine_ids(output), [5, 1, 2, 4, 3])
        self.assertEqual(self.output_machine_ids(alias_output), [5, 1, 2, 4, 3])
        self.assertNotIn("Observed", output)

    def test_sort_fields_have_natural_order_and_support_override(self):
        results = self.load_results()

        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "rank")],
            [2, 1, 4, 5, 3],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "percentile", "asc")],
            [4, 5, 1, 2, 3],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "score")],
            [1, 2, 4, 5, 3],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "players")],
            [1, 2, 4, 5, 3],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "observed")],
            [5, 1, 2, 4, 3],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "snapshot")],
            [5, 1, 2, 4, 3],
        )

    def sorting_rows(self):
        results = [dict(item) for item in self.load_results()]
        values = {
            1: ("2026-03-01 10:00:00", 70.0, 2, 100, 4),
            2: ("2026-02-01 10:00:00", 70.0, 1, 100, 4),
            3: ("2026-02-01 10:00:00", 80.0, 2, 200, 4),
            4: ("2026-03-01 10:00:00", 70.0, 1, 100, 4),
            5: (None, None, None, None, None),
        }
        for item in results:
            observed, percentile, rank, score, players = values[item["machine_id"]]
            item.update({
                "snapshot": observed,
                "percentile": percentile,
                "rank": rank,
                "score": score,
                "players": players,
            })
        return results

    def test_multi_column_primary_secondary_and_tertiary_sorting(self):
        results = self.sorting_rows()

        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "observed,percentile", "asc")],
            [2, 3, 1, 4, 5],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "score,observed,rank", "asc")],
            [2, 4, 1, 3, 5],
        )

    def test_multi_column_order_applies_to_all_fields_and_missing_stays_last(self):
        results = self.sorting_rows()

        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "observed,percentile", "desc")],
            [1, 4, 3, 2, 5],
        )
        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(results, "rank,percentile", "asc")],
            [2, 4, 1, 3, 5],
        )

    def test_multi_column_sort_uses_machine_id_as_final_tie_breaker(self):
        results = self.sorting_rows()
        tied = [item for item in results if item["machine_id"] in (1, 4)]

        self.assertEqual(
            [item["machine_id"] for item in
             analyze_player.sort_personal_bests(tied, "rank,percentile", "desc")],
            [1, 4],
        )

    def test_sort_alias_invalid_and_repeated_fields(self):
        self.assertEqual(
            analyze_player.parse_sort_fields("snapshot,percentile"),
            ("observed", "percentile"),
        )
        for invalid in ("unknown", "percentile,percentile", "observed,snapshot", "rank,,score"):
            with self.subTest(sort=invalid):
                with self.assertRaisesRegex(ValueError, "Unsupported|more than once|comma-separated"):
                    analyze_player.parse_sort_fields(invalid)

        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
            self.run_cli("--sort", "score,score")
        self.assertEqual(error.exception.code, 2)
        self.assertIn("specified more than once", stderr.getvalue())

    def test_all_is_accepted_as_compatibility_alias_and_database_is_read_only(self):
        before = self.database_path.read_bytes()
        with closing(analyze_player.open_read_only_connection(self.database_path)) as connection:
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("DELETE FROM machines")

        output = self.run_cli("--all")

        self.assertIn("PLAYER PERFORMANCE: TMB", output)
        self.assertIn("Available", output)
        self.assertIn("Observed", output)
        self.assertEqual(self.database_path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
