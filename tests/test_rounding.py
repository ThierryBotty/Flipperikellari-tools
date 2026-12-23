
import csv
import math
from collections import defaultdict


def calculate_points():
    machine_scores = defaultdict(list)

    with open("scores.csv", newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            machine_scores[row["machine_id"]].append({
                "tag": row["tag"].strip(),
                "rank": int(row["rank"]),
                "score": int(row["score"])
            })

    results = {
        "fractional": defaultdict(float),
        "round_up": defaultdict(float),
        "down": defaultdict(float),
        "up": defaultdict(float)
    }

    for entries in machine_scores.values():
        tied_groups = defaultdict(list)

        for entry in entries:
            tied_groups[entry["score"]].append(entry)

        for group in tied_groups.values():
            average = sum(
                101 - entry["rank"] for entry in group
            ) / len(group)

            for entry in group:
                tag = entry["tag"]

                results["fractional"][tag] += average
                results["round_up"][tag] += math.floor(average + 0.5)
                results["down"][tag] += math.floor(average)
                results["up"][tag] += math.ceil(average)

    return results


def main():
    calculated = calculate_points()

    with open("overall.csv", newline="", encoding="utf-8-sig") as file:
        official = list(csv.DictReader(file))

    for method, points in calculated.items():
        matches = 0
        total_difference = 0

        for player in official:
            tag = player["tag"].strip()
            official_points = int(player["points"])
            difference = points.get(tag, 0) - official_points

            if difference == 0:
                matches += 1

            total_difference += abs(difference)

        print(
            f"{method:<12} | "
            f"Exact matches: {matches:>3}/{len(official)} | "
            f"Total absolute difference: {total_difference:.1f}"
        )

    print("\nDiscrepancies using round_up:")

    for player in official:
        tag = player["tag"].strip()
        official_points = int(player["points"])
        calculated_points = calculated["round_up"].get(tag, 0)
        difference = calculated_points - official_points

        if difference != 0:
            print(
                f"{tag:<12} | "
                f"Official: {official_points:>6} | "
                f"Calculated: {calculated_points:>6.0f} | "
                f"Difference: {difference:>6.0f}"
            )


if __name__ == "__main__":
    main()
