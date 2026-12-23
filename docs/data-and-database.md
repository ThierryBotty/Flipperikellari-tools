# Data and database management

## Data files

The machine-score scraper identifies its requests with a project user-agent and
waits 0.3 seconds between machine requests. The machine-discovery and overall
leaderboard requests use separate request paths. Before running the scraper
regularly or redistributing collected leaderboard data, confirm the acceptable
use and any limits with the website operator. Public accessibility alone does
not establish permission to collect or republish data.

The collection pipeline creates these files in the project root:

| File | Contents |
| --- | --- |
| `machines.csv` | Discovered machine IDs, names and URLs. |
| `scores.csv` | Machine leaderboard entries. |
| `overall.csv` | Official overall leaderboard entries. |
| `machine_registry.csv` | Local record of when machines were first and last observed. |
| `flipperikellari.db` | SQLite database containing imported history. |

The pipeline stores timestamped copies of the three source CSV files under
`snapshots/`. A snapshot folder is named
`YYYY-MM-DD_HHMMSS`.

A new snapshot is skipped when all three current CSV files are byte-identical
to those in the latest complete snapshot. Existing snapshots are not replaced.

## Source of truth

Snapshot CSV files are the authoritative historical source. SQLite is a
derived representation used by the analysis tools.

Keep backups of the `snapshots/` directory. A database backup alone is not a
complete substitute because the database can be rebuilt from the snapshots.

## Import behaviour

Run:

```powershell
python -m data_management.import_snapshots
```

The importer scans complete snapshot folders, validates their CSV files and
inserts snapshots that are not already recorded in SQLite. It skips folders
that have already been imported. It fails if no complete source folders are
available.

Verify the newest snapshot:

```powershell
python -m data_management.verify_snapshot_import
```

This check is read-only. It fails if the newest complete snapshot folder does
not match the newest imported database record.

## Database consistency

Run:

```powershell
python -m diagnostics.check_database_consistency
```

The checker verifies SQLite integrity and foreign keys, compares imported
records with their source CSV files, and reports complete snapshot folders
that have not been imported. It does not import data.

## Rebuild a database

Historical snapshots can be used to create a new database without changing
the active database:

```powershell
python -m data_management.rebuild_database
```

The command creates a uniquely named
`flipperikellari-rebuild-*.db` file beside the active database. It imports
the eligible snapshots and runs the consistency checks against the new file.
A successful run prints the path to the verified database.

Run an independent check using that exact path:

```powershell
python -m diagnostics.check_database_consistency --database .\flipperikellari-rebuild-<generated-name>.db
```

Do not replace the active database unless both the rebuild and independent
check succeed. The rebuild command itself never replaces the active database
or deletes an earlier rebuild.

## Local data and Git

The repository ignores local configuration, CSV files, snapshots, databases
and generated working data. These files are not included in the source
repository.

Do not commit real leaderboard snapshots or databases to a public repository
without first checking their contents and considering the privacy of player
tags and historical records.
