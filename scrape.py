import subprocess
import sys
from pathlib import Path

# Always run scripts from this project's directory.
PROJECT_DIR = Path(__file__).resolve().parent

# Keep collection and storage separate from optional analysis commands.
SCRIPTS = [
    "diagnostics.discover_machines",
    "scraping.scrape_scores",
    "scraping.scrape_overall",
    "validate",
    "data_management.save_snapshot",
    "data_management.import_snapshots",
    "data_management.verify_snapshot_import",
]


def main():
    print("Starting pinball data collection...\n")

    for script in SCRIPTS:
        print(f"\n{'=' * 50}")
        print(f"Running {script}")
        print("=" * 50)

        subprocess.run(
            [sys.executable, "-m", script],
            cwd=PROJECT_DIR,
            check=True,
        )

    print("\nData collection completed successfully!")


if __name__ == "__main__":
    main()
