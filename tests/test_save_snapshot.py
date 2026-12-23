import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from data_management import save_snapshot


class TestSaveSnapshot(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.project_dir = Path(self.temp_dir.name)
        self.snapshot_dir = self.project_dir / "snapshots"
        self.snapshot_dir.mkdir()
        self.fixed_time = datetime(2026, 12, 12, 10, 30, 0)
        self.project_patcher = patch.object(
            save_snapshot, "PROJECT_DIR", self.project_dir
        )
        self.snapshot_patcher = patch.object(
            save_snapshot, "SNAPSHOT_DIR", self.snapshot_dir
        )
        self.clock_patcher = patch.object(save_snapshot, "datetime")
        self.project_patcher.start()
        self.snapshot_patcher.start()
        self.clock = self.clock_patcher.start()
        self.clock.now.return_value = self.fixed_time
        self.addCleanup(self.project_patcher.stop)
        self.addCleanup(self.snapshot_patcher.stop)
        self.addCleanup(self.clock_patcher.stop)

    def create_sources(self, prefix="source"):
        for filename in save_snapshot.FILES:
            (self.project_dir / filename).write_text(
                f"{prefix} for {filename}\n",
                encoding="utf-8",
            )

    def create_snapshot(self, folder_name, prefix="source"):
        snapshot = self.snapshot_dir / folder_name
        snapshot.mkdir()
        for filename in save_snapshot.FILES:
            (snapshot / filename).write_text(
                f"{prefix} for {filename}\n",
                encoding="utf-8",
            )
        return snapshot

    def test_unchanged_sources_do_not_create_duplicate_same_day_snapshot(self):
        self.create_sources()
        existing = self.create_snapshot("2026-12-12_010000")
        marker = existing / "preserve.txt"
        marker.write_text("keep", encoding="utf-8")

        save_snapshot.main()

        self.assertEqual(
            sorted(folder.name for folder in self.snapshot_dir.iterdir()),
            ["2026-12-12_010000"],
        )
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_changed_sources_create_another_snapshot_on_the_same_day(self):
        self.create_sources(prefix="old")
        old_snapshot = self.create_snapshot(
            "2026-12-12_010000", prefix="old"
        )
        self.create_sources(prefix="new")

        save_snapshot.main()

        created = self.snapshot_dir / "2026-12-12_103000"
        self.assertTrue(created.is_dir())
        self.assertTrue(old_snapshot.is_dir())
        self.assertEqual(
            sorted(path.name for path in created.iterdir()),
            sorted(save_snapshot.FILES),
        )
        self.assertEqual(
            (old_snapshot / "scores.csv").read_text(encoding="utf-8"),
            "old for scores.csv\n",
        )
        self.assertEqual(
            (created / "scores.csv").read_text(encoding="utf-8"),
            "new for scores.csv\n",
        )

    def test_changed_sources_use_a_unique_importer_compatible_timestamp(self):
        self.create_sources(prefix="new")
        collision = self.create_snapshot(
            "2026-12-12_103000", prefix="old"
        )

        save_snapshot.main()

        created = self.snapshot_dir / "2026-12-12_103001"
        self.assertTrue(collision.is_dir())
        self.assertTrue(created.is_dir())
        datetime.strptime(created.name, "%Y-%m-%d_%H%M%S")

    def test_creates_first_snapshot_and_preserves_older_incomplete_folder(self):
        self.create_sources()
        older = self.snapshot_dir / "2026-12-11_230000"
        older.mkdir()
        marker = older / "preserve.txt"
        marker.write_text("keep", encoding="utf-8")

        save_snapshot.main()

        created = self.snapshot_dir / "2026-12-12_103000"
        self.assertTrue(created.is_dir())
        self.assertEqual(
            sorted(path.name for path in created.iterdir()),
            sorted(save_snapshot.FILES),
        )
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep")

    def test_missing_source_does_not_create_snapshot_directory(self):
        (self.project_dir / "machines.csv").write_text(
            "machine_id,name,url\n",
            encoding="utf-8",
        )
        (self.project_dir / "scores.csv").write_text(
            "machine_id,rank,tag,score\n",
            encoding="utf-8",
        )

        with self.assertRaises(FileNotFoundError):
            save_snapshot.main()

        self.assertEqual(list(self.snapshot_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
