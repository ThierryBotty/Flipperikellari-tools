
import argparse
import math
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import mean, median

from config import add_player_argument, resolve_player


DATABASE = Path(__file__).resolve().parents[1] / "flipperikellari.db"


def calculate_percentile(rank, total_players):
    return (
        (total_players - rank) / (total_players - 1) * 100
        if total_players > 1
        else 100
    )


def select_snapshots(snapshots, include_all=False):
    if include_all:
        return list(snapshots)

    latest_by_day = {}
    for snapshot in snapshots:
        latest_by_day[snapshot[1][:10]] = snapshot

    return list(latest_by_day.values())


def load_snapshot_progress(connection, snapshot_id, player_tag):
    """Calculate a player's performance metrics for one snapshot."""
    rows = connection.execute(
        """
        SELECT
            sc.rank,
            (
                SELECT COUNT(*)
                FROM scores all_scores
                WHERE all_scores.snapshot_id = sc.snapshot_id
                  AND all_scores.machine_id = sc.machine_id
            ) AS total_players
        FROM scores sc
        WHERE sc.snapshot_id = ?
          AND sc.tag = ?
        """,
        (snapshot_id, player_tag)
    ).fetchall()

    percentiles = []

    for rank, total_players in rows:
        percentiles.append(calculate_percentile(rank, total_players))

    if not percentiles:
        return None

    return {
        "machines": len(percentiles),
        "average": mean(percentiles),
        "median": median(percentiles),
        "top_10": sum(p >= 90 for p in percentiles),
        "top_25": sum(p >= 75 for p in percentiles),
        "top_50": sum(p >= 50 for p in percentiles),
    }


def load_player_machine_percentiles(connection, snapshot_id, player_tag):
    rows = connection.execute(
        """
        SELECT
            sc.machine_id,
            mo.name,
            sc.rank,
            (
                SELECT COUNT(*)
                FROM scores all_scores
                WHERE all_scores.snapshot_id = sc.snapshot_id
                  AND all_scores.machine_id = sc.machine_id
            ) AS total_players
        FROM scores sc
        LEFT JOIN machine_observations mo
            ON mo.snapshot_id = sc.snapshot_id
            AND mo.machine_id = sc.machine_id
        WHERE sc.snapshot_id = ?
          AND sc.tag = ?
        """,
        (snapshot_id, player_tag),
    ).fetchall()

    return {
        machine_id: {
            "machine": name or f"Machine {machine_id}",
            "rank": rank,
            "percentile": calculate_percentile(rank, total_players),
        }
        for machine_id, name, rank, total_players in rows
    }


def compare_fixed_cohort(connection, snapshots, player_tag):
    if len(snapshots) < 2:
        return None

    first_snapshot = snapshots[0]
    latest_snapshot = snapshots[-1]
    first_scores = load_player_machine_percentiles(
        connection, first_snapshot[0], player_tag
    )
    latest_scores = load_player_machine_percentiles(
        connection, latest_snapshot[0], player_tag
    )
    cohort_ids = sorted(set(first_scores) & set(latest_scores))

    machines = []
    for machine_id in cohort_ids:
        first_percentile = first_scores[machine_id]["percentile"]
        latest_percentile = latest_scores[machine_id]["percentile"]
        machines.append({
            "machine_id": machine_id,
            "machine": latest_scores[machine_id]["machine"],
            "first_percentile": first_percentile,
            "latest_percentile": latest_percentile,
            "change": latest_percentile - first_percentile,
        })

    changes = [machine["change"] for machine in machines]
    improved = sum(
        change > 0 and not math.isclose(change, 0, abs_tol=1e-9)
        for change in changes
    )
    declined = sum(
        change < 0 and not math.isclose(change, 0, abs_tol=1e-9)
        for change in changes
    )
    unchanged = len(changes) - improved - declined

    missing_intermediate = []
    for snapshot_id, captured_at, source_folder in snapshots[1:-1]:
        observed_ids = set(
            load_player_machine_percentiles(
                connection, snapshot_id, player_tag
            )
        )
        for machine_id in sorted(set(cohort_ids) - observed_ids):
            missing_intermediate.append({
                "machine_id": machine_id,
                "machine": latest_scores[machine_id]["machine"],
                "captured_at": captured_at,
                "source_folder": source_folder,
            })

    return {
        "first_snapshot": first_snapshot,
        "latest_snapshot": latest_snapshot,
        "machines": machines,
        "cohort_size": len(machines),
        "average_change": mean(changes) if changes else None,
        "median_change": median(changes) if changes else None,
        "improved": improved,
        "declined": declined,
        "unchanged": unchanged,
        "intermediate_snapshot_count": max(0, len(snapshots) - 2),
        "missing_intermediate": missing_intermediate,
    }


def print_fixed_cohort_progress(progress):
    print("\nFIXED-COHORT PERFORMANCE")
    print("=" * 90)

    if progress is None:
        print("At least two selected snapshots are needed for this comparison.")
        return

    first_snapshot = progress["first_snapshot"]
    latest_snapshot = progress["latest_snapshot"]
    print(
        f'Period: {first_snapshot[2]} -> {latest_snapshot[2]}'
    )
    print(f'Cohort machines: {progress["cohort_size"]}')

    if progress["machines"]:
        print(
            f'{"ID":>7} '
            f'{"Machine":<28} '
            f'{"First":>10} '
            f'{"Latest":>10} '
            f'{"Change":>12}'
        )
        print("-" * 74)
        for machine in progress["machines"]:
            print(
                f'{machine["machine_id"]:>7} '
                f'{machine["machine"]:<28} '
                f'{machine["first_percentile"]:>9.1f}% '
                f'{machine["latest_percentile"]:>9.1f}% '
                f'{machine["change"]:>+10.1f} pp'
            )
        print(
            f'Average percentile change: '
            f'{progress["average_change"]:+.1f} pp'
        )
        print(
            f'Median percentile change:  '
            f'{progress["median_change"]:+.1f} pp'
        )
    else:
        print("No machines have a player score in both endpoint snapshots.")

    print(
        f'Improved: {progress["improved"]} | '
        f'Declined: {progress["declined"]} | '
        f'Unchanged: {progress["unchanged"]}'
    )

    if progress["intermediate_snapshot_count"] == 0:
        print("No intermediate snapshots in the selected period.")
    elif progress["cohort_size"] == 0:
        print("No fixed-cohort machines to check in intermediate snapshots.")
    elif progress["missing_intermediate"]:
        print("Missing intermediate player-score observations:")
        for missing in progress["missing_intermediate"]:
            print(
                f'  {missing["source_folder"]}: '
                f'{missing["machine"]} (ID {missing["machine_id"]})'
            )
    else:
        print("All cohort machines have scores in intermediate snapshots.")


def main():
    parser = argparse.ArgumentParser(
        description="Analyze a player's performance over time."
    )
    add_player_argument(parser)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include every snapshot, including multiple snapshots per day."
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

        if not snapshots:
            print("No snapshots found in the database.")
            return

        snapshots = select_snapshots(snapshots, args.all)
        results = []

        for snapshot_id, captured_at, source_folder in snapshots:
            progress = load_snapshot_progress(
                connection, snapshot_id, player_tag
            )

            if progress is not None:
                results.append({
                    "date": captured_at,
                    "machines": progress["machines"],
                    "average": progress["average"],
                    "median": progress["median"],
                    "top_10": progress["top_10"],
                    "top_25": progress["top_25"],
                    "top_50": progress["top_50"],
                })

        fixed_cohort_progress = compare_fixed_cohort(
            connection, snapshots, player_tag
        )

    print(f"\nLONGITUDINAL PERFORMANCE: {player_tag.upper()}")
    print("=" * 90)

    print(
        f'{"Date":<20} '
        f'{"Machines":>9} '
        f'{"Average":>10} '
        f'{"Median":>10} '
        f'{"Top 10%":>9} '
        f'{"Top 25%":>9} '
        f'{"Top 50%":>9}'
    )
    print("-" * 90)

    for result in results:
        print(
            f'{result["date"]:<20} '
            f'{result["machines"]:>9} '
            f'{result["average"]:>9.1f}% '
            f'{result["median"]:>9.1f}% '
            f'{result["top_10"]:>9} '
            f'{result["top_25"]:>9} '
            f'{result["top_50"]:>9}'
        )

    if len(results) >= 2:
        first = results[0]
        latest = results[-1]

        print("\nOVERALL CHANGE")
        print("-" * 40)
        print(
            f'Average percentile: '
            f'{first["average"]:.1f}% -> {latest["average"]:.1f}% '
            f'({latest["average"] - first["average"]:+.1f} pp)'
        )
        print(
            f'Median percentile:  '
            f'{first["median"]:.1f}% -> {latest["median"]:.1f}% '
            f'({latest["median"] - first["median"]:+.1f} pp)'
        )
        print(
            f'Machines scored:    '
            f'{first["machines"]} -> {latest["machines"]}'
        )

    print_fixed_cohort_progress(fixed_cohort_progress)


if __name__ == "__main__":
    main()
