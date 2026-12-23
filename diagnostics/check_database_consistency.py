import argparse
import csv
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from data_management.import_snapshots import (
    REQUIRED_COLUMNS,
    get_snapshot_folders,
    load_csv,
)


PROJECT_DIR = Path(__file__).resolve().parents[1]
DATABASE = PROJECT_DIR / "flipperikellari.db"
SNAPSHOT_DIR = PROJECT_DIR / "snapshots"
TABLES = (
    "snapshots",
    "machines",
    "machine_observations",
    "players",
    "scores",
    "overall_rankings",
)


def connect_read_only(database_path=DATABASE):
    if not database_path.is_file():
        raise FileNotFoundError(f"Database not found: {database_path}")

    database_uri = database_path.resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(database_uri, uri=True)


def _snapshot_consistency_errors(connection, snapshot_id, source_folder,
                                 snapshots_dir):
    if Path(source_folder).name != source_folder:
        return [f"{source_folder}: invalid snapshot folder name"]

    folder = snapshots_dir / source_folder
    if not folder.is_dir():
        return [f"{source_folder}: source snapshot folder is missing"]

    try:
        machines = load_csv(
            folder / "machines.csv",
            REQUIRED_COLUMNS["machines.csv"],
        )
        scores = load_csv(
            folder / "scores.csv",
            REQUIRED_COLUMNS["scores.csv"],
        )
        overall = load_csv(
            folder / "overall.csv",
            REQUIRED_COLUMNS["overall.csv"],
        )

        expected_rows = (
            (
                "machine observations",
                Counter(
                    (
                        int(row["machine_id"]),
                        row["name"],
                        row["url"],
                    )
                    for row in machines
                ),
                """
                SELECT machine_id, name, url
                FROM machine_observations
                WHERE snapshot_id = ?
                """,
            ),
            (
                "scores",
                Counter(
                    (
                        int(row["machine_id"]),
                        row["tag"].strip(),
                        int(row["rank"]),
                        int(row["score"]),
                    )
                    for row in scores
                ),
                """
                SELECT machine_id, tag, rank, score
                FROM scores
                WHERE snapshot_id = ?
                """,
            ),
            (
                "overall rankings",
                Counter(
                    (
                        row["tag"].strip(),
                        int(row["rank"]),
                        int(row["points"]),
                    )
                    for row in overall
                ),
                """
                SELECT tag, rank, points
                FROM overall_rankings
                WHERE snapshot_id = ?
                """,
            ),
        )
    except (OSError, ValueError, csv.Error) as error:
        return [f"{source_folder}: unable to read source CSVs: {error}"]

    errors = []
    for label, expected, query in expected_rows:
        actual = Counter(connection.execute(query, (snapshot_id,)).fetchall())
        if actual != expected:
            errors.append(
                f"{source_folder}: {label} differ between CSV and SQLite "
                f"(CSV {sum(expected.values())}, SQLite {sum(actual.values())})"
            )
    return errors


def verify_database(connection, snapshots_dir=SNAPSHOT_DIR):
    errors = []

    integrity = connection.execute("PRAGMA integrity_check").fetchall()
    if integrity != [("ok",)]:
        errors.append(f"SQLite integrity check failed: {integrity}")

    foreign_key_violations = connection.execute(
        "PRAGMA foreign_key_check"
    ).fetchall()
    if foreign_key_violations:
        errors.append(
            "SQLite foreign key check found "
            f"{len(foreign_key_violations)} violation(s)"
        )

    snapshots = connection.execute(
        "SELECT snapshot_id, source_folder FROM snapshots ORDER BY captured_at"
    ).fetchall()
    imported_folders = set()
    for snapshot_id, source_folder in snapshots:
        imported_folders.add(source_folder)
        errors.extend(
            _snapshot_consistency_errors(
                connection,
                snapshot_id,
                source_folder,
                snapshots_dir,
            )
        )

    eligible_folders = {
        folder.name
        for folder in get_snapshot_folders(snapshots_dir)
    } if snapshots_dir.is_dir() else set()
    for source_folder in sorted(eligible_folders - imported_folders):
        errors.append(
            f"{source_folder}: eligible snapshot folder has not been imported"
        )

    return errors


def main(database_path=DATABASE, snapshots_dir=SNAPSHOT_DIR):
    try:
        connection = connect_read_only(database_path)
        with closing(connection):
            print("DATABASE CONSISTENCY CHECK")
            print("-" * 40)

            for table in TABLES:
                count = connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
                print(f"{table:<25} {count:>8,}")

            errors = verify_database(connection, snapshots_dir)
    except (FileNotFoundError, sqlite3.DatabaseError) as error:
        print(f"ERROR: {error}")
        return 1

    if errors:
        print("\nERRORS")
        for error in errors:
            print(f"  {error}")
        return 1

    print("\nSQLite integrity, foreign keys, and snapshot CSVs are consistent.")
    return 0


def cli(argv=None):
    parser = argparse.ArgumentParser(
        description="Check SQLite integrity and consistency with snapshot CSVs."
    )
    parser.add_argument(
        "--database",
        type=Path,
        default=DATABASE,
        help="SQLite database to check (default: project database)",
    )
    parser.add_argument(
        "--snapshots",
        type=Path,
        default=SNAPSHOT_DIR,
        help="snapshot directory to check (default: project snapshots)",
    )
    args = parser.parse_args(argv)
    return main(args.database, args.snapshots)


if __name__ == "__main__":
    raise SystemExit(cli())
