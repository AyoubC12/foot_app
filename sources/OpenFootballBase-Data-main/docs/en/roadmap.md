# Roadmap

[Français](../fr/roadmap.md)

What is done, what is decided, what remains an idea. Underlying decisions are in [spec.md](spec.md); what has been published is in [changelog.md](changelog.md); the state of the data is in [PROGRESS.md](../../PROGRESS.md).
Last update: 2026-12-08. Size: **S** (a few hours), **M** (one to two days), **L** (more, or several workstreams).

## Done recently

- 21 leagues with squads (first and second divisions of 5 countries, Belgium, Portugal, Netherlands, Türkiye, Switzerland, Norway, Russia, MLS, Saudi Arabia, Brazil, Argentina), mostly from 2000.
- National teams, coaches, league names and logos by season; **club map** on the website.
- The website and the data now live in two repositories.
- **20 countries in "list only" mode** (league and clubs per season; squads for 2026/27 only): Mexico, Japan, Australia, China, South Korea, Colombia, Ecuador, Chile, Egypt, Peru, Morocco, South Africa, Qatar, United Arab Emirates, Paraguay, Uruguay, Bolivia, Algeria, Vietnam, Tunisia.
- European cups: participants and squads (Champions League, Europa League, Conference League); **Copa Libertadores, CAF and AFC Champions Leagues: participants** since 2010.
- Site: club and squad on one page, movements from one season to the next, dashboard per league, Players section, coverage heat map, career timeline, CSV download, Competitions page grouped by confederation.
- **Rebuild a DuckDB database from a release**: `openfootball restore-db` ([guide](restoring-a-database.md)), with SHA-256 verification.
- Current-season update (transfer window): `tools/refresh.sh --fresh` ([guide](update-current-season.md)).
- **Hardening**: CSP, integrity hashes for the query engine, deployment by tag, pinned actions, Dependabot, secret scanning ([security.md](security.md)).
- **Bilingual documentation** (French / English), releases named `Data X.Y.Z`.

## Decided, in this order

1. **Honours: competition winners, club honours, honours on each competition page.** **Done** (Data 1.15.0): Wikidata "winner" for 69 competitions, 3,730 winners; seasons without a recorded winner are absent.
2. **Players' titles, derived from squads** (an approximation, to be displayed as such). **Done** (Data 1.16.0), with the Ballon d'Or rankings since 2000.
3. **Stats per player, season and competition**, from the "Career statistics" tables of Wikipedia pages (partial coverage). **Done** (`stats` command, `stat_club` and `stat_national` tables).

Detail: [spec.md](spec.md), "Honours and statistics".

## Ideas

### Data

- **Match results, standings per season and per matchday.** *Data and page in place* (`matches` command, `match`, `match_goal`, `match_lineup`, `match_card` tables, 164,000 matches: 26 championships since 2010, Champions League, World Cups, Euros, Club World Cup, Libertadores, `world`, national teams since 1872; "Results" tab with computed standings; audit check computed champion vs honours); a "National teams" view and a page for the `OF:*` competitions inside Competitions (a "World" section for intercontinental ones), Club World Cup and Libertadores attached to their own competitions, club aliases (`CLUB_ALIASES`, 463 matches of our championships remain without a club: clubs absent from our database) and linking goalscorers, line-ups and cards to the club's squad players (unique name only: ≈ 90% of line-ups) are done; *Current season: scores completed every Monday from Wikipedia (9 first divisions, 3 matrix formats: en "Sports table", es "football results", fr "Foot résultat").* **remaining**: `players` and `leagues` repositories (not imported: matching by name, homonym risk), national-team line-ups (no national squad in our data), linking players without a QID after restoring a release. First write-up, for reference: Envisaged source: the open [openfootball](https://github.com/openfootball) repositories (public domain, CC0). **A decision is needed before anything**: so far the product has a single source rule (Wikipedia + Wikidata); adding a third source changes it and must be written into the spec (attribution, licence check of each repository). Work: reader of the text format, matching of club names with ours, computing standings (points, goal difference, tie-break rules specific to each league), a "Standings" page with matchday choice. Coverage to be measured (big leagues mostly). **L.**
- **Squads for the 20 list-only countries**: flip `squads = true` country by country and run `backfill` (page availability varies a lot). **M** per group of countries. *Probe (2026-11-16): English club-season pages exist for only 2 of 80 sampled 2000-2010 gaps, so the expected yield is low; the remaining gaps are clubs of countries without a scope.*
- **A site without DuckDB-WASM** (pre-computed static JSON): see [spec.md](spec.md), "Later leads". Useful for the iOS application too, and it would remove the 35 MB engine download. **L.**

### Site

- **Game: guess a player from his career.** The career timeline already exists: show the clubs (logos, years, loans) without the name, and guess with progressive hints (position, nationality, age, number) and six tries. One player per day, drawn deterministically from the date (no server), result shareable without an account. Points of attention: choose a set of well-known players (number of Wikipedia languages, ≥ 5 clubs), do not let the name leak into the page before the answer, input with suggestions limited to the players in the database. **M.**
- **Going public: Google indexing and visit statistics.** Today's addresses are of the form `/#/en/player/…`, and search engines ignore everything after the `#`: only the home page would be indexed. Needed: real addresses (routing without `#`), pre-generated pages for the main clubs, competitions, countries and popular players, a `sitemap.xml`, and registration in Google Search Console (free, also gives the queries that bring visitors). Visit statistics: GitHub Pages provides none; a cookie-free counter (GoatCounter, Plausible, Umami or Cloudflare Web Analytics) avoids a consent banner, and its script must be allowed in the content security policy injected at build. Hosting: GitHub Pages is enough to launch (about 1 GB of site, 100 GB of traffic a month); a domain name of our own keeps the freedom to move later, for example to Cloudflare Pages if traffic grows. **M–L.**
- **Faster start-up**: the first visit downloads the query engine (≈ 5 MB) and reads the metadata of ~45 Parquet files; fewer, larger files or an index file would cut the number of requests. **M.**

### Project

- **iOS application.** Probably in SwiftUI, reading a lightweight data file published with every release (for example a SQLite export, simpler to embed than Parquet): offline, search, club and player pages. Depends on the split into two repositories and the choice of data format. **L.**
- **Weekly refresh on a server (script and cron done, see [weekly-refresh.md](weekly-refresh.md); a `systemd` timer remains).** A `systemd` timer on an Ubuntu server that, once a week, restores the database from the latest data release, re-reads the pages of the players in the current squads (infobox careers and "Career statistics" tables, only when the page revision changed), reconciles, exports and prepares a new release (as a draft first, automatic later). To address: targeted refresh options for `careers` and `stats`, a lock against concurrent runs, a backup before each run, a consistency guard before publishing (`--previous`), a minimal-scope GitHub token kept outside the repository. **M.**
- **This roadmap**: kept up to date at every milestone.
