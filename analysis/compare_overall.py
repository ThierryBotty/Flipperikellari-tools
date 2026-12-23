import argparse
import csv
from pathlib import Path
from config import add_player_argument, resolve_player


PROJECT_DIR = Path(__file__).resolve().parents[1]
SNAPSHOTS_DIR = PROJECT_DIR / "snapshots"
OUTPUT_FILE = PROJECT_DIR / "overall_comparison.csv"

TOP_MOVERS = 10


def get_snapshots():
    """Return snapshot folders containing an overall.csv, oldest first."""
    snapshots = [
        folder
        for folder in SNAPSHOTS_DIR.iterdir()
        if folder.is_dir() and (folder / "overall.csv").exists()
    ]

    return sorted(snapshots, key=lambda folder: folder.name)


def resolve_snapshot(name):
    """Resolve a snapshot name or path."""
    path = Path(name)

    if not path.is_absolute():
        path = SNAPSHOTS_DIR / path

    if not (path / "overall.csv").exists():
        raise FileNotFoundError(
            f"Could not find overall.csv in snapshot: {path}"
        )

    return path


def load_overall(snapshot):
    """Load the overall leaderboard, indexed by player tag."""
    players = {}

    with open(snapshot / "overall.csv", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        required_columns = {"rank", "tag", "points"}
        if not required_columns.issubset(reader.fieldnames or []):
            raise ValueError(
                f"{snapshot.name}/overall.csv must contain "
                f"the columns: rank, tag, points"
            )

        for row in reader:
            tag = row["tag"].strip()

            if not tag:
                continue

            if tag in players:
                raise ValueError(
                    f"Duplicate player tag '{tag}' in {snapshot.name}"
                )

            players[tag] = {
                "rank": int(row["rank"].strip()),
                "points": int(row["points"].replace(",", "").strip())
            }

    return players


def format_number(value):
    return f"{value:,}"


def format_rank(old_rank, new_rank):
    if old_rank is None:
        return f"NEW -> {new_rank}"

    if new_rank is None:
        return f"{old_rank} -> LEFT"

    if old_rank == new_rank:
        return str(new_rank)

    return f"{old_rank} -> {new_rank}"


def compare_players(old_players, new_players):
    """Create a comparison record for every player in either snapshot."""
    all_tags = set(old_players) | set(new_players)
    results = []

    for tag in all_tags:
        old = old_players.get(tag)
        new = new_players.get(tag)

        if old and new:
            status = "PRESENT"
            rank_change = old["rank"] - new["rank"]
            points_change = new["points"] - old["points"]
        elif new:
            status = "NEW"
            rank_change = None
            points_change = None
        else:
            status = "DEPARTED"
            rank_change = None
            points_change = None

        results.append({
            "tag": tag,
            "status": status,
            "old_rank": old["rank"] if old else None,
            "new_rank": new["rank"] if new else None,
            "rank_change": rank_change,
            "old_points": old["points"] if old else None,
            "new_points": new["points"] if new else None,
            "points_change": points_change
        })

    return results


def save_comparison(results):
    """Save the full comparison to CSV."""
    fieldnames = [
        "tag",
        "status",
        "old_rank",
        "new_rank",
        "rank_change",
        "old_points",
        "new_points",
        "points_change"
    ]

    # Sort by current rank, with departed players at the end.
    sorted_results = sorted(
        results,
        key=lambda row: (
            row["new_rank"] is None,
            row["new_rank"] if row["new_rank"] is not None else float("inf")
        )
    )

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(sorted_results)

    print(f"\nFull comparison saved to: {OUTPUT_FILE.name}")


def print_movers(results, direction):
    """Print the biggest rank climbers or falls."""
    present = [
        row for row in results
        if row["status"] == "PRESENT"
    ]

    if direction == "climbers":
        movers = sorted(
            present,
            key=lambda row: (
                row["rank_change"],
                row["points_change"]
            ),
            reverse=True
        )
        movers = [row for row in movers if row["rank_change"] > 0]
        title = "BIGGEST CLIMBERS"

    else:
        movers = sorted(
            present,
            key=lambda row: (
                row["rank_change"],
                row["points_change"]
            )
        )
        movers = [row for row in movers if row["rank_change"] < 0]
        title = "BIGGEST FALLS"

    if not movers:
        return

    print(f"\n{title}")
    print("-" * 65)
    print(f"{'Player':<15} {'Rank':>15} {'Rank change':>13} {'Points change':>18}")
    print("-" * 65)

    for row in movers[:TOP_MOVERS]:
        points = (
            f"{row['points_change']:+,}"
            if row["points_change"] != 0
            else ""
        )

        print(
            f"{row['tag']:<15} "
            f"{format_rank(row['old_rank'], row['new_rank']):>15} "
            f"{row['rank_change']:>+13,} "
            f"{points:>18}"
        )

def print_player_summary(results, player_tag):
    """Print the user's personal overall leaderboard development."""
    print(f"\n{player_tag} OVERALL LEADERBOARD")
    print("-" * 40)

    row = next(
        (row for row in results if row["tag"] == player_tag),
        None
    )

    if row is None:
        print(f"{player_tag} was not found in either snapshot.")
    elif row["status"] == "NEW":
        print(f"New entry at rank {row['new_rank']}")
        print(f"Current points: {format_number(row['new_points'])}")
    elif row["status"] == "DEPARTED":
        print(f"No longer listed. Previous rank: {row['old_rank']}")
    else:
        print(f"Rank:   {format_rank(row['old_rank'], row['new_rank'])}")
        print(f"Change: {row['rank_change']:+,} positions")

        if row["points_change"] != 0:
            print(
                f"Points: {format_number(row['old_points'])} -> "
                f"{format_number(row['new_points'])}"
            )
            print(f"Change: {row['points_change']:+,} points")


def print_entries_and_departures(results):
    new_entries = sorted(
        [row for row in results if row["status"] == "NEW"],
        key=lambda row: row["new_rank"]
    )

    departures = sorted(
        [row for row in results if row["status"] == "DEPARTED"],
        key=lambda row: row["old_rank"]
    )

    if new_entries:
        print("\nNEW ENTRIES")
        print("-" * 40)

        for row in new_entries:
            print(f"{row['tag']:<15} Rank {row['new_rank']}")

    if departures:
        print("\nDEPARTURES")
        print("-" * 40)

        for row in departures:
            print(f"{row['tag']:<15} Previous rank {row['old_rank']}")

def main():
    parser = argparse.ArgumentParser(
        description="Compare two Flipperikellari overall leaderboard snapshots."
    )
    add_player_argument(parser)
    parser.add_argument("older", nargs="?", help="Older snapshot folder name (optional)")
    parser.add_argument("newer", nargs="?", help="Newer snapshot folder name (optional)")

    args = parser.parse_args()
    player_tag = resolve_player(args)

    if bool(args.older) != bool(args.newer):
        parser.error("Provide either both snapshot names or neither.")

    if args.older and args.newer:
        old_snapshot = resolve_snapshot(args.older)
        new_snapshot = resolve_snapshot(args.newer)
    else:
        snapshots = get_snapshots()

        if len(snapshots) < 2:
            raise RuntimeError(
                "At least two snapshots containing overall.csv are required."
            )

        old_snapshot, new_snapshot = snapshots[-2:]

    print("\nOVERALL LEADERBOARD COMPARISON")
    print("=" * 65)
    print(f"Older snapshot: {old_snapshot.name}")
    print(f"Newer snapshot: {new_snapshot.name}")

    old_players = load_overall(old_snapshot)
    new_players = load_overall(new_snapshot)

    results = compare_players(old_players, new_players)

    present = [row for row in results if row["status"] == "PRESENT"]
    new_entries = [row for row in results if row["status"] == "NEW"]
    departures = [row for row in results if row["status"] == "DEPARTED"]

    print("\nLEADERBOARD SUMMARY")
    print("-" * 40)
    print(f"Previous players: {len(old_players)}")
    print(f"Current players:  {len(new_players)}")

    player_change = len(new_players) - len(old_players)

    if player_change != 0:
        print(f"Player count change: {player_change:+,}")

    if new_entries:
        print(f"New entries:      {len(new_entries)}")

    if departures:
        print(f"Departures:       {len(departures)}")

    print_movers(results, "climbers")
    print_movers(results, "falls")
    print_entries_and_departures(results)
    print_player_summary(results, player_tag)

    save_comparison(results)


if __name__ == "__main__":
    main()