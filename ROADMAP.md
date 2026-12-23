# Project roadmap

## Purpose

Flipperikellari Tools collects machine and overall leaderboard data from
Flipperikellari, preserves historical observations and provides transparent
tools for analysing leaderboard results.

The project focuses on reliable collection, recoverable storage and
reproducible analysis. It does not attempt to infer actual playing skill from
selected leaderboard entries.

The repository is also intended to provide reusable components for possible
integration with the Flipperikellari website. Which features should be
integrated will be decided with the website owner.

## Current capabilities

### Collection and storage

- Discover machines and collect their leaderboard scores.
- Collect the official overall leaderboard.
- Validate source CSV files before snapshot storage and database import.
- Preserve timestamped source snapshots.
- Import snapshots into SQLite using repeatable transactions.
- Verify imports and check database consistency.
- Rebuild a separate database from historical snapshots.

### Analysis

- Report a player's highest recorded score per known machine.
- Show the rank, player population and percentile associated with a recorded
  score.
- Track historical machine availability and player leaderboard observations.
- Summarize and compare selected snapshot periods.
- Track official overall rank and points as separate measurements.

## Measurement principles

Leaderboard records describe submitted scores and relative position among
recorded entries. They do not describe every game played.

The tools must not present leaderboard data as a measure of average score,
consistency, repeatability or underlying skill. Those measures require
individual game-level observations.

Keep these measurements separate:

- Score.
- Rank.
- Percentile.
- Recorded player population.
- Official overall points.
- Machine availability.
- Observation date.

Missing observations must remain missing. Do not treat them as zero, and do
not infer an achievement date from the first snapshot in which a score appears.

## Priorities

### 1. Maintain a reliable standalone release

- Keep supported commands documented and tested.
- Keep local databases, snapshots, configuration and generated files out of
  version control.
- Make failures actionable and avoid reporting success after incomplete work.
- Keep source snapshots recoverable and database rebuilds non-destructive.

### 2. Prepare selected functionality for website integration

The website integration is a future collaboration with the website owner,
not a commitment to embed the entire command-line application.

- Identify which outputs or features would be useful to website visitors.
- Prefer reusable collection, validation and analysis functions over
  duplicating business logic in website-specific code.
- Keep data collection separate from presentation and web request handling.
- Avoid running a full scrape as part of an ordinary page request.
- Define data freshness, update scheduling, privacy and access rules before
  exposing player-level historical data.
- Choose an integration interface only after the useful features and the
  website's existing architecture are understood.

The standalone command-line tools should remain usable independently.

### 3. Improve competitive-history analysis

Potential improvements should use the existing snapshot data and disclose
their selection rules, observation periods and sample sizes.

Any new metric must be reproducible from the underlying records. Do not
combine unrelated measurements into an unexplained composite score.

## Out of scope

- Practice logging and personal training recommendations.
- Claims about average play, consistency or skill based only on leaderboard
  snapshots.
- Replacing official overall rank or points with a project-derived metric.
- Publishing personal databases, raw snapshots or generated player reports.
