
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from scraping.scrape_scores import ScrapeError, main, scrape_machine


class TestScrapeMachine(unittest.TestCase):

    def setUp(self):
        self.machine = {
            "machine_id": "123",
            "url": "https://example.com/machine/123"
        }
        self.session = Mock()

    def make_response(self, html):
        response = Mock()
        response.text = html
        response.raise_for_status.return_value = None
        self.session.get.return_value = response
        return response

    def test_scrapes_normal_leaderboard(self):
        html = """
        <table class="table table-sm">
            <tr><th>Rank</th><th>Player</th><th>Score</th></tr>
            <tr><td>1.</td><td>TMB</td><td>1,234,567</td></tr>
            <tr><td>2.</td><td>ABC</td><td>987,654</td></tr>
        </table>
        """
        self.make_response(html)

        results = scrape_machine(self.session, self.machine)

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0], {
            "machine_id": "123",
            "rank": 1,
            "tag": "TMB",
            "score": 1234567
        })
        self.assertEqual(results[1]["rank"], 2)
        self.assertEqual(results[1]["score"], 987654)

    def test_accepts_empty_leaderboard(self):
        html = """
        <table class="table table-sm">
            <tr><th>Rank</th><th>Player</th><th>Score</th></tr>
        </table>
        """
        self.make_response(html)

        results = scrape_machine(self.session, self.machine)

        self.assertEqual(results, [])

    def test_missing_table_raises_scrape_error(self):
        self.make_response("<html><body>No leaderboard</body></html>")

        with self.assertRaises(ScrapeError):
            scrape_machine(self.session, self.machine)

    def test_malformed_row_raises_scrape_error(self):
        html = """
        <table class="table table-sm">
            <tr><td>1.</td><td>TMB</td></tr>
        </table>
        """
        self.make_response(html)

        with self.assertRaises(ScrapeError):
            scrape_machine(self.session, self.machine)

    def test_http_error_is_propagated(self):
        self.session.get.side_effect = requests.HTTPError("Server error")

        with self.assertRaises(requests.HTTPError):
            scrape_machine(self.session, self.machine)

    def test_invalid_score_is_propagated(self):
        html = """
        <table class="table table-sm">
            <tr><td>1.</td><td>TMB</td><td>not a score</td></tr>
        </table>
        """
        self.make_response(html)

        with self.assertRaises(ValueError):
            scrape_machine(self.session, self.machine)


class TestScrapeScoresMain(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_dir = Path.cwd()
        self.test_dir = Path(self.temp_dir.name)
        self.project_dir_patcher = patch(
            "scraping.scrape_scores.PROJECT_DIR", self.test_dir
        )
        self.project_dir_patcher.start()
        import os
        os.chdir(self.test_dir)

        with open("machines.csv", "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=["machine_id", "url"])
            writer.writeheader()
            writer.writerow({
                "machine_id": "123",
                "url": "https://example.com/machine/123"
            })

    def tearDown(self):
        import os
        os.chdir(self.original_dir)
        self.project_dir_patcher.stop()
        self.temp_dir.cleanup()

    @patch("scraping.scrape_scores.time.sleep")
    @patch("scraping.scrape_scores.requests.Session")
    def test_failed_scrape_does_not_overwrite_existing_scores(
        self, mock_session, mock_sleep
    ):
        Path("scores.csv").write_text(
            "old scores must remain unchanged",
            encoding="utf-8"
        )

        session = mock_session.return_value
        session.get.side_effect = requests.HTTPError("Server error")

        with self.assertRaises(SystemExit) as error:
            main()

        self.assertEqual(error.exception.code, 1)
        self.assertEqual(
            Path("scores.csv").read_text(encoding="utf-8"),
            "old scores must remain unchanged"
        )

    @patch("scraping.scrape_scores.time.sleep")
    @patch("scraping.scrape_scores.requests.Session")
    def test_successful_scrape_writes_scores(
        self, mock_session, mock_sleep
    ):
        response = Mock()
        response.text = """
        <table class="table table-sm">
            <tr><td>1.</td><td>TMB</td><td>123,456</td></tr>
        </table>
        """
        response.raise_for_status.return_value = None

        session = mock_session.return_value
        session.get.return_value = response

        main()

        with open("scores.csv", newline="", encoding="utf-8-sig") as file:
            results = list(csv.DictReader(file))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["machine_id"], "123")
        self.assertEqual(results[0]["tag"], "TMB")
        self.assertEqual(results[0]["score"], "123456")

    @patch("scraping.scrape_scores.time.sleep")
    @patch("scraping.scrape_scores.requests.Session")
    def test_empty_valid_leaderboard_writes_header_only(
        self, mock_session, mock_sleep
    ):
        response = Mock()
        response.text = """
        <table class="table table-sm">
            <tr><th>Rank</th><th>Player</th><th>Score</th></tr>
        </table>
        """
        response.raise_for_status.return_value = None

        session = mock_session.return_value
        session.get.return_value = response

        main()

        with open("scores.csv", newline="", encoding="utf-8-sig") as file:
            results = list(csv.DictReader(file))

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
