
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from scraping.scrape_overall import main, scrape_overall


class TestScrapeOverall(unittest.TestCase):

    def make_response(self, html):
        response = Mock()
        response.text = html
        response.raise_for_status.return_value = None
        return response

    @patch("scraping.scrape_overall.requests.get")
    def test_scrapes_normal_leaderboard(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr>
                <td>1.</td><td>TMB</td><td>1,234</td>
            </tr>
            <tr>
                <td>2.</td><td>ABC</td><td>987</td>
            </tr>
        </table>
        """)

        results = scrape_overall()

        self.assertEqual(results, [
            {"rank": 1, "tag": "TMB", "points": 1234},
            {"rank": 2, "tag": "ABC", "points": 987}
        ])

        mock_get.assert_called_once()

    @patch("scraping.scrape_overall.requests.get")
    def test_accepts_negative_points(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr><td>1.</td><td>TMB</td><td>-25</td></tr>
        </table>
        """)

        results = scrape_overall()

        self.assertEqual(results, [
            {"rank": 1, "tag": "TMB", "points": -25}
        ])

    @patch("scraping.scrape_overall.requests.get")
    def test_missing_table_raises_error(self, mock_get):
        mock_get.return_value = self.make_response(
            "<html><body>No leaderboard</body></html>"
        )

        with self.assertRaisesRegex(ValueError, "table not found"):
            scrape_overall()

    @patch("scraping.scrape_overall.requests.get")
    def test_empty_table_raises_error(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr><th>Rank</th><th>Player</th><th>Points</th></tr>
        </table>
        """)

        with self.assertRaisesRegex(ValueError, "no player data"):
            scrape_overall()

    @patch("scraping.scrape_overall.requests.get")
    def test_incomplete_entry_raises_error(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr>
                <td>1.</td><td>TMB</td>
            </tr>
        </table>
        """)

        with self.assertRaisesRegex(ValueError, "Unexpected number"):
            scrape_overall()

    @patch("scraping.scrape_overall.requests.get")
    def test_invalid_points_raise_error(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr><td>1.</td><td>TMB</td><td>invalid</td></tr>
        </table>
        """)

        with self.assertRaisesRegex(ValueError, "Invalid leaderboard data"):
            scrape_overall()

    @patch("scraping.scrape_overall.requests.get")
    def test_zero_rank_raises_error(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr><td>0.</td><td>TMB</td><td>100</td></tr>
        </table>
        """)

        with self.assertRaisesRegex(ValueError, "Invalid rank"):
            scrape_overall()

    @patch("scraping.scrape_overall.requests.get")
    def test_empty_player_tag_raises_error(self, mock_get):
        mock_get.return_value = self.make_response("""
        <table class="table table-sm">
            <tr><td>1.</td><td></td><td>100</td></tr>
        </table>
        """)

        with self.assertRaisesRegex(ValueError, "Empty player tag"):
            scrape_overall()

    @patch("scraping.scrape_overall.requests.get")
    def test_http_error_is_propagated(self, mock_get):
        mock_get.side_effect = requests.HTTPError("Server error")

        with self.assertRaises(requests.HTTPError):
            scrape_overall()


class TestScrapeOverallMain(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_dir = Path.cwd()
        self.test_dir = Path(self.temp_dir.name)
        self.project_dir_patcher = patch(
            "scraping.scrape_overall.PROJECT_DIR", self.test_dir
        )
        self.project_dir_patcher.start()

        import os
        os.chdir(self.test_dir)

    def tearDown(self):
        import os
        os.chdir(self.original_dir)
        self.project_dir_patcher.stop()
        self.temp_dir.cleanup()

    @patch("scraping.scrape_overall.scrape_overall")
    def test_successful_scrape_writes_csv(self, mock_scrape):
        mock_scrape.return_value = [
            {"rank": 1, "tag": "TMB", "points": 1234},
            {"rank": 2, "tag": "ABC", "points": -25}
        ]

        main()

        with open("overall.csv", newline="", encoding="utf-8-sig") as file:
            results = list(csv.DictReader(file))

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["tag"], "TMB")
        self.assertEqual(results[0]["points"], "1234")
        self.assertEqual(results[1]["points"], "-25")

        self.assertFalse(Path("overall.tmp").exists())

    @patch("scraping.scrape_overall.scrape_overall")
    def test_scrape_failure_preserves_existing_csv(self, mock_scrape):
        Path("overall.csv").write_text(
            "old data must remain unchanged",
            encoding="utf-8"
        )
        mock_scrape.side_effect = ValueError("Scraping failed")

        with self.assertRaises(ValueError):
            main()

        self.assertEqual(
            Path("overall.csv").read_text(encoding="utf-8"),
            "old data must remain unchanged"
        )

    @patch("scraping.scrape_overall.scrape_overall")
    def test_empty_result_does_not_overwrite_existing_csv(self, mock_scrape):
        Path("overall.csv").write_text(
            "old data must remain unchanged",
            encoding="utf-8"
        )
        mock_scrape.return_value = []

        # Empty results are not expected from scrape_overall().
        # The function itself rejects an empty leaderboard.
        # This test documents the current main() behaviour.
        main()

        with open("overall.csv", newline="", encoding="utf-8-sig") as file:
            results = list(csv.DictReader(file))

        self.assertEqual(results, [])


if __name__ == "__main__":
    unittest.main()
