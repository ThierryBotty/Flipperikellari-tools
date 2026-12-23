
import csv
import tempfile
import unittest
from pathlib import Path

from validate import validate_data


class TestValidateData(unittest.TestCase):

    def create_test_data(self, folder, machines, scores, overall):
        datasets = {
            "machines.csv": (
                ["machine_id", "name"], machines
            ),
            "scores.csv": (
                ["machine_id", "rank", "tag", "score"], scores
            ),
            "overall.csv": (
                ["rank", "tag", "points"], overall
            )
        }

        for filename, (headers, rows) in datasets.items():
            with open(
                folder / filename,
                "w",
                newline="",
                encoding="utf-8"
            ) as file:
                writer = csv.DictWriter(file, fieldnames=headers)
                writer.writeheader()
                writer.writerows(rows)

    def valid_data(self):
        machines = [
            {"machine_id": "100", "name": "Vector"}
        ]

        scores = [
            {"machine_id": "100", "rank": "1", "tag": "AAA", "score": "900000"},
            {"machine_id": "100", "rank": "2", "tag": "TMB", "score": "800000"}
        ]

        overall = [
            {"rank": "1", "tag": "AAA", "points": "100"},
            {"rank": "2", "tag": "TMB", "points": "80"}
        ]

        return machines, scores, overall

    def test_valid_data(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            data = self.valid_data()
            self.create_test_data(folder, *data)

            self.assertTrue(validate_data(folder))

    def test_duplicate_machine_id(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            machines.append(
                {"machine_id": "100", "name": "Another Machine"}
            )

            self.create_test_data(
                folder, machines, scores, overall
            )

            self.assertFalse(validate_data(folder))

    def test_invalid_score(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            scores[0]["score"] = "not-a-number"

            self.create_test_data(
                folder, machines, scores, overall
            )

            self.assertFalse(validate_data(folder))

    def test_duplicate_player_on_machine(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            scores.append({
                "machine_id": "100",
                "rank": "3",
                "tag": "AAA",
                "score": "700000"
            })

            self.create_test_data(
                folder, machines, scores, overall
            )

            self.assertFalse(validate_data(folder))

    def test_unknown_machine_is_warning(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            scores.append({
                "machine_id": "999",
                "rank": "1",
                "tag": "XYZ",
                "score": "500000"
            })

            self.create_test_data(
                folder, machines, scores, overall
            )

            self.assertTrue(validate_data(folder))

    def test_negative_overall_points_are_valid(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            overall[0]["points"] = "-10"

            self.create_test_data(
                folder, machines, scores, overall
            )

            self.assertTrue(validate_data(folder))

    def test_duplicate_rank_with_different_scores(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            scores[1]["rank"] = "1"

            self.create_test_data(folder, machines, scores, overall)

            self.assertFalse(validate_data(folder))

    def test_score_order_inconsistency(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            scores[0]["score"] = "700000"

            self.create_test_data(folder, machines, scores, overall)

            self.assertFalse(validate_data(folder))

    def test_equal_scores_are_allowed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            machines, scores, overall = self.valid_data()

            scores[1]["score"] = "900000"

            self.create_test_data(folder, machines, scores, overall)

            self.assertTrue(validate_data(folder))
        


if __name__ == "__main__":
    unittest.main()
