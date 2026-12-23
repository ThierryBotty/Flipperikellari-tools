
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from analysis.analyze_progress import calculate_percentile, select_snapshots
from config import add_player_argument, resolve_player

DATABASE = Path(__file__).resolve().parents[1] / "flipperikellari.db"


def find_machine(connection, machine_identifier):
    """Resolve a machine by numeric ID or an unambiguous observed name."""
    machine_identifier = str(machine_identifier).strip()

    if machine_identifier.isdecimal():
        machine_id = int(machine_identifier)
        exists = connection.execute(
            "SELECT 1 FROM machine_observations WHERE machine_id = ? LIMIT 1",
            (machine_id,),
        ).fetchone()
        if exists:
            machine_name = connection.execute(
                """
                SELECT mo.name
                FROM machine_observations mo
                JOIN snapshots s ON s.snapshot_id = mo.snapshot_id
                WHERE mo.machine_id = ?
                ORDER BY s.captured_at DESC, s.snapshot_id DESC
                LIMIT 1
                """,
                (machine_id,),
            ).fetchone()[0]
            return machine_id, machine_name

    machine_ids = [
        row[0]
        for row in connection.execute(
            """
            SELECT DISTINCT machine_id
            FROM machine_observations
            WHERE UPPER(TRIM(name)) = UPPER(TRIM(?))
            ORDER BY machine_id
            """,
            (machine_identifier,),
        ).fetchall()
    ]

    if not machine_ids:
        raise ValueError(f"Machine not found: {machine_identifier}")

    if len(machine_ids) > 1:
        ids = ", ".join(str(machine_id) for machine_id in machine_ids)
        raise ValueError(
            f"Machine name '{machine_identifier}' is ambiguous; "
            f"select a machine ID with --machine (matching IDs: {ids})."
        )

    machine_id = machine_ids[0]
    machine_name = connection.execute(
        """
        SELECT mo.name
        FROM machine_observations mo
        JOIN snapshots s ON s.snapshot_id = mo.snapshot_id
        WHERE mo.machine_id = ?
        ORDER BY s.captured_at DESC, s.snapshot_id DESC
        LIMIT 1
        """,
        (machine_id,),
    ).fetchone()[0]
    return machine_id, machine_name


def load_history(connection, machine_id, player_tag, snapshots=None):
    """Load machine availability and player results for selected snapshots."""
    snapshot_filter = ""
    parameters = [machine_id, machine_id, machine_id, player_tag]
    if snapshots is not None:
        snapshot_ids = [snapshot[0] for snapshot in snapshots]
        if not snapshot_ids:
            return []
        placeholders = ", ".join("?" for _ in snapshot_ids)
        snapshot_filter = f"WHERE s.snapshot_id IN ({placeholders})"
        parameters.extend(snapshot_ids)

    rows = connection.execute(
        f"""
        SELECT
            s.captured_at,
            mo.name,
            sc.rank,
            sc.score,
            (
                SELECT COUNT(*)
                FROM scores all_scores
                WHERE all_scores.snapshot_id = s.snapshot_id
                  AND all_scores.machine_id = ?
            ) AS total_players

        FROM snapshots s

        LEFT JOIN machine_observations mo
            ON mo.snapshot_id = s.snapshot_id
            AND mo.machine_id = ?

        LEFT JOIN scores sc
            ON sc.snapshot_id = s.snapshot_id
            AND sc.machine_id = ?
            AND sc.tag = ?

        {snapshot_filter}
        ORDER BY s.captured_at, s.snapshot_id
        """,
        parameters,
    ).fetchall()

    return [
        (*row, calculate_percentile(row[2], row[4]) if row[2] is not None else None)
        for row in rows
    ]


def main():
    parser = argparse.ArgumentParser(
        description="Analyse historical player performance on a machine."
    )

    add_player_argument(parser)

    parser.add_argument(
        "--machine",
        required=True,
        help="Machine name or ID to analyse; names must identify one machine",
    )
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
            ORDER BY captured_at, snapshot_id
            """
        ).fetchall()
        snapshots = select_snapshots(snapshots, args.all)

        machine_id, machine_name = find_machine(
            connection, args.machine
        )

        history = load_history(
            connection, machine_id, player_tag, snapshots
        )

    available = 0
    recorded = 0
    personal_best_rank = None
    personal_best_score = None

    print(f"\nHISTORICAL PERFORMANCE: {machine_name}")
    print(f"Player: {player_tag}")
    print(f"Machine ID: {machine_id}")
    print("-" * 85)

    print(
        f'{"Date":<20} '
        f'{"Status":<20} '
        f'{"Rank":>8} '
        f'{"Players":>9} '
        f'{"Score":>20} '
        f'{"Percentile":>12}'
    )
    print("-" * 100)

    for captured_at, name, rank, score, total_players, percentile in history:
        date = captured_at

        if name is None:
            status = "Unavailable"
            rank_text = "-"
            players_text = "-"
            score_text = "-"
            percentile_text = "-"

        else:
            available += 1

            if rank is None:
                status = "No personal score"
                rank_text = "-"
                players_text = str(total_players)
                score_text = "-"
                percentile_text = "-"
            else:
                status = "Recorded"
                recorded += 1

                rank_text = str(rank)
                players_text = str(total_players)
                score_text = f"{score:,}"
                percentile_text = f"{percentile:.1f}%"

                if (
                    personal_best_rank is None
                    or rank < personal_best_rank
                ):
                    personal_best_rank = rank

                if (
                    personal_best_score is None
                    or score > personal_best_score
                ):
                    personal_best_score = score

        print(
            f"{date:<20} "
            f"{status:<20} "
            f"{rank_text:>8} "
            f"{players_text:>9} "
            f"{score_text:>20} "
            f"{percentile_text:>12}"
        )

    print("\nHISTORY SUMMARY")
    print("-" * 40)
    print(f"Total snapshots:       {len(history)}")
    print(f"Machine available:     {available}")
    print(f"Personal scores found: {recorded}")

    if recorded:
        print(f"Best rank:             {personal_best_rank}")
        print(f"Best score:            {personal_best_score:,}")


if __name__ == "__main__":
    main()
