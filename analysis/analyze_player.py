"""Show a player's personal best leaderboard entry for every known machine."""

import argparse
import sqlite3
from contextlib import closing
from datetime import datetime
from functools import cmp_to_key
from pathlib import Path

from analysis.analyze_progress import calculate_percentile
from config import add_player_argument, resolve_player


DATABASE = Path(__file__).resolve().parents[1] / "flipperikellari.db"
SORT_FIELDS = ("percentile", "score", "observed", "rank", "players")
SORT_ALIASES = {"snapshot": "observed"}
DEFAULT_ORDER = {
    "percentile": "desc",
    "score": "desc",
    "observed": "desc",
    "rank": "asc",
    "players": "desc",
}


def open_read_only_connection(database_path):
    database_uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(database_uri, uri=True)


def load_personal_bests(connection, player_tag):
    """Load each machine's best score and standings from its observation."""
    rows = connection.execute(
        """
        WITH latest_snapshot AS (
            SELECT snapshot_id
            FROM snapshots
            ORDER BY captured_at DESC, snapshot_id DESC
            LIMIT 1
        ), latest_observations AS (
            SELECT
                mo.machine_id,
                mo.name,
                ROW_NUMBER() OVER (
                    PARTITION BY mo.machine_id
                    ORDER BY s.captured_at DESC, s.snapshot_id DESC
                ) AS observation_order
            FROM machine_observations mo
            JOIN snapshots s ON s.snapshot_id = mo.snapshot_id
        ), personal_best_scores AS (
            SELECT machine_id, MAX(score) AS score
            FROM scores
            WHERE tag = ?
            GROUP BY machine_id
        ), best_observations AS (
            SELECT
                sc.machine_id,
                sc.rank,
                sc.score,
                s.captured_at,
                (
                    SELECT COUNT(*)
                    FROM scores population
                    WHERE population.snapshot_id = sc.snapshot_id
                      AND population.machine_id = sc.machine_id
                ) AS players,
                ROW_NUMBER() OVER (
                    PARTITION BY sc.machine_id
                    ORDER BY s.captured_at ASC, s.snapshot_id ASC
                ) AS observation_order
            FROM scores sc
            JOIN personal_best_scores pb
              ON pb.machine_id = sc.machine_id
             AND pb.score = sc.score
            JOIN snapshots s ON s.snapshot_id = sc.snapshot_id
            WHERE sc.tag = ?
        )
        SELECT
            m.machine_id,
            COALESCE(lo.name, 'Machine ' || CAST(m.machine_id AS TEXT)),
            EXISTS (
                SELECT 1
                FROM latest_snapshot ls
                JOIN machine_observations current_mo
                  ON current_mo.snapshot_id = ls.snapshot_id
                 AND current_mo.machine_id = m.machine_id
            ) AS available,
            best.rank,
            best.players,
            best.score,
            best.captured_at
        FROM machines m
        LEFT JOIN latest_observations lo
          ON lo.machine_id = m.machine_id
         AND lo.observation_order = 1
        LEFT JOIN best_observations best
          ON best.machine_id = m.machine_id
         AND best.observation_order = 1
        ORDER BY m.machine_id
        """,
        (player_tag, player_tag),
    ).fetchall()

    results = []
    for machine_id, name, available, rank, players, score, captured_at in rows:
        percentile = None
        if rank is not None and players and 1 <= rank <= players:
            percentile = calculate_percentile(rank, players)

        results.append({
            "machine_id": machine_id,
            "machine": name,
            "available": bool(available),
            "rank": rank,
            "players": players,
            "score": score,
            "percentile": percentile,
            "snapshot": captured_at,
        })

    return results


def parse_sort_fields(sort_fields):
    requested = [field.strip() for field in sort_fields.split(",")]
    if not requested or any(not field for field in requested):
        raise ValueError("Sort fields must be comma-separated field names")

    canonical = []
    for field in requested:
        field = SORT_ALIASES.get(field, field)
        if field not in SORT_FIELDS:
            supported = ", ".join((*SORT_FIELDS, *SORT_ALIASES))
            raise ValueError(
                f"Unsupported sort field '{field}'. Choose from: {supported}"
            )
        if field in canonical:
            raise ValueError(f"Sort field '{field}' was specified more than once")
        canonical.append(field)
    return tuple(canonical)


def sort_personal_bests(results, sort_field="percentile", order=None):
    if isinstance(sort_field, str):
        sort_fields = parse_sort_fields(sort_field)
    else:
        sort_fields = parse_sort_fields(",".join(sort_field))
    if order is None:
        order = DEFAULT_ORDER[sort_fields[0]]
    descending = order == "desc"

    def compare(left, right):
        for field in sort_fields:
            result_field = "snapshot" if field == "observed" else field
            left_value = left[result_field]
            right_value = right[result_field]
            if left_value is None or right_value is None:
                if left_value is None and right_value is not None:
                    return 1
                if right_value is None and left_value is not None:
                    return -1
                continue
            if left_value != right_value:
                result = -1 if left_value < right_value else 1
                return -result if descending else result
        return (left["machine_id"] > right["machine_id"]) - (
            left["machine_id"] < right["machine_id"]
        )

    return sorted(results, key=cmp_to_key(compare))


def format_observed_date(timestamp):
    return datetime.fromisoformat(timestamp).strftime("%d %b %Y")


def print_report(results, player_tag, sort_field, order, detailed=False):
    print(f"\nPLAYER PERFORMANCE: {player_tag}")
    if detailed:
        print(
            "Observed is the earliest snapshot containing the personal best, "
            "not its achievement date."
        )
    print(f"Sorted by {sort_field} ({order}).")

    if detailed:
        print(
            f'{"ID":>5} {"Machine":<28} {"Available":>9} '
            f'{"Rank":>5} {"Players":>7} {"Score":>15} '
            f'{"Percentile":>11}   {"Observed":<11}'
        )
        print("-" * 103)
    else:
        print(
            f'{"ID":>5} {"Machine":<28} {"Rank":>5} '
            f'{"Players":>7} {"Score":>15} {"Percentile":>11}'
        )
        print("-" * 83)

    for item in results:
        if item["score"] is None:
            rank = players = score = percentile = observed = "-"
        else:
            rank = str(item["rank"])
            players = str(item["players"])
            score = f'{item["score"]:,}'
            percentile = (
                "-" if item["percentile"] is None
                else f'{item["percentile"]:.1f}%'
            )
            observed = (
                format_observed_date(item["snapshot"])
                if detailed else "-"
            )

        if detailed:
            print(
                f'{item["machine_id"]:>5} {item["machine"][:28]:<28} '
                f'{"" if item["available"] else "No":>9} '
                f'{rank:>5} {players:>7} {score:>15} '
                f'{percentile:>11}   {observed:<11}'
            )
        else:
            print(
                f'{item["machine_id"]:>5} {item["machine"][:28]:<28} '
                f'{rank:>5} {players:>7} {score:>15} {percentile:>11}'
            )


def main():
    parser = argparse.ArgumentParser(
        description="Show a player's all-machine personal-best performance."
    )
    add_player_argument(parser)
    parser.add_argument(
        "--sort",
        default="percentile",
        help=(
            "Comma-separated sort fields, primary first: percentile, score, "
            "observed (snapshot alias), rank, players"
        ),
        metavar="FIELD[,FIELD...]",
    )
    parser.add_argument(
        "--order",
        choices=("asc", "desc"),
        help="Sort direction (defaults to the natural direction for the selected field)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Include current availability and earliest personal-best observation date",
    )
    args = parser.parse_args()
    player_tag = resolve_player(args)
    try:
        sort_fields = parse_sort_fields(args.sort)
    except ValueError as error:
        parser.error(str(error))
    order = args.order or DEFAULT_ORDER[sort_fields[0]]

    with closing(open_read_only_connection(DATABASE)) as connection:
        results = load_personal_bests(connection, player_tag)

    results = sort_personal_bests(results, sort_fields, order)
    sort_label = ",".join(sort_fields)
    print_report(results, player_tag, sort_label, order, detailed=args.all)


if __name__ == "__main__":
    main()
