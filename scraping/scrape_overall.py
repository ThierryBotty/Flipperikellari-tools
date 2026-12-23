
import csv
import requests
from pathlib import Path
from bs4 import BeautifulSoup

PROJECT_DIR = Path(__file__).resolve().parents[1]
URL = "https://www.flipperikellari.fi/accounts/tulostaulu/"


def scrape_overall():
    response = requests.get(URL, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    table = soup.find("table", class_="table table-sm")

    if not table:
        raise ValueError("Overall ranking table not found")

    cells = table.find_all("td")

    if not cells:
        raise ValueError("Overall ranking table contains no player data")

    if len(cells) % 3 != 0:
        raise ValueError(
            f"Unexpected number of leaderboard cells: {len(cells)}"
        )

    results = []

    for i in range(0, len(cells), 3):
        rank_text = cells[i].get_text(strip=True)
        tag = cells[i + 1].get_text(strip=True)
        points_text = cells[i + 2].get_text(strip=True)
        points_text = points_text.replace(",", "").strip()

        try:
            rank = int(rank_text.rstrip("."))
            points = int(points_text)
        except ValueError as e:
            raise ValueError(
                f"Invalid leaderboard data at entry {i // 3 + 1}: "
                f"rank='{rank_text}', points='{points_text}'"
            ) from e

        if rank < 1:
            raise ValueError(
                f"Invalid rank at entry {i // 3 + 1}: {rank}"
            )

        if not tag:
            raise ValueError(
                f"Empty player tag at entry {i // 3 + 1}"
            )

        results.append({
            "rank": rank,
            "tag": tag,
            "points": points
        })

    return results

def main():
    # Save results atomically
    output_file = PROJECT_DIR / "overall.csv"
    temp_file = output_file.with_suffix(".tmp")
    results = scrape_overall()

    try:
        with open(
            temp_file,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=["rank", "tag", "points"]
            )

            writer.writeheader()
            writer.writerows(results)

        temp_file.replace(output_file)

    except OSError:
        if temp_file.exists():
            temp_file.unlink()
        raise

    print(f"Collected {len(results)} overall rankings\n")

    for result in results[:10]:
        print(
            f'{result["rank"]:>4} | '
            f'{result["tag"]:<15} | '
            f'{result["points"]}'
        )

    print("\nSaved to overall.csv")


if __name__ == "__main__":
    main()
