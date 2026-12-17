# Automatic updates: results (daily), squads and players (weekly)

[Français](../fr/weekly-refresh.md)

Two scripts, to run on a server (cron). Each one starts from the **latest published release** and **publishes the next one** (patch version `data-X.Y.(Z+1)`), then the site redeploys by itself (`notify-site.yml`, token `SITE_DEPLOY_TOKEN`: see [publishing-a-release.md](publishing-a-release.md)). A shared lock (`data/work/refresh.lock`) prevents two runs at once (DuckDB has a single writer): if one is running, the other stops without doing anything. Logs: `data/work/logs/daily_YYYYMMDD.log` and `weekly_YYYYMMDD.log`.

## Daily: `scripts/daily_results.sh` (results)

Only the **current season**, for every championship and cup that can be read. It touches neither the squads nor the players (it checks: the squad fingerprint must not change, otherwise the export is refused; `ALLOW_SQUAD_CHANGES=1` to override).

1. updates its own code first (`git pull --ff-only`, then restarts if needed; `NO_PULL=1` to skip). If the pull is impossible, the log says so and the run goes on with the code in place;
2. rebuilds the working database from the latest release (`restore-db`); the previous database is moved to `data/work/openfootball.avant.duckdb` (a single copy, overwritten on every run);
3. `matches --current-only`: re-reads the current season from OpenFootball (`football.json` and the text repositories), then Wikipedia **on every call**: scores of every championship in `openfootball/wikiresults.py` (the big five, the second divisions, Belgium, the Netherlands, Turkey, Portugal, Greece, Austria, Russia, Switzerland, Poland, Czechia, Denmark, Sweden, Norway, Brazil, Argentina, Japan, China…; a championship whose season page has no results matrix is not read), goalscorers and cards of the big five, European cups, national cups. A score already there is never overwritten; a network failure is tolerated (the previous table is kept);
4. `topscorers --current-only` (top scorer rankings), `deductions --current-only` (points deductions), `enrich --what leaguelogos` (names and logos of the competitions created), `audit` (a blocking problem stops the script before the export);
5. exports with `--previous` (refused if a frozen season changed) and publishes.

```cron
0 5 * * * /home/USER/OpenFootballBase-Data/scripts/daily_results.sh
```

## Weekly: `scripts/weekly_refresh.sh` (squads and players)

1. updates its own code first and rebuilds the database from the latest release, like the daily run;
2. **squads of the current season (transfer window)**, Wikipedia pages re-read (never the cache): `backfill --season Y --open --fresh` (championships of the scope), `complete-clubs --refresh --fresh` (foreign clubs seen in European cups), `transfers --fresh` (arrivals, departures, loans), `reconcile --names --wikidata` (one player = one QID), `clean-squads` (departures still listed). Frozen seasons are never touched (guard);
3. **players**: `careers` (career of the new players), `careers --active --fresh` (career infobox and profile of the players still active, re-read), `careers-i18n --active --fresh` (the same players: figures, profile and free photo of the fr, de, it, pt, es, nl, tr infoboxes when they fill a gap or are fuller), `stats --active --fresh` ("Career statistics" tables);
4. `enrich --what players careerclubs labels imagecheck clubfacts playerids` (removes player photos deleted from Wikimedia, **every file on every run**; never touches clubs: logo, colours and name are frozen), `coaches` (Wikidata), `clubstats --current-only` (club page statistics, big five), `selection --fresh` (France team), `teams --fresh` (national team pages), `matches --fresh-seasons 2` (safety net, see below), `players-data` (height and birthplace from OpenFootball); the failure of one of these sources is tolerated (the previous table is kept); Then `transfer-lists` (transfer lists of 21 countries: moves and fees; the current and previous season's windows are re-read; a failure is ignored and the previous table kept).
5. `progress`, `audit` (a blocking problem, a duplicate in a squad for example, stops the script before the export), exports with `--previous` and publishes.

Results are the daily run's job; the weekly run only does `matches --fresh-seasons 2` as a safety net (the last two seasons re-read in full: the season that just ended, the tournaments). Cron: daily at 5:00, weekly on Monday at 1:00; if they overlap, the second one stops without doing anything (lock) and resumes at the next run.

```cron
0 1 * * 1 /home/USER/OpenFootballBase-Data/scripts/weekly_refresh.sh
```

Variables: `REPO_DIR`, `NO_PULL=1`, `RESUME=1` (resumes an interrupted run on the current database, without re-reading squads and players), `RESUME=export` (skips to the audit and the export, weekly), `PUBLISH=release|draft|none` (default `release`; `draft` creates a draft to publish by hand with `gh release edit data-X.Y.Z --draft=false`; `none` stops after the export).

## Server setup (Ubuntu)

```bash
git clone https://github.com/florentfougeres/OpenFootballBase-Data && cd OpenFootballBase-Data
python3 -m venv .venv && .venv/bin/pip install -e .
gh auth login        # token with the minimal scope to create releases; keep it outside the repository
crontab -e           # then add the two lines above
```

## Publishing

By default the release is **published** and the site redeployed (the continuity guard `--previous` refuses a bad export first). The notes are short and describe the run (daily results, or squads and players); add the changelog entry by hand when something notable changes. The first run on a new server is long (empty cache); the following ones re-read little.
