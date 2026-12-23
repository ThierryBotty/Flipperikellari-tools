# Development guide

## Environment

Create and activate a virtual environment, then install the project
requirements:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Run package modules from the repository root with `python -m`. Do not launch
package files directly by path when they import modules from the project root.

## Tests

Run the complete test suite:

```powershell
python -m unittest discover -v
```

Run an individual test module:

```powershell
python -m unittest tests.test_import_snapshots -v
python -m unittest tests.test_save_snapshot -v
python -m unittest tests.test_analyze_progress -v
python -m unittest tests.test_analyze_overall_history -v
```

Tests should use temporary directories and synthetic data. Do not add real
leaderboard snapshots, personal databases or local configuration to test
fixtures.

## Project layout

- `scraping/`: Website data collection.
- `data_management/`: Snapshot storage, imports and database rebuilds.
- `analysis/`: Player and historical leaderboard analysis.
- `diagnostics/`: Discovery and database checks.
- `tests/`: Automated tests.
- `database.py`: SQLite schema and connection helpers.
- `config.py`: Local player configuration.
- `scrape.py`: Main collection pipeline.

## Development principles

- Preserve source snapshots. Do not overwrite historical records.
- Validate collected data before importing it.
- Keep database rebuilds separate from the active database.
- Keep missing observations distinct from zero values.
- Distinguish leaderboard position from actual game performance.
- Use read-only database connections for analysis where possible.
- Keep network requests bounded with timeouts and reasonable request rates.
- Add tests for failure paths as well as successful behaviour.
