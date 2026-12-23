
import csv
import re
import time

import requests
from bs4 import BeautifulSoup
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]

class ScrapeError(Exception):
    """Raised when a machine's leaderboard cannot be scraped reliably."""
def scrape_machine(session, machine):
    response = session.get(machine["url"], timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    table = soup.find("table", class_="table table-sm")

    if not table:
        raise ScrapeError(
            f'No leaderboard table found for machine {machine["machine_id"]}'
        )

    scores = []

    for row in table.find_all("tr"):
        columns = row.find_all("td")

        if not columns:
            continue

        if len(columns) != 3:
            raise ScrapeError(
                f'Unexpected number of columns in machine '
                f'{machine["machine_id"]}: expected 3, got {len(columns)}'
            )
        rank_text = columns[0].get_text(strip=True)
        tag = columns[1].get_text(strip=True)
        score_text = columns[2].get_text(strip=True)

        rank = int(rank_text.rstrip("."))
        score = int(re.sub(r"\D", "", score_text))

        scores.append({
            "machine_id": machine["machine_id"],
            "rank": rank,
            "tag": tag,
            "score": score
        })

    return scores


def main():
    # Read machine catalogue
    with open(PROJECT_DIR / "machines.csv", newline="", encoding="utf-8-sig") as file:
        machines = list(csv.DictReader(file))

    session = requests.Session()
    session.headers.update({
        "User-Agent": "FlipperikellariResearch/1.0"
    })

    all_scores = []
    failures = []

    for i, machine in enumerate(machines, start=1):
        try:
            scores = scrape_machine(session, machine)
            all_scores.extend(scores)

            print(
                f'[{i}/{len(machines)}] '
                f'Machine {machine["machine_id"]}: '
                f'{len(scores)} scores'
            )

        except (requests.RequestException, ScrapeError, ValueError, TypeError) as e:
            message = f'Machine {machine["machine_id"]}: {e}'
            failures.append(message)
            print(f'ERROR: {message}')

        time.sleep(0.3)

    if failures:
        print(f"\nScraping failed: {len(failures)} machine(s) could not be processed.")
        print("scores.csv was not updated.")
        raise SystemExit(1)


    # Save all scores atomically
    output_file = PROJECT_DIR / "scores.csv"
    temp_file = output_file.with_suffix(".tmp")

    try:
        with open(
            temp_file,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=["machine_id", "rank", "tag", "score"]
            )

            writer.writeheader()
            writer.writerows(all_scores)

        temp_file.replace(output_file)

    except OSError:
        if temp_file.exists():
            temp_file.unlink()
        raise

    print(f"\nTotal scores collected: {len(all_scores)}")
    print("Saved to scores.csv")


if __name__ == "__main__":
    main()
