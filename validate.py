
import csv
from pathlib import Path


FILES = {
    "machines.csv": {"machine_id", "name"},
    "scores.csv": {"machine_id", "rank", "tag", "score"},
    "overall.csv": {"rank", "tag", "points"}
}


def load_csv(path):
    filename = path.name

    if not path.exists():
        raise FileNotFoundError(f"Missing required file: {filename}")

    with open(path, newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        if reader.fieldnames is None:
            raise ValueError(f"{filename} has no header")
            
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError(f"{filename} contains duplicate column names")

        missing_columns = FILES[filename] - set(reader.fieldnames)

        if missing_columns:
            raise ValueError(
                f"{filename} is missing columns: "
                f"{', '.join(sorted(missing_columns))}"
            )

        return list(reader)


def validate_data(data_dir=Path(__file__).resolve().parent):
    errors = []
    warnings = []

    machines = load_csv(data_dir / "machines.csv")
    scores = load_csv(data_dir / "scores.csv")
    overall = load_csv(data_dir / "overall.csv")

    print("VALIDATING DATA")
    print("-" * 40)

    if not machines:
        warnings.append("machines.csv contains no machines")

    if not scores:
        warnings.append("scores.csv contains no scores")

    if not overall:
        warnings.append("overall.csv contains no players")

    # Validate machines
    machine_ids = set()

    for line, row in enumerate(machines, start=2):
        machine_id = row["machine_id"].strip()
        name = row["name"].strip()

        if not machine_id:
            errors.append(f"machines.csv line {line}: empty machine ID")
        elif machine_id in machine_ids:
            errors.append(
                f"machines.csv line {line}: duplicate machine ID {machine_id}"
            )
        else:
            machine_ids.add(machine_id)

        if not name:
            errors.append(f"machines.csv line {line}: empty machine name")

    # Validate machine scores
    score_tags = set()
    score_machine_ids = set()
    machine_rankings = {}

    for line, row in enumerate(scores, start=2):
        machine_id = row["machine_id"].strip()
        tag = row["tag"].strip()

        score_machine_ids.add(machine_id)

        if not machine_id:
            errors.append(f"scores.csv line {line}: empty machine ID")

        if not tag:
            errors.append(f"scores.csv line {line}: empty player tag")

        rank = None
        score = None

        try:
            rank = int(row["rank"])
            if rank < 1:
                errors.append(
                    f"scores.csv line {line}: rank must be at least 1"
                )
        except ValueError:
            errors.append(
                f"scores.csv line {line}: invalid rank '{row['rank']}'"
            )

        try:
            score = int(row["score"])
            if score < 0:
                errors.append(
                    f"scores.csv line {line}: score cannot be negative"
                )
        except ValueError:
            errors.append(
                f"scores.csv line {line}: invalid score '{row['score']}'"
            )
            
        if rank is not None and rank >= 1 and score is not None and score >= 0:
            machine_rankings.setdefault(machine_id, []).append(
                (rank, score, tag)
        )

        key = (machine_id, tag)
        if key in score_tags:
            errors.append(
                f"scores.csv line {line}: duplicate tag '{tag}' "
                f"on machine {machine_id}"
            )
        score_tags.add(key)

    # Check rank and score consistency
    for machine_id, results in machine_rankings.items():
        results.sort(key=lambda result: result[0])

        previous_score = None
        previous_rank = None

        for rank, score, tag in results:
            if previous_rank == rank and previous_score != score:
                errors.append(
                    f"scores.csv: machine {machine_id} has different "
                    f"scores sharing rank {rank}"
                )

            if previous_score is not None and score > previous_score:
                errors.append(
                    f"scores.csv: machine {machine_id}, player {tag} "
                    f"has a higher score despite a worse rank"
                )

            previous_rank = rank
            previous_score = score
    
    # Check for scores belonging to machines not currently listed
    for machine_id in sorted(score_machine_ids - machine_ids):
        warnings.append(
            f"Machine {machine_id} has scores but is not in machines.csv"
        )

    # Validate overall leaderboard
    overall_tags = set()

    for line, row in enumerate(overall, start=2):
        tag = row["tag"].strip()

        if not tag:
            errors.append(f"overall.csv line {line}: empty player tag")
        elif tag in overall_tags:
            errors.append(
                f"overall.csv line {line}: duplicate player tag '{tag}'"
            )
        else:
            overall_tags.add(tag)

        try:
            rank = int(row["rank"])
            if rank < 1:
                errors.append(
                    f"overall.csv line {line}: rank must be at least 1"
                )
        except ValueError:
            errors.append(
                f"overall.csv line {line}: invalid rank '{row['rank']}'"
            )

        try:
            int(row["points"])
        except ValueError:
            errors.append(
                f"overall.csv line {line}: invalid points '{row['points']}'"
            )

    # Report results
    print(f"Machines checked: {len(machines)}")
    print(f"Machine scores checked: {len(scores)}")
    print(f"Overall players checked: {len(overall)}")

    if warnings:
        print("\nWARNINGS")
        for warning in warnings:
            print(f"  WARNING: {warning}")

    if errors:
        print("\nERRORS")
        for error in errors:
            print(f"  ERROR: {error}")

        print(f"\nValidation failed: {len(errors)} error(s)")
        return False

    print("\nValidation successful!")
    return True


if __name__ == "__main__":
    if not validate_data():
        raise SystemExit(1)
