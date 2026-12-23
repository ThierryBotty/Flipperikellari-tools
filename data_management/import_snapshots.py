
import csv
from pathlib import Path
from datetime import datetime

from database import get_connection, initialize_database
from validate import validate_data


PROJECT_DIR = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = PROJECT_DIR / "snapshots"

REQUIRED_COLUMNS = {
    "machines.csv": {"machine_id", "name", "url"},
    "scores.csv": {"machine_id", "rank", "tag", "score"},
    "overall.csv": {"rank", "tag", "points"},
}


def load_csv(path, required_columns):
    if not path.is_file():
        raise FileNotFoundError(f"Missing required snapshot file: {path}")

    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        if reader.fieldnames is None:
            raise ValueError(f"{path.name} has no header")

        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"{path.name} contains duplicate column names")

        missing_columns = required_columns - set(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                f"{path.name} is missing columns: "
                f"{', '.join(sorted(missing_columns))}"
            )

        rows = []
        for line, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(
                    f"{path.name} line {line} has more values than columns"
                )

            missing_values = [
                column for column in required_columns
                if row.get(column) is None
            ]
            if missing_values:
                raise ValueError(
                    f"{path.name} line {line} is missing values for: "
                    f"{', '.join(sorted(missing_values))}"
                )
            rows.append(row)

        return rows


def load_and_validate_snapshot(folder):
    data = {
        filename: load_csv(folder / filename, required_columns)
        for filename, required_columns in REQUIRED_COLUMNS.items()
    }

    for line, row in enumerate(data["machines.csv"], start=2):
        if not row["url"].strip():
            raise ValueError(
                f"machines.csv line {line} has an empty machine URL"
            )

    if not validate_data(folder):
        raise ValueError(f"Snapshot {folder.name} failed CSV validation")

    return data["machines.csv"], data["scores.csv"], data["overall.csv"]


def get_snapshot_folders(snapshot_dir=None):
    if snapshot_dir is None:
        snapshot_dir = SNAPSHOT_DIR

    return sorted(
        folder for folder in snapshot_dir.iterdir()
        if folder.is_dir()
        and all(
            (folder / filename).exists()
            for filename in ("machines.csv", "scores.csv", "overall.csv")
        )
    )


def import_snapshot(connection, folder):
    existing = connection.execute(
        "SELECT 1 FROM snapshots WHERE source_folder = ?",
        (folder.name,)
    ).fetchone()

    if existing:
        print(f"Skipped {folder.name}: already imported")
        return False

    captured_at = datetime.strptime(
        folder.name, "%Y-%m-%d_%H%M%S"
    ).isoformat(sep=" ")

    machines, scores, overall = load_and_validate_snapshot(folder)

    cursor = connection.execute(
        """
        INSERT OR IGNORE INTO snapshots (captured_at, source_folder)
        VALUES (?, ?)
        """,
        (captured_at, folder.name)
    )

    if cursor.rowcount == 0:
        print(f"Skipped {folder.name}: already imported")
        return False

    snapshot_id = cursor.lastrowid

    for row in machines:
        machine_id = int(row["machine_id"])

        connection.execute(
            "INSERT OR IGNORE INTO machines (machine_id) VALUES (?)",
            (machine_id,)
        )

        connection.execute(
            """
            INSERT INTO machine_observations
                (snapshot_id, machine_id, name, url)
            VALUES (?, ?, ?, ?)
            """,
            (snapshot_id, machine_id, row["name"], row["url"])
        )

    for row in scores:
        tag = row["tag"].strip()
        machine_id = int(row["machine_id"])

        connection.execute(
            "INSERT OR IGNORE INTO machines (machine_id) VALUES (?)",
            (machine_id,)
        )

        connection.execute(
            "INSERT OR IGNORE INTO players (tag) VALUES (?)",
            (tag,)
        )

        connection.execute(
            """
            INSERT INTO scores
                (snapshot_id, machine_id, tag, rank, score)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                snapshot_id,
                machine_id,
                tag,
                int(row["rank"]),
                int(row["score"])
            )
        )

    for row in overall:
        tag = row["tag"].strip()

        connection.execute(
            "INSERT OR IGNORE INTO players (tag) VALUES (?)",
            (tag,)
        )

        connection.execute(
            """
            INSERT INTO overall_rankings
                (snapshot_id, tag, rank, points)
            VALUES (?, ?, ?, ?)
            """,
            (
                snapshot_id,
                tag,
                int(row["rank"]),
                int(row["points"])
            )
        )

    print(
        f"Imported {folder.name}: "
        f"{len(machines)} machines, "
        f"{len(scores)} scores, "
        f"{len(overall)} overall rankings"
    )

    return True


def main():
    initialize_database()

    folders = get_snapshot_folders()

    if not folders:
        raise RuntimeError(
            f"No complete snapshots found in {SNAPSHOT_DIR}; "
            "refusing to report a successful import."
        )

    imported = 0

    connection = get_connection()
    try:
        with connection:
            for folder in folders:
                if import_snapshot(connection, folder):
                    imported += 1
    finally:
        connection.close()

    print(f"\nFinished. Imported {imported} new snapshots.")


if __name__ == "__main__":
    main()
