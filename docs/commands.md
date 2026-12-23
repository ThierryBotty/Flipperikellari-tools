# Command reference

Run package commands from the repository root with `python -m`. This lets
Python resolve imports from the project root.

## Data collection

| Command | Purpose |
| --- | --- |
| `python -m diagnostics.discover_machines` | Discover machines and update the local machine registry. |
| `python -m scraping.scrape_scores` | Collect machine leaderboard scores into `scores.csv`. |
| `python -m scraping.scrape_overall` | Collect the official overall leaderboard into `overall.csv`. |
| `python validate.py` | Validate the collected CSV files. |
| `python scrape.py` | Run the complete collection, snapshot and import pipeline. |

The individual scraping commands expect the files produced by earlier steps.
For routine collection, use `python scrape.py`.

## Player analysis

Player-specific commands use `default_player` from the local `config.json`.
Where supported, `--player TAG` overrides the configured tag.

### Machine leaderboard results

```powershell
python -m analysis.analyze_player
python -m analysis.analyze_player --player ABC
python -m analysis.analyze_player --all
python -m analysis.analyze_player --sort observed,percentile
python -m analysis.analyze_player --sort score,rank --order asc
```

The standard report shows the player's highest stored score per known machine,
with the rank, player population and percentile from the same observation.
The detailed report adds machine availability and the earliest snapshot in
which the personal-best score was observed. That date is not necessarily the
date the score was achieved.

Supported sort fields are `percentile`, `score`, `observed`, `rank` and
`players`. Multiple fields can be comma-separated. The default order depends
on the primary sort field.

### Historical analysis

```powershell
python -m analysis.analyze_history --machine "Machine name or ID"
python -m analysis.analyze_history --machine 123 --all
python -m analysis.analyze_progress
python -m analysis.analyze_progress --all
python -m analysis.analyze_overall_history
python -m analysis.analyze_overall_history --all
```

By default, the historical reports select the latest snapshot per calendar
day. Use `--all` to include every snapshot.

### Snapshot comparisons

```powershell
python -m analysis.compare_snapshots
python -m analysis.compare_snapshots --player ABC
python -m analysis.compare_overall
python -m analysis.compare_overall OLD_SNAPSHOT NEW_SNAPSHOT
```

The snapshot comparison uses the SQLite database. The overall comparison
reads the `overall.csv` files in the selected snapshot folders.

## Database and snapshot maintenance

```powershell
python -m database
python -m data_management.save_snapshot
python -m data_management.import_snapshots
python -m data_management.verify_snapshot_import
python -m data_management.rebuild_database
python -m diagnostics.check_database_consistency
```

- `save_snapshot` saves the current CSV files when their contents differ from
  the latest complete snapshot.
- `import_snapshots` validates and imports eligible snapshot folders. It can
  be run repeatedly; already imported folders are skipped.
- `verify_snapshot_import` checks that the newest complete snapshot is the
  newest imported database record.
- `rebuild_database` creates and verifies a separate replacement database.
  It does not replace the active database.
- `check_database_consistency` checks SQLite integrity, foreign keys and
  agreement between imported records and source snapshot CSV files.

See [Data and database management](data-and-database.md) before performing
database recovery or maintenance.
