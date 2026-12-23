import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from analysis.analyze_progress import select_snapshots
from config import add_player_argument, resolve_player


DATABASE = Path(__file__).resolve().parents[1] / "flipperikellari.db"


def load_overall_history(connection, snapshots, player_tag):
    """Load official rank and points for a player in every snapshot."""
    history = []
    for snapshot in snapshots:
        snapshot_id, captured_at, source_folder = snapshot
        ranking = connection.execute(
            """
            SELECT rank, points
            FROM overall_rankings
            WHERE snapshot_id = ? AND tag = ?
            """,
            (snapshot_id, player_tag),
        ).fetchone()

        history.append({
            "snapshot": snapshot,
            "captured_at": captured_at,
            "source_folder": source_folder,
            "rank": ranking[0] if ranking else None,
            "points": ranking[1] if ranking else None,
        })

    return history


def compare_endpoints(history):
    """Compare official rank and points when both endpoint rows exist."""
    if len(history) < 2:
        return None

    first = history[0]
    latest = history[-1]
    if first["rank"] is None or latest["rank"] is None:
        return {
            "first": first,
            "latest": latest,
            "rank_change": None,
            "points_change": None,
        }

    return {
        "first": first,
        "latest": latest,
        # A negative numeric rank change means the official position improved.
        "rank_change": latest["rank"] - first["rank"],
        "points_change": latest["points"] - first["points"],
    }


def print_history(history, player_tag):
    print(f"\nOFFICIAL OVERALL RANKING HISTORY: {player_tag.upper()}")
    print("=" * 78)
    print(f'{"Date":<20} {"Official rank":>16} {"Official points":>19}  Status')
    print("-" * 78)

    for item in history:
        if item["rank"] is None:
            rank_text = points_text = "-"
            status = "Not listed"
        else:
            rank_text = str(item["rank"])
            points_text = f'{item["points"]:,}'
            status = "Recorded"

        print(
            f'{item["captured_at"]:<20} '
            f'{rank_text:>16} {points_text:>19}  {status}'
        )

    comparison = compare_endpoints(history)
    if comparison is None:
        print("\nAt least two selected snapshots are needed for endpoint changes.")
        return

    print("\nFIRST-TO-LATEST CHANGE")
    print("-" * 40)
    first = comparison["first"]
    latest = comparison["latest"]
    if comparison["rank_change"] is None:
        missing = []
        if first["rank"] is None:
            missing.append("first")
        if latest["rank"] is None:
            missing.append("latest")
        print(
            "Unavailable: player not listed in "
            f'{" and ".join(missing)} endpoint snapshot.'
        )
        return

    rank_change = comparison["rank_change"]
    print(
        f'Official rank: {first["rank"]} -> {latest["rank"]} '
        f'({rank_change:+,} positions; '
        f'{"improved" if rank_change < 0 else "declined" if rank_change > 0 else "unchanged"})'
    )
    print(
        f'Official points: {first["points"]:,} -> {latest["points"]:,} '
        f'({comparison["points_change"]:+,} points)'
    )


def main():
    parser = argparse.ArgumentParser(
        description="Analyze a player's official overall ranking history."
    )
    add_player_argument(parser)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include every snapshot, including multiple snapshots per day.",
    )
    args = parser.parse_args()
    player_tag = resolve_player(args)

    with closing(sqlite3.connect(DATABASE)) as connection:
        snapshots = connection.execute(
            """
            SELECT snapshot_id, captured_at, source_folder
            FROM snapshots
            ORDER BY captured_at
            """
        ).fetchall()
        snapshots = select_snapshots(snapshots, args.all)
        history = load_overall_history(connection, snapshots, player_tag)

    if not history:
        print("No snapshots found in the database.")
        return

    print_history(history, player_tag)


if __name__ == "__main__":
    main()
