from datetime import date
from pathlib import Path
import csv
import re
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.flipperikellari.fi"
MACHINE_LIST_URL = f"{BASE_URL}/flipperit/"
PROJECT_DIR = Path(__file__).resolve().parents[1]



def discover_machines():
    response = requests.get(MACHINE_LIST_URL, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    machines = []
    seen_ids = set()

    for link in soup.find_all("a", href=True):
        match = re.search(
            r"/flipperit/tiedot/(\d+)/?$",
            link["href"]
        )

        if not match:
            continue

        machine_id = int(match.group(1))

        if machine_id in seen_ids:
            continue

        seen_ids.add(machine_id)

        card = link.find_parent("div", class_="card")
        name_element = card.find("div", class_="card-header").find("h5") if card else None

        name = name_element.get_text(strip=True) if name_element else ""

        machines.append({
            "machine_id": machine_id,
            "name": name,
            "url": urljoin(BASE_URL, link["href"])
        })

    machines.sort(key=lambda x: x["machine_id"])

    return machines


def save_csv(machines):
    with open(
        PROJECT_DIR / "machines.csv",
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["machine_id", "name", "url"]
        )

        writer.writeheader()
        writer.writerows(machines)

def update_registry(machines):
    registry_file = PROJECT_DIR / "machine_registry.csv"
    today = date.today().isoformat()

    registry = {}

    # Load existing registry, if one exists
    if registry_file.exists():
        with open(registry_file, newline="", encoding="utf-8-sig") as file:
            for row in csv.DictReader(file):
                registry[row["machine_id"]] = row

    # Add new machines or update existing ones
    for machine in machines:
        machine_id = str(machine["machine_id"])

        if machine_id not in registry:
            registry[machine_id] = {
                "machine_id": machine_id,
                "name": machine["name"],
                "first_seen": today,
                "last_seen": today,
                "times_seen": 1
            }
        else:
            entry = registry[machine_id]

            # Update name if we have one
            if machine["name"]:
                entry["name"] = machine["name"]

            # Count at most one observation per calendar day
            if entry["last_seen"] != today:
                entry["times_seen"] = int(entry["times_seen"]) + 1

            entry["last_seen"] = today

    # Save complete registry
    registry = sorted(
        registry.values(),
        key=lambda x: int(x["machine_id"])
    )

    with open(
        registry_file,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:
        fieldnames = [
            "machine_id",
            "name",
            "first_seen",
            "last_seen",
            "times_seen"
        ]

        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(registry)

    print(f"Registry updated: {len(registry)} known machines")

if __name__ == "__main__":
    machines = discover_machines()

    print(f"Found {len(machines)} active machines:\n")

    for machine in machines:
        print(
            f'{machine["machine_id"]:>1} | '
            f'{machine["name"]:<30} | '
            f'{machine["url"]}'
        )

    save_csv(machines)
    print("\nSaved to machines.csv")

    update_registry(machines)