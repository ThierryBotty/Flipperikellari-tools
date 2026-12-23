# Flipperikellari Tools

Python tools for collecting and analysing pinball leaderboard data from
[Flipperikellari](https://www.flipperikellari.fi/).

The project collects machine scores and overall rankings, stores historical
snapshots, and provides tools for analysing leaderboard performance over time.

## Features

- Discover machines and collect their leaderboard scores.
- Collect the official overall leaderboard.
- Validate collected data before storing it.
- Save timestamped CSV snapshots and import them into SQLite.
- Analyse player results and compare historical snapshots.
- Check database integrity and consistency with source snapshots.

## Requirements

- Python 3.10 or later.
- An internet connection.
- Access to the Flipperikellari leaderboard website.

## Installation

Run these commands from the project root.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

On Linux or macOS, activate the environment with:

```sh
source .venv/bin/activate
```

## Configuration

Player analysis commands use a local `config.json` file. Create it by copying
the example:

```powershell
Copy-Item config.example.json config.json
```

Open `config.json` and replace `YOUR_TAG` with your Flipperikellari player
tag. The file is local configuration and is not tracked by Git.

Commands that support player selection also accept `--player TAG` to override
the configured tag for one run.

## Collect data

Run the collection and storage pipeline:

```powershell
python scrape.py
```

The pipeline:

1. Discovers machines.
2. Collects machine scores and overall rankings.
3. Validates the collected CSV files.
4. Saves a snapshot when the source data has changed.
5. Imports eligible snapshots into SQLite.
6. Verifies that the newest complete snapshot is imported.

The pipeline stops when a required step fails. It does not run optional
analysis commands.

## Analyse data

Show a player's recorded results across machines:

```powershell
python -m analysis.analyze_player
```

Show the detailed view, including availability and observation dates:

```powershell
python -m analysis.analyze_player --all
```

Compare historical machine results:

```powershell
python -m analysis.analyze_progress
```

Show the history for one machine:

```powershell
python -m analysis.analyze_history --machine "Machine name or ID"
```

See the [command reference](docs/commands.md) for additional analysis and
maintenance commands.

## Data storage

The project stores collected CSV files in the project root, timestamped
snapshots in `snapshots/`, and historical records in `flipperikellari.db`.

Snapshot CSV files are the source data. SQLite is a derived database that can
be rebuilt from the snapshots. Keep backups of snapshots if you need to
preserve historical records.

Local databases, snapshots, generated CSV files and configuration are not
included in the source repository.

See [Data and database management](docs/data-and-database.md) for details.

## Tests

Run the test suite from the project root:

```powershell
python -m unittest discover -v
```

## Limitations

The project analyses submitted leaderboard records. These records do not
represent every game played and cannot establish average scores, consistency
or actual skill development.

The scraper depends on the structure and availability of the Flipperikellari
website. Website changes may require code updates.
