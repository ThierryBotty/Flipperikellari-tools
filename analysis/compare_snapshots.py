import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from config import add_player_argument, resolve_player

DATABASE = Path(__file__).resolve().parents[1] / "flipperikellari.db"

def load_snapshot_machines(connection, snapshot_id):
    """Return machine IDs and names observed in a snapshot."""
    rows = connection.execute(
        """
        SELECT machine_id, name
        FROM machine_observations
        WHERE snapshot_id = ?
        """,
        (snapshot_id,)
    ).fetchall()

    return {
        str(machine_id): name
        for machine_id, name in rows
    }


def load_player_rankings_db(connection, snapshot_id, player_tag):
    """Load valid stored player ranks and calculate leaderboard percentiles."""
    rows = connection.execute(
        """
        SELECT
            sc.machine_id,
            mo.name,
            sc.rank,
            sc.score,
            (
                SELECT COUNT(*)
                FROM scores all_scores
                WHERE all_scores.snapshot_id = sc.snapshot_id
                  AND all_scores.machine_id = sc.machine_id
            ) AS total_players
        FROM scores sc
        JOIN machine_observations mo
            ON mo.snapshot_id = sc.snapshot_id
            AND mo.machine_id = sc.machine_id
        WHERE sc.snapshot_id = ?
          AND sc.tag = ?
        """,
        (snapshot_id, player_tag)
    ).fetchall()

    rankings = {}

    for machine_id, name, rank, score, total_players in rows:
        if (
            total_players < 1
            or rank < 1
            or rank > total_players
            or score < 0
        ):
            continue
        rankings[str(machine_id)] = {
            "machine": name,
            "rank": rank,
            "score": score,
            "players": total_players,
            "percentile": (
                (total_players - rank) / (total_players - 1) * 100
                if total_players > 1
                else 100
            )
        }

    return rankings


def load_historical_player_rankings_db(
    connection, player_tag, before_timestamp, machine_ids
):
    """Load each machine's latest valid player score strictly before a snapshot."""
    machine_ids = sorted(machine_ids)
    if not machine_ids:
        return {}

    placeholders = ", ".join("?" for _ in machine_ids)
    rows = connection.execute(
        f"""
        SELECT
            sc.machine_id,
            mo.name,
            sc.rank,
            sc.score,
            s.captured_at,
            s.snapshot_id,
            (
                SELECT COUNT(*)
                FROM scores all_scores
                WHERE all_scores.snapshot_id = sc.snapshot_id
                  AND all_scores.machine_id = sc.machine_id
            ) AS total_players
        FROM scores sc
        JOIN snapshots s ON s.snapshot_id = sc.snapshot_id
        JOIN machine_observations mo
            ON mo.snapshot_id = sc.snapshot_id
            AND mo.machine_id = sc.machine_id
        WHERE sc.tag = ?
          AND s.captured_at < ?
          AND sc.machine_id IN ({placeholders})
        ORDER BY sc.machine_id, s.captured_at DESC, s.snapshot_id DESC
        """,
        (player_tag, before_timestamp, *machine_ids),
    ).fetchall()

    rankings = {}
    for machine_id, name, rank, score, captured_at, snapshot_id, players in rows:
        machine_id = str(machine_id)
        if machine_id in rankings:
            continue
        if players < 1 or rank < 1 or rank > players or score < 0:
            continue
        rankings[machine_id] = {
            "machine": name,
            "rank": rank,
            "score": score,
            "players": players,
            "percentile": (
                (players - rank) / (players - 1) * 100 if players > 1 else 100
            ),
            "observed_at": captured_at,
            "snapshot_id": snapshot_id,
        }
    return rankings


def resolve_previous_rankings(
    connection,
    baseline_scores,
    comparison_machine_ids,
    player_tag,
    current_timestamp,
    baseline_timestamp,
    baseline_source="Daily baseline",
):
    """Prefer the selected baseline, then fill missing machines from earlier history."""
    previous = {
        machine_id: {
            **score,
            "baseline_source": baseline_source,
            "observed_at": baseline_timestamp,
        }
        for machine_id, score in baseline_scores.items()
        if machine_id in comparison_machine_ids
    }
    missing_machine_ids = set(comparison_machine_ids) - set(previous)
    historical = load_historical_player_rankings_db(
        connection, player_tag, current_timestamp, missing_machine_ids
    )
    for machine_id, score in historical.items():
        previous[machine_id] = {
            **score,
            "baseline_source": "Historical fallback",
        }
    return previous


def format_change(old, new):
    if old == new:
        return str(old)
    return f"{old} -> {new}"


def compare_rankings(
    old_scores,
    new_scores,
    comparison_machine_ids,
    new_active,
    include_offline=False
):
    comparable = []
    new_baselines = []
    missing_scores = []

    for machine_id in comparison_machine_ids:
        old = old_scores.get(machine_id)
        new = new_scores.get(machine_id)

        if old and new:
            rank_change = old["rank"] - new["rank"]

            comparable.append({
                "machine": new["machine"],
                "baseline_source": old.get(
                    "baseline_source", "Daily baseline"
                ),
                "baseline_observed_at": old.get("observed_at"),
                "old_rank": old["rank"],
                "new_rank": new["rank"],
                "rank_change": rank_change,
                "score_change": new["score"] - old["score"],
                "percentile_change": (
                    new["percentile"] - old["percentile"]
                ),
                "old_players": old["players"],
                "new_players": new["players"],
                "player_change": new["players"] - old["players"]
            })

        elif new and not old:
            new_baselines.append(new)

        elif old and not new:
            if machine_id not in new_active and include_offline:
                comparable.append({
                    "machine": old["machine"],
                    "baseline_source": old.get(
                        "baseline_source", "Daily baseline"
                    ),
                    "baseline_observed_at": old.get("observed_at"),
                    "old_rank": old["rank"],
                    "new_rank": None,
                    "rank_change": None,
                    "score_change": None,
                    "percentile_change": None,
                    "old_players": old["players"],
                    "new_players": None,
                    "player_change": None,
                    "offline": True
                })
            else:
                missing_scores.append(old["machine"])

    return comparable, new_baselines, missing_scores



def main():
    parser = argparse.ArgumentParser(
        description="Compare a player's performance between snapshots."
    )
    add_player_argument(parser)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include machines with historical scores, even if no longer active."
    )
    parser.add_argument(
        "--baseline-date",
        help="Use the latest snapshot on or before this date (YYYY-MM-DD)."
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

        if len(snapshots) < 2:
            print("At least two snapshots are needed.")
            return

        new_snapshot_id, new_date, new_folder = snapshots[-1]

        if args.baseline_date:
            baseline_snapshots = [
                snapshot for snapshot in snapshots
                if snapshot[1][:10] <= args.baseline_date
            ]

            if not baseline_snapshots:
                print(
                    f"No snapshot found on or before {args.baseline_date}."
                )
                return

            old_snapshot_id, old_date, old_folder = baseline_snapshots[-1]

            if old_snapshot_id == new_snapshot_id:
                print("Baseline and current snapshots are the same.")
                return
        else:
            old_snapshot_id, old_date, old_folder = snapshots[-2]

        print("Comparing snapshots:")
        print(f"Previous: {old_folder} ({old_date})")
        print(f"Current:  {new_folder} ({new_date})\n")
        baseline_label = (
            "Selected baseline" if args.baseline_date else "Daily baseline"
        )

        old_machines = load_snapshot_machines(
            connection, old_snapshot_id
        )
        new_machines = load_snapshot_machines(
            connection, new_snapshot_id
        )
        baseline_scores = load_player_rankings_db(
            connection, old_snapshot_id, player_tag
        )
        new_scores = load_player_rankings_db(
            connection, new_snapshot_id, player_tag
        )

        old_active = set(old_machines)
        new_active = set(new_machines)

        if args.all:
            comparison_machine_ids = set(baseline_scores) | set(new_scores)
        else:
            comparison_machine_ids = set(new_machines)
        old_scores = resolve_previous_rankings(
            connection,
            baseline_scores,
            comparison_machine_ids,
            player_tag,
            new_date,
            old_date,
            baseline_source=baseline_label,
        )

    # Classify machines by availability
    newly_active = new_active - old_active
    no_longer_listed = old_active - new_active
    active_in_both = old_active & new_active

    print("MACHINE AVAILABILITY")
    print("-" * 40)
    print(f"Active in both:       {len(active_in_both)}")
    print(f"Newly active:         {len(newly_active)}")
    print(f"No longer listed:    {len(no_longer_listed)}")

    if newly_active:
        print("\nNewly active machines:")
        for machine_id in sorted(newly_active, key=int):
            print(f"  {new_machines[machine_id]}")

    if no_longer_listed:
        print("\nNo longer listed:")
        for machine_id in sorted(no_longer_listed, key=int):
            print(f"  {old_machines[machine_id]}")

    if args.all:
        print("\nComparison mode: ALL MACHINES IN SELECTED SNAPSHOTS")
    else:
        print("\nComparison mode: CURRENTLY ACTIVE MACHINES")
    print(
        f"Comparison source: unmarked rows use {baseline_label}; "
        "* marks a historical fallback."
    )

    # Compare personal performance using the latest historical baseline
    comparable, new_baselines, missing_scores = compare_rankings(
        old_scores,
        new_scores,
        comparison_machine_ids,
        new_active,
        include_offline=args.all
    )

    comparable.sort(
        key=lambda x: (
            x["rank_change"] is None,
            -(x["rank_change"] or 0)
        )
    )

    print(f"\n{player_tag.upper()} PERFORMANCE COMPARISON")
    print("-" * 97)

    print(
        f'{"Machine":<25} '
        f'{"Rank":>11} '
        f'{"Change":>7} '
        f'{"Players":>11} '
        f'{"Change":>7} '
        f'{"Score change":>15} '
        f'{"Percentile":>14}'
    )
    print("-" * 97)

    improved = 0
    declined = 0
    unchanged = 0

    for result in comparable:
        marker = "*" if result["baseline_source"] == "Historical fallback" else ""
        if result.get("offline"):
            print(
                f'{(result["machine"] + marker):<25} '
                f'{result["old_rank"]:>5} -> OFFLINE'
            )
            continue

        change = result["rank_change"]
        
        if change > 0:
            improved += 1
        elif change < 0:
            declined += 1
        else:
            unchanged += 1

        print(
            f'{(result["machine"] + marker):<25} '
            f'{format_change(result["old_rank"], result["new_rank"]):>11} '
            f'{result["rank_change"]:>7} '
            f'{format_change(result["old_players"], result["new_players"]):>11} '
            f'{result["player_change"]:>7} '
            f'{result["score_change"]:>15,} '
            f'{result["percentile_change"]:>11.1f} pp'
        )

    print("\nPERFORMANCE SUMMARY")
    print("-" * 40)
    print(
        f"Comparable machines: "
        f"{sum(1 for result in comparable if not result.get('offline'))}"
    )
    print(
        f"Offline machines:    "
        f"{sum(1 for result in comparable if result.get('offline'))}"
    )
    print(f"Improved rank:        {improved}")
    print(f"Declined rank:        {declined}")
    print(f"Unchanged rank:       {unchanged}")
    print(
        f"{baseline_label} comparisons: "
        f'{sum(1 for result in comparable if result["baseline_source"] == baseline_label)}'
    )
    print(
        "Historical fallback comparisons: "
        f'{sum(1 for result in comparable if result["baseline_source"] == "Historical fallback")}'
    )
    print(f"No historical record: {len(new_baselines)}")

    historical_fallbacks = [
        result for result in comparable
        if result["baseline_source"] == "Historical fallback"
    ]
    if historical_fallbacks:
        print("\nHISTORICAL FALLBACK OBSERVATIONS")
        for result in historical_fallbacks:
            print(
                f'  * {result["machine"]}: observed in snapshot '
                f'{result["baseline_observed_at"]}'
            )

    if new_baselines:
        print("\nNO HISTORICAL RECORD")
        print("Current personal scores with no valid earlier observation:")

        for result in sorted(new_baselines, key=lambda x: x["machine"]):
            print(
                f'  {result["machine"]:<25} '
                f'Rank: {result["rank"]:>4} '
                f'Score: {result["score"]:>15,} '
                f'Players: {result["players"]:>4}'
            )

    if missing_scores:
        print("\nNO CURRENT PERSONAL SCORE")
        print("Previously recorded scores missing from newer snapshot:")
        for name in sorted(missing_scores):
            print(f"  {name}")


if __name__ == "__main__":
    main()
