
import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parent / "flipperikellari.db"
SCHEMA_VERSION = 1


def get_connection(database_path=None):
    if database_path is None:
        database_path = DATABASE_PATH

    connection = sqlite3.connect(database_path)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(database_path=None):
    connection = get_connection(database_path)
    try:
        _initialize_database(connection)
    finally:
        connection.close()


def _initialize_database(connection):
    with connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS schema_info (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                version INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS snapshots (
                snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                captured_at TEXT NOT NULL,
                source_folder TEXT NOT NULL UNIQUE,
                imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS machines (
                machine_id INTEGER PRIMARY KEY
            );

            CREATE TABLE IF NOT EXISTS machine_observations (
                snapshot_id INTEGER NOT NULL,
                machine_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                url TEXT NOT NULL,

                PRIMARY KEY (snapshot_id, machine_id),

                FOREIGN KEY (snapshot_id)
                    REFERENCES snapshots(snapshot_id),

                FOREIGN KEY (machine_id)
                    REFERENCES machines(machine_id)
            );

            CREATE TABLE IF NOT EXISTS players (
                tag TEXT PRIMARY KEY
            );

            CREATE TABLE IF NOT EXISTS scores (
                snapshot_id INTEGER NOT NULL,
                machine_id INTEGER NOT NULL,
                tag TEXT NOT NULL,
                rank INTEGER NOT NULL,
                score INTEGER NOT NULL,

                PRIMARY KEY (snapshot_id, machine_id, tag),

                FOREIGN KEY (snapshot_id)
                    REFERENCES snapshots(snapshot_id),

                FOREIGN KEY (machine_id)
                    REFERENCES machines(machine_id),

                FOREIGN KEY (tag)
                    REFERENCES players(tag)
            );

            CREATE TABLE IF NOT EXISTS overall_rankings (
                snapshot_id INTEGER NOT NULL,
                tag TEXT NOT NULL,
                rank INTEGER NOT NULL,
                points INTEGER NOT NULL,

                PRIMARY KEY (snapshot_id, tag),

                FOREIGN KEY (snapshot_id)
                    REFERENCES snapshots(snapshot_id),

                FOREIGN KEY (tag)
                    REFERENCES players(tag)
            );

            CREATE INDEX IF NOT EXISTS idx_scores_machine
                ON scores(machine_id);

            CREATE INDEX IF NOT EXISTS idx_scores_player
                ON scores(tag);

            CREATE INDEX IF NOT EXISTS idx_snapshots_captured
                ON snapshots(captured_at);
        """)

        connection.execute(
            """
            INSERT OR IGNORE INTO schema_info (id, version)
            VALUES (1, ?)
            """,
            (SCHEMA_VERSION,)
        )


if __name__ == "__main__":
    initialize_database()
    print(f"Database initialized: {DATABASE_PATH}")
