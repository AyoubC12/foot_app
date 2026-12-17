<p align="center"><img src="docs/images/logo.svg" alt="OpenFootballBase" width="88"></p>

<h1 align="center">OpenFootballBase</h1>

<p align="center">
  <strong>An open football database, season by season: club squads, player careers and statistics, results, honours and national teams.</strong><br>
  Built from Wikipedia, Wikidata and the open OpenFootball data.
</p>

<p align="center">
  <a href="https://florentfougeres.github.io/OpenFootballBase/">Website</a> ·
  <a href="https://github.com/florentfougeres/OpenFootballBase-Data/releases/latest">Download the data</a> ·
  <a href="docs/README.md">Documentation</a> ·
  <a href="README.fr.md">Français</a>
</p>

<p align="center">
  <a href="https://github.com/florentfougeres/OpenFootballBase-Data/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/florentfougeres/OpenFootballBase-Data/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Code: MIT" src="https://img.shields.io/badge/code-MIT-blue.svg"></a>
  <img alt="Data: CC BY-SA 4.0" src="https://img.shields.io/badge/data-CC%20BY--SA%204.0-lightgrey.svg">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab.svg">
</p>

---

## Highlights

- **Squads, season by season, 2000/01 → 2026/27**, with shirt number, position, nationality and age, for 21 top-flight and second-tier leagues and the clubs of the continental cups.
- **Player pages**: career timeline, clubs, loans, national-team appearances, birth date and place, and, for about 31,000 players, **career statistics** by club, season, competition and national team.
- **Matches**: about 190,000 results, with scorers when the source gives them, and standings computed from them.
- **Honours**: the winners of 118 competitions season by season, club honours, player titles with the listed squad, top scorers and the **Ballon d'Or** rankings.
- **National teams and coaches**: pages for 230 national teams, tournament squads, and the managers of clubs and national teams.
- **Open, reusable data**: Parquet files published with every [release](https://github.com/florentfougeres/OpenFootballBase-Data/releases), queryable with DuckDB, pandas, Polars or any Parquet reader.
- **Traceable**: squads read from a page cite that Wikipedia page and revision. Squads rebuilt when no page gives them are marked `inferred`, and what is missing is listed.
- **A bilingual static website** (English / French) that queries the Parquet files directly in the browser with DuckDB-WASM: no server, no analytics, no cookies.
- **A Python pipeline** that collects and checks everything, developed with Claude Code.

## The data at a glance

| | |
|---|---|
| Seasons | 27 (2000/01 → 2026/27) |
| Clubs with seasons | 2,822 (and 43,637 club records worldwide, with logo, stadium and colours) |
| Club-seasons | 26,674 |
| Players | 90,627 |
| Squad entries | 322,108 (of which 17,874 `inferred`) |
| Career rows | 511,479 |
| Competitions | 151 (leagues, national cups and continental cups) |
| Matches | 191,238, in 80 competitions |

Figures of Data 1.42.1. The status of every league and season is in [PROGRESS.md](PROGRESS.md).

## Coverage

Not every league has the same depth. Coverage comes in three levels.

| Level | What you get | Where |
|---|---|---|
| **League squads** | Squads read from Wikipedia "club season" pages, in the country's language first, then English and others; loans cross-checked between clubs | 21 leagues, listed below |
| **Squads of continental-cup clubs** | Squads for many clubs seen in continental cups | about 75 more countries |
| **Club lists** | The first division and its clubs season by season; no league squads yet, only those of continental-cup clubs | 20 countries: Mexico, Japan, Australia, China, South Korea, Colombia, Ecuador, Chile, Egypt, Peru, Morocco, South Africa, Qatar, United Arab Emirates, Paraguay, Uruguay, Bolivia, Algeria, Vietnam, Tunisia |

**Continental cups**: UEFA Champions League (from 2000/01), Europa League and Conference League, **Copa Libertadores**, **CAF Champions League** and **AFC Champions League**, with participants and, for many clubs, squads ([guide](docs/en/continental-cups.md)).

<details>
<summary><strong>The 21 leagues with squads</strong></summary>

| League | Country | Seasons | Squads / club-seasons |
|---|---|---|---|
| Premier League (`ENG-PL`) | England | 2000/01 → 2026/27 | 540 / 540 |
| Championship (`ENG-CH`) | England | 2000/01 → 2026/27 | 643 / 648 |
| La Liga (`ESP-LL`) | Spain | 2000/01 → 2026/27 | 529 / 540 |
| Segunda División (`ESP-SD`) | Spain | 2000/01 → 2026/27 | 416 / 594 |
| Serie A (`ITA-SA`) | Italy | 2002/03 → 2026/27 | 495 / 496 |
| Serie B (`ITA-SB`) | Italy | 2000/01 → 2026/27 | 554 / 571 |
| Bundesliga (`DEU-BL`) | Germany | 2000/01 → 2026/27 | 483 / 486 |
| 2. Bundesliga (`DEU-B2`) | Germany | 2000/01 → 2026/27 | 461 / 485 |
| Ligue 1 (`FRA-L1`) | France | 2000/01 → 2026/27 | 521 / 528 |
| Ligue 2 (`FRA-L2`) | France | 2000/01 → 2026/27 | 420 / 534 |
| Pro League (`BEL-PL`) | Belgium | 2000/01 → 2026/27 | 246 / 447 |
| Primeira Liga (`PRT-PL`) | Portugal | 2000/01 → 2026/27 | 251 / 454 |
| Eredivisie (`NLD-ED`) | Netherlands | 2000/01 → 2026/27 | 377 / 469 |
| Süper Lig (`TUR-SL`) | Türkiye | 2001/02 → 2026/27 | 278 / 465 |
| Super League (`CHE-L1`) | Switzerland | 2000/01 → 2026/27 | 180 / 286 |
| Eliteserien (`NOR-L1`) | Norway | 2000 → 2026 | 177 / 411 |
| Premier League (`RUS-L1`) | Russia | 2000/01 → 2026/27 | 194 / 432 |
| MLS (`USA-MLS`) | United States (Canadian clubs included) | 2010 → 2026 | 366 / 399 |
| Saudi Pro League (`SAU-PL`) | Saudi Arabia | 2010/11 → 2026/27 | 121 / 133 |
| Série A (`BRA-SA`) | Brazil | 2010 → 2026 | 187 / 341 |
| Primera División (`ARG-PD`) | Argentina | 2010 → 2026 | 206 / 435 |

"Squads" counts the club-seasons that have a squad; the others are listed on the site's Coverage page.
</details>

A squad is **the union of the snapshots published on the Wikipedia pages** of a club's season, in the languages read for that country, to be as complete as possible. Loans, cut-off dates and licences are explained in the [data dictionary](docs/en/data-model.md) and on the site's *About* page.

## Use the data

Every release ships one archive, `openfootballbase-data.tar.gz`, containing Parquet files, a `manifest.json` (with a SHA-256 for each file) and `SCHEMA.md`, the data dictionary.

```bash
gh release download --repo florentfougeres/OpenFootballBase-Data --pattern "*-data.tar.gz"
mkdir data && tar -xzf openfootballbase-data.tar.gz -C data
```

Query it with DuckDB:

```sql
-- Arsenal's 2024/25 squad
SELECT shirt_number, player, position, nationality
FROM read_parquet('data/squad/2024-25.*.parquet')
WHERE club = 'Arsenal F.C.'
ORDER BY shirt_number;
```

Main tables:

- Clubs and squads: `club`, `competition`, `competition_club`, `season`, `country`, `squad` (one file per season), `club_season`, `known_gap`
- Players: `player_profile`, `birth`, `career`, `national`, `stat_club`, `stat_national`
- Matches and honours: `match`, `match_goal`, `winner`, `top_scorer`, `award`
- National teams and coaches: `national_team`, `national_team_squad`, `coach`

Columns, keys and caveats of every table: [docs/en/data-model.md](docs/en/data-model.md).

To rebuild the full working DuckDB database from a release instead of running the pipeline: `openfootball restore-db --release latest` ([guide](docs/en/restoring-a-database.md)).

## Run the pipeline

Requirements: **Python ≥ 3.11**, **git**, and the `gh` CLI to publish.

```bash
git clone https://github.com/florentfougeres/OpenFootballBase-Data.git && cd OpenFootballBase-Data
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
source .venv/bin/activate                       # exposes the `openfootball` command
export OPENFOOTBALL_CONTACT="https://github.com/you/your-fork"   # added to the User-Agent sent to Wikipedia/Wikidata (required)
pytest -q
```

The working database is `data/work/openfootball.duckdb` (local, not in git, about 350 MB). Download caches live in `cache/` (not in git; keep them, they make reruns fast).

```bash
# 1. Update the current season (or add one): backup, backfill, matching, careers, ages, export
tools/refresh.sh --open-season 2026 2026

# 2. Publish data and site, see docs/en/publishing-a-release.md (the website is in the OpenFootballBase repository)
openfootball export --out dist/data --archive dist/openfootballbase-data.tar.gz --previous previous-manifest.json
gh release create data-X.Y.Z dist/openfootballbase-data.tar.gz --target main --title "Data X.Y.Z" --notes "…"
```

Releases are named `Data X.Y.Z` and tagged `data-X.Y.Z` ([semantic versioning](https://semver.org): a new league or table is a minor version, a data fix a patch, an incompatible schema change a major). The website (repository [OpenFootballBase](https://github.com/florentfougeres/OpenFootballBase)) is redeployed by itself when a release is published (`notify-site.yml`).

## The website

The site is a static Svelte application in its own repository, [OpenFootballBase](https://github.com/florentfougeres/OpenFootballBase): it reads the Parquet files of the latest release in the browser with DuckDB-WASM (no server, no cookies). Live site: <https://florentfougeres.github.io/OpenFootballBase/>.

## Documentation

The documentation is available in English and French ([index](docs/en/README.md)). Every page exists in both languages.

| I want to… | Guide |
|---|---|
| Get started, whatever my goal | [Getting started](docs/en/getting-started.md) |
| Add a season, a league or a country, validate a gap, freeze a season | [Adding clubs and seasons](docs/en/adding-clubs-and-seasons.md) |
| Add European cups or continental cups | [European cups](docs/en/european-cups.md) · [Continental cups](docs/en/continental-cups.md) |
| Update players' careers and caps | [Update players](docs/en/update-players.md) |
| Update the current season (transfer windows) | [Update the current season](docs/en/update-current-season.md) |
| See every command | [Commands](docs/en/commands.md) |
| Publish a release and deploy the site | [Publishing a release](docs/en/publishing-a-release.md) |
| Understand the Parquet tables | [Data model](docs/en/data-model.md) |
| Fix a problem | [Troubleshooting](docs/en/troubleshooting.md) |

Also: [architecture](docs/en/architecture.md) · [FAQ](docs/en/faq.md) · [security](docs/en/security.md) · [design log](docs/en/spec.md) · [roadmap](docs/en/roadmap.md) · [changelog](docs/en/changelog.md) · [PROGRESS.md](PROGRESS.md) (generated status).

## Repository layout

```
openfootball/   Python pipeline: sources/ (Wikipedia, Wikidata), parse/ (parsers), scopes/ (one TOML per country),
                migrations/ (DuckDB schema), squads, careers, statistics, matches, honours, national teams, export, CLI
tools/          refresh.sh (full update); world_clubs/ (Wikidata extraction of the world's clubs)
scripts/        daily_results.sh (daily cron: results) and weekly_refresh.sh (weekly cron: squads and players); each publishes a release
data/source/    clubs_football.csv (world clubs imported into the database)
docs/           how-to guides         tests/  tests and wikitext fixtures
```

## Sources, licences and limits

- **Sources**:
  - [Wikipedia](https://www.wikipedia.org), in several languages (CC BY-SA 4.0): squads, careers, statistics, honours, national teams, part of the match results. Squads read from a page cite it, with its revision.
  - [Wikidata](https://www.wikidata.org) (CC0): identities, dates of birth, club details, honours, coaches.
  - [OpenFootball](https://github.com/openfootball) (public domain): match results, scorers and calendars; some heights and birthplaces.
- **Code**: [MIT](LICENSE). **Data**: derived in large part from Wikipedia, so shared under **CC BY-SA 4.0** with attribution to Wikipedia contributors.
- **Logos and photos** are Wikimedia images, and logos are often not free: they are displayed for illustration only and are not part of the data licence.
- **Limits**: the data is as good as the pages it comes from, and the scripts can read them wrong. Coverage varies by league and year, and the current season changes with the transfer window. Squads that no page gives are sometimes rebuilt from the previous season and the transfers, or from careers, and marked `inferred`.

## Contributing

Issues and pull requests are welcome, especially for new countries (a scope is one small TOML file, see [the guide](docs/en/adding-clubs-and-seasons.md)), parser fixes for new page layouts, and data corrections (which are best made upstream on Wikipedia or Wikidata). Please run `pytest -q` before opening a pull request. Documentation changes must be made in **both English and French** ([contributing guide](docs/en/contributing.md)).
