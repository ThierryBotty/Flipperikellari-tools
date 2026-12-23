"""Verify that SQLite contains the newest complete snapshot folder."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from data_management.import_snapshots import get_snapshot_folders


PROJECT_DIR = Path(__file__).resolve().parents[1]
DATABASE = PROJECT_DIR / "flipperikellari.db"
SNAPSHOT_DIR = PROJECT_DIR / "snapshots"


def open_read_only_connection(database_path):
    uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def verify_latest_snapshot_imported(connection, snapshots_dir=SNAPSHOT_DIR):
    folders = get_snapshot_folders(snapshots_dir)
    if not folders:
        raise ValueError(f"No complete snapshots found in {snapshots_dir}")

    newest_folder = folders[-1].name
    newest_imported = connection.execute(
        """
        SELECT source_folder
        FROM snapshots
        ORDER BY captured_at DESC, snapshot_id DESC
        LIMIT 1
        """
    ).fetchone()
    imported_folder = newest_imported[0] if newest_imported else None
    if imported_folder != newest_folder:
        raise ValueError(
            "Newest eligible snapshot is not the newest imported snapshot: "
            f"eligible={newest_folder}, imported={imported_folder or 'none'}"
        )
    return newest_folder


def main(database_path=DATABASE, snapshots_dir=SNAPSHOT_DIR):
    try:
        with closing(open_read_only_connection(database_path)) as connection:
            newest = verify_latest_snapshot_imported(connection, snapshots_dir)
    except (OSError, sqlite3.DatabaseError, ValueError) as error:
        print(f"SNAPSHOT IMPORT VERIFICATION FAILED: {error}")
        return 1

    print(f"Newest eligible snapshot is imported: {newest}")
    return 0


def cli(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify that the newest complete snapshot is in SQLite."
    )
    parser.add_argument("--database", type=Path, default=DATABASE)
    parser.add_argument("--snapshots", type=Path, default=SNAPSHOT_DIR)
    args = parser.parse_args(argv)
    return main(args.database, args.snapshots)


if __name__ == "__main__":
    raise SystemExit(cli())
