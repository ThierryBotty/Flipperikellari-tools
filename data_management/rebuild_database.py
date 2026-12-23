import csv
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import database
from data_management.import_snapshots import (
    SNAPSHOT_DIR,
    get_snapshot_folders,
    import_snapshot,
)
from diagnostics.check_database_consistency import (
    connect_read_only,
    verify_database,
)


class RebuildVerificationError(RuntimeError):
    pass


def _remove_build_files(database_path):
    for suffix in ("", "-journal", "-wal", "-shm"):
        artifact = Path(f"{database_path}{suffix}")
        if artifact.exists():
            artifact.unlink()


def rebuild_database(snapshots_dir=None):
    if snapshots_dir is None:
        snapshots_dir = SNAPSHOT_DIR
    snapshots_dir = Path(snapshots_dir)
    folders = get_snapshot_folders(snapshots_dir)
    if not folders:
        raise ValueError(f"No complete snapshots found in {snapshots_dir}")

    descriptor, temporary_name = tempfile.mkstemp(
        prefix="flipperikellari-rebuild-",
        suffix=".db",
        dir=database.DATABASE_PATH.parent,
    )
    temporary_path = Path(temporary_name)
    keep_build = False

    try:
        os.close(descriptor)
        database.initialize_database(temporary_path)

        with closing(database.get_connection(temporary_path)) as connection:
            with connection:
                for folder in folders:
                    import_snapshot(connection, folder)

        with closing(connect_read_only(temporary_path)) as connection:
            errors = verify_database(connection, snapshots_dir)

        if errors:
            raise RebuildVerificationError("; ".join(errors))

        keep_build = True
        return temporary_path.resolve()
    finally:
        if not keep_build:
            _remove_build_files(temporary_path)


def main(snapshots_dir=None):
    try:
        rebuilt_database = rebuild_database(snapshots_dir)
    except (
        OSError,
        sqlite3.Error,
        ValueError,
        csv.Error,
        RebuildVerificationError,
    ) as error:
        print(f"ERROR: Database rebuild failed: {error}")
        return 1

    print(f"Verified rebuild created at: {rebuilt_database}")
    print("The active database was not changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
