
import shutil
import tempfile
from pathlib import Path
from datetime import datetime, timedelta

FILES = ["machines.csv", "scores.csv", "overall.csv"]
PROJECT_DIR = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = PROJECT_DIR / "snapshots"


def get_latest_complete_snapshot():
    if not SNAPSHOT_DIR.is_dir():
        return None

    snapshots = sorted(
        folder for folder in SNAPSHOT_DIR.iterdir()
        if folder.is_dir()
        and all((folder / filename).is_file() for filename in FILES)
    )
    return snapshots[-1] if snapshots else None


def matches_snapshot_sources(snapshot_dir, sources):
    return all(
        (snapshot_dir / filename).read_bytes() == source.read_bytes()
        for filename, source in sources.items()
    )


def unique_snapshot_path(captured_at):
    while True:
        timestamp = captured_at.strftime("%Y-%m-%d_%H%M%S")
        snapshot_dir = SNAPSHOT_DIR / timestamp
        if not snapshot_dir.exists():
            return snapshot_dir
        captured_at += timedelta(seconds=1)


def remove_staging_directory(staging_dir):
    if staging_dir.resolve().parent != SNAPSHOT_DIR.resolve():
        raise ValueError("Refusing to remove a staging path outside snapshots.")
    shutil.rmtree(staging_dir)


def main():
    captured_at = datetime.now()
    sources = {filename: PROJECT_DIR / filename for filename in FILES}
    missing_files = [
        filename for filename, source in sources.items()
        if not source.is_file()
    ]
    if missing_files:
        raise FileNotFoundError(
            "Missing required file(s): " + ", ".join(missing_files)
        )

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    latest_snapshot = get_latest_complete_snapshot()
    if latest_snapshot and matches_snapshot_sources(latest_snapshot, sources):
        print(
            f"Source data is unchanged from {latest_snapshot.name}; "
            "skipping snapshot creation."
        )
        return

    snapshot_dir = unique_snapshot_path(captured_at)
    staging_dir = Path(tempfile.mkdtemp(
        prefix=".snapshot-staging-",
        dir=SNAPSHOT_DIR,
    ))

    try:
        for filename in FILES:
            shutil.copy2(sources[filename], staging_dir / filename)
        staging_dir.rename(snapshot_dir)
    except Exception:
        remove_staging_directory(staging_dir)
        raise

    for filename in FILES:
        print(f"Saved {filename}")
    print(f"\nSnapshot saved to: {snapshot_dir}")

if __name__ == "__main__":
    main()
