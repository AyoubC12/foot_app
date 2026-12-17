# OpenFootballBase — data dictionary

Football club squads by season, built **only** from Wikipedia (CC BY-SA 4.0) and Wikidata (CC0).
This file describes the Parquet files of this release; it is generated at export time, from the files themselves.
[Version française : `SCHEMA.fr.md`](../fr/data-model.md).

## Layout of a release

- `manifest.json` — **entry point**: date, schema version, and for each file its path, row count and SHA-256 fingerprint.
- One file **per season** for `squad` and `club_season`; one file per table for the others.
- File names contain the first 8 characters of their fingerprint: `squad/2025-26.8fdfe5a8.parquet`. A file whose content does not change keeps its name (browser cache, comparison between releases).
- `frozen` seasons are immutable; the `open` season (the current one) changes at each release.

```json
{ "format": 1, "schema_version": 9, "generated_at": "…",
  "seasons": { "2025/26": { "status": "…", "content_hash": null,
      "coverage": { "club_seasons": 96, "with_squad": 96, "known_gaps": 0 },
      "files": { "squad": { "path": "squad/…parquet", "rows": 2956, "sha256": "…" },
                 "club_season": { "path": "club_season/…parquet", "rows": 96, "sha256": "…" } } } },
  "tables": { "club": { "path": "club/…parquet", "rows": 42857, "sha256": "…" } } }
```

## Reading the data

```sql
-- DuckDB: every squad, every season (the files have different names: use a glob)
SELECT * FROM read_parquet('squad/*.parquet', union_by_name = true) WHERE club = 'Olympique de Marseille';
```

## Relational schema (join keys)

```
country.code ──< competition.country_code
competition.code ──< squad.competition, club_season.competition
club.wikipedia_title ──< squad.club, club_season.club        (club.has_squads = true)
club.wikidata_qid ──< career.club_qid
season.label ──< squad.season, club_season.season, known_gap.season
squad.player_qid ──< career.player_qid, national.player_qid, birth.player_qid
(club|player QID) ──< entity_wiki.qid
```

**A player's identity** is his Wikidata QID (`player_qid`). When it is empty (unidentified player), the fallback key is
`'name:' || player`; two unidentified namesakes cannot then be told apart.

## What to know before using the data

- **A squad is the union of several pages**: every language of the country is read and merged (`squad_source`, `squad.listed_in`) to be as complete as possible; a player may come from a page older or newer than the main one.
- **A squad is a snapshot**: the list published on the Wikipedia page at its update date, not the list of every player of the season. A player who joined or left mid-season may be missing.
- **In-season movements**: `stint = arrived_mid / left_mid` (with `stint_date`) read from the transfer tables of the **English** pages; club-seasons whose English page has no usable table stay `unknown`. A player who left mid-season is in his former club's squad (`left_mid`) and in his new club's (`arrived_mid`).
- **Loans**: a player loaned elsewhere (`loan_out`) is not in his parent club's squad; he is in the host club's (`stint = 'loan_in'`).
- **Career and caps** (appearances, goals): published as is from the Wikipedia infoboxes, **unverified**, and they may differ from one language to another.
- **Gaps**: squads that cannot be found are listed in `known_gap`; the other club-seasons without a squad have not been examined yet (`club_season.players = 0` with no reason).
- **Scripts**: stadium, league and city names in a non-Latin script are replaced by their English Wikidata label (empty if none exists).
- **Logos**: images hosted by Wikimedia, often non-free; use them for illustration only.
- **Ages**: compute from `birth` only if `precision = 11`.
- Licences: Wikipedia text CC BY-SA 4.0 (attribution: the source page is given by `source_title` / `source_revid`), Wikidata CC0.


## Tables

### `squad`

A club's squad for one season: **one row = one player in a club's squad that season**. One file per season (`squad/<season>.<sha8>.parquet`). Players loaned out elsewhere (`loan_out`) are not listed.

- Files : 27 files (one per season), e.g. `squad/2026-27.0ee0b822.parquet` — **322 108 rows**
- Key : (season, club, player_qid or player)

| Column | Type | Description |
|---|---|---|
| `season` | VARCHAR | Season, formatted `2025/26` (= `season.label`). |
| `competition` | VARCHAR | League code, e.g. `FRA-L1` (= `competition.code`). |
| `club` | VARCHAR | Title of the club's English Wikipedia page (= `club.wikipedia_title`). |
| `player` | VARCHAR | Player name as published on the source page. |
| `player_qid` | VARCHAR | Player's Wikidata QID. **Empty if the player could not be identified**: his identity is then his name alone (fallback key: `'name:' || player`). |
| `link_lang` | VARCHAR | Language of the player's Wikipedia page cited on the source page (`en`, `it`…). Empty for pages without links (fr, es). |
| `link_title` | VARCHAR | Title of that Wikipedia page of the player. |
| `shirt_number` | INTEGER | Shirt number (0 to 99). Empty if absent from the source. |
| `position` | VARCHAR | Position: `GK` goalkeeper, `DF` defender, `MF` midfielder, `FW` forward. Empty if not stated. |
| `nationality` | VARCHAR | Nationality as published (free text, in the page's language: `France`, `España`, `IRL`…). |
| `nat_flag` | VARCHAR | Flag code (flag-icons: `fr`, `gb-eng`, `ie`…) derived from the nationality; empty if not recognised. |
| `stint` | VARCHAR | Status at the club: `unknown` (nothing specific), `arrived_mid` (joined during the season), `left_mid` (left during the season: he played for the club before), `loan_in` (loaned **to** this club). Players loaned elsewhere (`loan_out`) are not exported. Movements come from the "Transfers" tables of the English pages. |
| `confidence` | VARCHAR | Level of evidence: `attested` = cited in the squad published on the source page. |
| `source` | VARCHAR | Origin of the row: `wikipedia_season` ("club season" page). |
| `source_section` | VARCHAR | Title of the section or table of the page where the player was read. |
| `listed_in` | VARCHAR | Languages of the pages that list this player, by priority (`fr,it`: cited by the French and the Italian page). A player cited by several pages is better attested. |
| `stint_date` | VARCHAR | Date of the movement (`YYYY-MM-DD`) for `arrived_mid`, `left_mid` or a loan; empty if the page gives no date. |
| `stint_window` | VARCHAR | Transfer window (`winter`, `summer`) when the page names it without an exact date. |
| `stint_other_club` | VARCHAR | Club he comes from (`arrived_mid`, `loan_in`) or goes to (`left_mid`), as written on the page. |
| `source_lang` | VARCHAR | Language of the **main** source page of the squad (`en`, `fr`, `it`, `es`): the country's own language first. |
| `source_title` | VARCHAR | Title of that main page. |
| `source_revid` | BIGINT | Wikipedia revision number that was read (to retrieve the exact version). |

### `club_season`

One row = **a club in a league for one season** (with or without a squad). One file per season (`club_season/<season>.<sha8>.parquet`).

- Files : 27 files (one per season), e.g. `club_season/2026-27.2e82f49b.parquet` — **26 674 rows**
- Key : (season, club)

| Column | Type | Description |
|---|---|---|
| `season` | VARCHAR | Season, `2025/26`. |
| `competition` | VARCHAR | League code (`competition.code`). |
| `club` | VARCHAR | Title of the club's English Wikipedia page (`club.wikipedia_title`). |
| `source_lang` | VARCHAR | Language of the **main** page whose squad was read; empty if no squad could be established. The other pages used are in `squad_source`. |
| `source_title` | VARCHAR | Title of that main page. |
| `source_revid` | BIGINT | Wikipedia revision that was read. |
| `players` | BIGINT | Number of players in `squad` for this club and season (0 = no squad). |
| `known_gap_reason` | VARCHAR | If the squad is missing and the gap was validated by hand: the reason. Otherwise empty. |

### `squad_source`

The "club season" pages whose **union** makes the squad: a squad is read from every language of the country (the country's language first, then English, Italian…) to be as complete as possible. **One row = one page used.**

- Files : `squad_source/squad_source.b3213159.parquet` — **13 907 rows**
- Key : (season, club, source_lang)

| Column | Type | Description |
|---|---|---|
| `season` | VARCHAR | Season, `2025/26`. |
| `competition` | VARCHAR | League code. |
| `club` | VARCHAR | Title of the club's Wikipedia page. |
| `rank` | INTEGER | Priority of the source: 1 = main source (the one in `club_season.source_*`). |
| `source_lang` | VARCHAR | Language of the page. |
| `source_title` | VARCHAR | Title of the page. |
| `source_revid` | BIGINT | Wikipedia revision that was read. |
| `players_read` | INTEGER | Players of the main squad read from this page (and found in the merged squad). |
| `players_added` | INTEGER | Players this page adds that no higher-priority source had. |

### `club`

Every known football club (≈ 43,000, source: Wikidata). `has_squads` tells the clubs whose squads we have.

- Files : `club/club.46f7db87.parquet` — **43 637 rows**
- Key : wikidata_qid (wikipedia_title is also unique when present)

| Column | Type | Description |
|---|---|---|
| `wikidata_qid` | VARCHAR | The club's Wikidata identifier (e.g. `Q483020`). |
| `wikipedia_title` | VARCHAR | Title of the English Wikipedia page; empty if the club has none. |
| `name_en` | VARCHAR | English name (Wikidata label). |
| `name_fr` | VARCHAR | French name (Wikidata label). |
| `name_local` | VARCHAR | Name in the club's language; replaced by the English name if it is in a non-Latin script. |
| `nickname` | VARCHAR | Nickname; hidden if in a non-Latin script. |
| `category` | VARCHAR | Wikidata category (men, women, youth…). |
| `country_code` | VARCHAR | Internal country code (`ENG`, `FRA`, `ITA`, `ESP`, `DEU`) — **only for clubs with squads** (= `country.code`). |
| `country_iso` | VARCHAR | ISO 3166-1 alpha-2 country code, upper case (`FR`). |
| `country` | VARCHAR | Country name as published by Wikidata. |
| `city` | VARCHAR | City; English label if the published name is in a non-Latin script, empty if none exists or if the known headquarters is a facility. |
| `stadium` | VARCHAR | Stadium; same rule as `city`. |
| `stadium_capacity` | INTEGER | Stadium capacity (seats). |
| `division` | INTEGER | Current level in the pyramid (1 = top flight). |
| `league` | VARCHAR | Current league; same rule as `city`. |
| `founded` | VARCHAR | Foundation date: full ISO date or year only, as published. |
| `colors` | VARCHAR | Colour names, separated by ` | `. |
| `colors_hex` | VARCHAR | Colours in hexadecimal (`#0B61AC`), separated by ` | ` (same order as `colors`). |
| `website` | VARCHAR | Official website. |
| `logo_url` | VARCHAR | Logo thumbnail read from the infobox of the English Wikipedia page (hosted by Wikimedia). Many are **non-free** (fair use): see `logo_license`. |
| `logo_license` | VARCHAR | Licence of the logo file (`CC BY-SA`, `Public domain`, `non-free`…). |
| `logo_commons_url` | VARCHAR | Free logo on Wikimedia Commons, used as a fallback. |
| `wikipedia_en_url` | VARCHAR | URL of the English Wikipedia page. |
| `wikipedia_local_url` | VARCHAR | URL of the Wikipedia page in the club's language. |
| `wikipedia_count` | INTEGER | Number of language versions of the Wikipedia page: a notability indicator. |
| `lon` | DOUBLE | Longitude (WGS 84). |
| `lat` | DOUBLE | Latitude (WGS 84). |
| `transfermarkt_id` | VARCHAR | The club's Transfermarkt identifier (link only: no Transfermarkt data is used). |
| `fbref_id` | VARCHAR | FBref identifier (link only). |
| `worldfootball_id` | VARCHAR | WorldFootball identifier (link only). |
| `has_squads` | BOOLEAN | True if the club has at least one squad in `club_season`. |

### `competition`

The competitions covered: leagues in scope, partial leagues of countries outside the scope, and cups (`UEFA-CL`, `CONMEBOL-CL`…).

- Files : `competition/competition.4d0f257c.parquet` — **151 rows**
- Key : code

| Column | Type | Description |
|---|---|---|
| `code` | VARCHAR | League code: `<COUNTRY>-<ABBREVIATION>`, e.g. `FRA-L1`. |
| `name_en` | VARCHAR | English name. |
| `name_fr` | VARCHAR | French name. |
| `country_code` | VARCHAR | The league's country (`country.code`). |
| `level` | INTEGER | Level in the pyramid (1 = first division). 5: domestic cup or supercup (no club or squad per season, only a list of winners). |
| `wikidata_qid` | VARCHAR | The league's Wikidata QID, when known. |
| `wikipedia_title` | VARCHAR | Title of the league's English Wikipedia page. |
| `logo_url` | VARCHAR | League logo thumbnail read from the infobox of its Wikipedia page (hosted by Wikimedia). Often **non-free**: see `logo_license`. |
| `logo_license` | VARCHAR | Licence of the logo file (`Public domain`, `Fair use`…). |

### `competition_brand`

Sponsored name and logo of a league by season (list taken by hand from Wikipedia). A season outside every period keeps the name and logo of `competition`.

- Files : `competition_brand/competition_brand.3d9b588f.parquet` — **87 rows**
- Key : (code, from_year)

| Column | Type | Description |
|---|---|---|
| `code` | VARCHAR | Competition code (`competition.code`). |
| `from_year` | INTEGER | Start year of the first season of the period. |
| `to_year` | INTEGER | Start year of the last season; empty for the current period. |
| `name` | VARCHAR | Name used during the period; empty: the usual name. |
| `logo_url` | VARCHAR | Logo of the period; empty: no known logo (the site then shows the next known one). |
| `logo_license` | VARCHAR | Licence of the file. |
| `source_lang` | VARCHAR | Language of the wiki hosting the file. |
| `source_file` | VARCHAR | File name on that wiki. |

### `country`

The countries covered by `competition`.

- Files : `country/country.c2d43633.parquet` — **116 rows**
- Key : code

| Column | Type | Description |
|---|---|---|
| `code` | VARCHAR | Internal 3-letter code (`FRA`, `ENG`…). |
| `name_en` | VARCHAR | English name. |
| `name_fr` | VARCHAR | French name. |
| `flag` | VARCHAR | flag-icons code (`fr`, `gb-eng`). |

### `season`

The seasons present and their state.

- Files : `season/season.a28d16c4.parquet` — **27 rows**
- Key : label

| Column | Type | Description |
|---|---|---|
| `label` | VARCHAR | Season, `2025/26`. |
| `start_year` | INTEGER | Start year (2025 for 2025/26). |
| `status` | VARCHAR | `open` = current season (may change at each release), `backfill` = over but not frozen, `frozen` = frozen (immutable). |
| `content_hash` | VARCHAR | Content fingerprint, set only for a frozen season: `verify-release` rejects any release that changes it. |

### `competition_club`

Clubs taking part in a competition, by season: the league's clubs (from `club_season`) **and** those that take part in addition to their league (continental cups, table `competition_entry`).

- Files : `competition_club/competition_club.2f494ccb.parquet` — **30 184 rows**
- Key : (season, competition, club)

| Column | Type | Description |
|---|---|---|
| `season` | VARCHAR | Season, `2025/26`. |
| `competition` | VARCHAR | Competition code (`UEFA-CL`, `ENG-PL`…), key of `competition.code`. |
| `club` | VARCHAR | Title of the club's Wikipedia page, key of `club.wikipedia_title`. |

### `known_gap`

Squads that cannot be found and whose absence was **explicitly validated** (the source does not exist).

- Files : `known_gap/known_gap.2e22296a.parquet` — **1 006 rows**
- Key : (season, club)

| Column | Type | Description |
|---|---|---|
| `season` | VARCHAR | Season, `2012/13`. |
| `club` | VARCHAR | Title of the club's Wikipedia page. |
| `reason` | VARCHAR | Reason for the gap (e.g. "page missing"). |

### `career`

A player's senior career, read from the infobox of his **English** Wikipedia page, completed by the infoboxes of his French, German, Italian, Portuguese, Spanish, Dutch and Turkish pages (`careers-i18n`): **one row = one spell at a club**. The English page is the base; another language only replaces a row's appearances and goals by higher, plausible figures (one page counts every competition, another the league only) and fills the missing ones, and never adds a row to an existing career. A player with no English career receives the one of the best foreign page.

- Files : `career/career.fd353502.parquet` — **511 479 rows**
- Key : (player_qid or player, seq)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID (join key with `squad.player_qid`). |
| `player` | VARCHAR | Player name (fallback key: `'name:' || player` when `player_qid` is empty). |
| `seq` | INTEGER | Rank of the spell in the infobox (1, 2, 3…). |
| `start_year` | INTEGER | Start year of the spell. |
| `end_year` | INTEGER | End year; **empty = ongoing or unknown**. |
| `years_raw` | VARCHAR | Years as published (`2015–2021`). |
| `club_name` | VARCHAR | Club name as published in the infobox. |
| `club_link` | VARCHAR | Title of the cited club's Wikipedia page (may be a redirect). |
| `club_qid` | VARCHAR | Club's Wikidata QID, resolved from `club_link` (= `club.wikidata_qid`); empty if not found. |
| `loan` | BOOLEAN | True if the spell is a loan (arrow `→` or `(loan)` in the infobox). |
| `apps` | INTEGER | Appearances, **as published by Wikipedia, unverified**. |
| `goals` | INTEGER | Goals, **as published by Wikipedia, unverified**. |
| `source_lang` | VARCHAR | Language of the page the row's figures come from (`en`, or `fr`, `de`, `it`, `pt` when that page gave fuller figures or the only career). |
| `source_title` | VARCHAR | Title of that page. |
| `source_revid` | BIGINT | Wikipedia revision that was read. |

### `national`

National-team appearances (youth included), read from the infobox: **one row = one team**. Completed like `career` (`careers-i18n`): the highest plausible number of caps and goals is kept; a player with no English caps receives the rows of the best foreign page.

- Files : `national/national.fddaf8b6.parquet` — **97 079 rows**
- Key : (player_qid or player, seq)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID. |
| `player` | VARCHAR | Player name. |
| `seq` | INTEGER | Rank in the infobox. |
| `years_raw` | VARCHAR | Years as published. |
| `team_name` | VARCHAR | Team: `France`, `France U21`… |
| `team_link` | VARCHAR | Title of the team's Wikipedia page. |
| `caps` | INTEGER | Caps, **as published, unverified**. |
| `goals` | INTEGER | International goals, **as published, unverified**. |

### `stat_club`

Career statistics **by club, season and competition**, read from the player's English Wikipedia page completed season by season from the Italian, Spanish and French pages (see `stat_source`) (players of Champions League clubs from the 7 major countries, since 2010), then consolidated with the "club season" pages (`club_page_stat`): a missing value is filled, a block that is behind moves forward, a missing season is added, nothing is lowered. **One row = one club, one season, one competition group.** Values **as published, unverified**; an empty cell or "—" is empty, not zero.

- Files : `stat_club/stat_club.2ffd1d51.parquet` — **989 514 rows**
- Key : (player_qid or player, seq)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID. |
| `player` | VARCHAR | Player name (key fallback: `'name:' || player`). |
| `seq` | INTEGER | Rank in the table. |
| `club` | VARCHAR | Club, as written. |
| `club_link` | VARCHAR | Title of the club's Wikipedia page. |
| `club_qid` | VARCHAR | Club's Wikidata QID, when known. |
| `season` | VARCHAR | Season `2008–09`, or the year alone (`2022`) for a calendar-year league. |
| `division` | VARCHAR | Division, as written. |
| `competition_group` | VARCHAR | Competition group: `League`, `National cup`, `League cup`, `Continental` (or `Europe`), `Other`. |
| `apps` | INTEGER | Appearances. |
| `goals` | INTEGER | Goals. |
| `assists` | INTEGER | Assists, when the page gives them. |

### `club_page_stat`

Matches, goals and assists per player read from the "club season" Wikipedia pages (en, it, fr, es, de) of the five big leagues, since 2010. Second source of `stat_club`, which consolidates them; published here as read.

- Files : `club_page_stat/club_page_stat.0fc5fe7c.parquet` — **71 346 rows**
- Key : (player_qid or player, club, season, competition_group)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Wikidata QID of the player. |
| `player` | VARCHAR | Player name (fallback key: `'name:' || player`). |
| `club` | VARCHAR | Title of the club's English Wikipedia page (same key as the `club` table). |
| `season` | VARCHAR | Season `2025/26`. |
| `competition_group` | VARCHAR | `League`, `National cup`, `League cup`, `Continental` or `Other`. |
| `apps` | INTEGER | Matches played. |
| `goals` | INTEGER | Goals; empty for a goalkeeper (the page gives goals conceded) or when the page doesn't say. |
| `assists` | INTEGER | Assists, when the page gives them. |
| `source_lang` | VARCHAR | Language of the page read. |
| `source_title` | VARCHAR | Title of the page read. |

### `stat_national`

National-team statistics **by team and year**, read from the "Career statistics" section (same scope as `stat_club`). Values **as published, unverified**.

- Files : `stat_national/stat_national.2e656ffe.parquet` — **51 685 rows**
- Key : (player_qid or player, seq)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID. |
| `player` | VARCHAR | Player name. |
| `seq` | INTEGER | Rank in the table. |
| `team` | VARCHAR | Team: `France`, `Portugal U21`… |
| `team_link` | VARCHAR | Title of the team's Wikipedia page. |
| `year` | VARCHAR | Year (`2014`) or period (`2014–15`). |
| `competition_group` | VARCHAR | `Competitive`, `Friendly`, or `Total` when the page does not split them. |
| `apps` | INTEGER | Caps. |
| `goals` | INTEGER | International goals. |

### `stat_source`

Provenance of the statistics: the pages read for each player (one row per contributing page; a player without a table keeps one row).

- Files : `stat_source/stat_source.470a8829.parquet` — **57 049 rows**
- Key : (player_qid or player, source_lang)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID. |
| `player` | VARCHAR | Player name. |
| `source_title` | VARCHAR | Title of the Wikipedia page read. |
| `source_revid` | BIGINT | Revision read. |
| `club_rows` | INTEGER | Rows read into `stat_club`. |
| `national_rows` | INTEGER | Rows read into `stat_national`. |
| `source_lang` | VARCHAR | Language of that page (`en`, `it`, `es`, `fr`): one row per page contributing to the player's statistics. |

### `winner`

Honours: the winner of each season of a competition, from Wikidata (one row per winner; joint winners give two rows).

- Files : `winner/winner.f81265ab.parquet` — **5 642 rows**
- Key : (competition, season_start, winner_qid)

| Column | Type | Description |
|---|---|---|
| `competition` | VARCHAR | Competition code (`FRA-L1`, `UEFA-CL`…). |
| `season_start` | INTEGER | Start year of the season (`2003` for 2003/04; the calendar year for a league played over one year). |
| `winner_name` | VARCHAR | English Wikidata label of the winner. |
| `winner_qid` | VARCHAR | Wikidata QID of the winner. |
| `club` | VARCHAR | Title of the club's Wikipedia page in `club` when the winner is there; empty otherwise. |
| `season_qid` | VARCHAR | Wikidata QID of the season (the row's source). |

### `player_rating`

A player's card, recomputed by `ratings`: `tier` (blue, bronze, silver, gold, platinum), `rating` (45 to 99), `position`, `apps`, `goals`, `assists`, `caps` (senior caps), `titles` (club titles from the listed squads plus national titles), and the point blocks: `stats_pts` (0 to 40, ranked against players of the same position and birth decade; goals and assists ignored for goalkeepers and defenders), `caps_pts` (0 to 15: caps weighted by the national team's strength from its FIFA rank, so 60 caps with a top-10 team outweigh 130 with a team ranked 150th), `titles_pts` (0 to 40: club titles, at most 30, and national titles: World Cup 20, continental tournaments 8) and `awards_pts` (individual awards, uncapped; only they open platinum). Market level also counts, with no column of its own: up to 30 points from the player's best rank of estimated value (`player_value`) among all players of a season (the rank, not the euros); together with stats and caps it opens silver and gold without honours (`values` recomputes the cards). Published as table `player_rating`.

### `player_value`

Estimated value of a player for one season, recomputed by `values` (key: `player_id`, `season`). `value_eur` is the euro estimate of the player's market value at the end of the season (season t is the "recent" one, t-1 the "previous" one). The model is calibrated locally on Transfermarkt market values (dcaribou's "player-scores" dataset, neither redistributed nor copied into the database; method and scripts in `scripts/calibrate_value/`): a regression of the log value on the sporting level of the matches (league strength, from the UEFA country ranking, or the FIFA rank of the national team outside Europe, times the division weight), matches, goals and assists per match, age (hinged curve: decline after 27 then 31), position, the club's presence in European cups over five years, caps, titles and awards, fame (number of Wikipedia language editions of the player's page, table `player_sitelinks` filled by `sitelinks`), club depth (average fame of its 20 most used players), with a per-season effect (market inflation), a cubic recalibration extended as a straight line at both ends, a position gap for high values (defenders and goalkeepers are undervalued at equal stats), then a **club-season effect** (mean gap between the market and the model, weighted by value and shrunk: the market pays for the club that the variables do not see; file `openfootball/data/club_value_effect.csv`, one row per club and season, produced by `scripts/calibrate_value/`; seasons after 2025 reuse the 2025 effect). The current season builds on the previous one (pooled matches, capped at 45). Last, **real transfer fees anchor the estimate** (table `transfer`, euro fees only): for each priced transfer of a linked player, the gap between the fee and the model's value at the window moves the player's values by a weight that fades with time (summer: 0.38 for the season just before the move, then 0.20, 0.14, 0.12, 0.08, 0.05; winter: 0.31 for the window's season, then 0.12 to 0.07; weights measured by regression on Transfermarkt, gap capped at a factor 4.5); the calibration scripts read the variables before this step. On the 3,155 player-seasons above EUR 20M that it moves, the error against Transfermarkt falls by about 9% (RMSE of the log), by 2% over all the rows it touches. On a test sample (20% of players, never seen when fitting): median error of a factor 1.5 (1.4 for players above EUR 30M). **Order of magnitude, not a transfer fee**: the top of the scale is compressed (the model predicts a median: it is raised slightly for small values so that a squad total is not underestimated; very high values remain uncertain), and the database has transfer fees only when Wikipedia's lists give them (mostly England, Spain, Italy), no contract length or minutes played. Floor EUR 50,000, ceiling EUR 200M. `value_index` (1 to 100) is the same value on a logarithmic scale (100 = EUR 200M). Limits: UEFA ranking, caps and honours are today's; the current season is partial; the season effect after 2025 is 2025's. Columns: `age` (end of season), `position`, `international`, `level_recent`, `apps_recent`, `goals_recent`, `club_europe`, `score` (log of the value). Table `uefa_country_coefficient`: the UEFA ranking read by `uefa-ranking`.

### `transfer`

Transfers and loans read from Wikipedia's transfer lists (one page per window and country, for England, France, Spain, Germany, Italy, Belgium, the Netherlands, Portugal, Switzerland, Austria, Scotland, Greece, Turkey, Russia, Ukraine, Poland, Qatar, China, Brazil, Argentina and Mexico), written by `transfer-lists` (key: `season`, `transfer_window`, `country`, `source_title`, `player_name`, `from_club`, `to_club`). Unlike the club-season pages, a list covers every move between the clubs it lists, and **gives the price when the page does** (`fee_amount` and `fee_currency` as published, `fee_eur` converted at the average rate of the year: approximate, an order of magnitude only). Fees mostly exist for England (about 10 % of the rows), Spain, Italy, the Netherlands, Portugal, Scotland and Turkey; the French, German, Belgian, Russian, Ukrainian, Polish, Swiss, Austrian, Chinese, Mexican, Argentine and Qatari lists almost never give one, nor a date. A move read in two lists (out of one club, into the other) is one row. `player_qid`, `from_link` and `to_link` tie the row to the `squad`, `career` and `club` tables. `kind` is `transfer` or `loan`; loan returns, retirements and contract ends are not rows. The data dictionary (`SCHEMA.md`) describes each column.

### `award`

Individual awards: the ranking of every Ballon d'Or edition (since 1956), the winners (and rankings when the page gives them) of the other awards, and the “teams of the year” (one row per player), from Wikipedia pages.

- Files : `award/award.e18a6e69.parquet` — **609 rows**
- Key : (award, year, rank, player_name)

| Column | Type | Description |
|---|---|---|
| `award` | VARCHAR | Award (`BALLON_DOR`, `FIFA_WORLD_PLAYER`, `FIFA_BEST`, `UEFA_BEST_PLAYER`, `GOLDEN_SHOE`, `AFRICAN_FOOTBALLER_FF`, `AFRICAN_FOOTBALLER_CAF`, `SOUTH_AMERICAN_EL_MUNDO`, `SOUTH_AMERICAN_EL_PAIS`, `GOLDEN_BOY`, `KOPA`, `YASHIN`, `GERD_MULLER`, `PFA_PLAYERS`, `FWA`, `UCL_PLAYER`, `UCL_YOUNG_PLAYER`, `UCL_GOALKEEPER`, `UCL_DEFENDER`, `UCL_MIDFIELDER`, `UCL_FORWARD`, `UEFA_TEAM_OF_THE_YEAR`, `FIFPRO_WORLD_XI`). Season-based awards are dated by the year the season ends. |
| `year` | INTEGER | Edition year (of the ceremony, or the end of the season). |
| `rank` | INTEGER | Rank (1 = winner; several winners when tied). Some editions only give the podium. For a “team of the year”, the order of the list: goalkeeper, defenders, midfielders, forwards. |
| `player_name` | VARCHAR | Player name. |
| `player_qid` | VARCHAR | Wikidata QID of the player (join key with `squad.player_qid`); empty if his page has no item. |
| `club_name` | VARCHAR | Club at the time of the edition, as written on the page. |
| `club` | VARCHAR | Title of the club's Wikipedia page in `club` when it is there; empty otherwise. |
| `points` | INTEGER | Points received; empty when the page does not give them. |

### `national_title`

National-team titles: for each edition of a national-team competition (World Cup, Euro, Copa América, Africa Cup of Nations, Asian Cup, Gold Cup, Confederations Cup), the players of the winning team, from the edition's squads page on Wikipedia. A listed player may not have played.

- Files : `national_title/national_title.f8610ca9.parquet` — **2 975 rows**
- Key : (competition, year, player_name)

| Column | Type | Description |
|---|---|---|
| `competition` | VARCHAR | `WORLD_CUP`, `EURO`, `COPA_AMERICA`, `AFCON`, `ASIAN_CUP`, `GOLD_CUP` or `CONFEDERATIONS_CUP`. |
| `year` | INTEGER | Edition year. |
| `team` | VARCHAR | Winning team (English name). |
| `player_name` | VARCHAR | Player name. |
| `player_qid` | VARCHAR | Wikidata QID of the player (join key with `squad.player_qid`); empty if his page has no item. |
| `shirt_number` | INTEGER | Shirt number in the list; empty if not given. |
| `position` | VARCHAR | Position written in the list (`GK`, `DF`, `MF`, `FW`). |

### `coach`

Coaches: one tenure per row (a coach of a club between two dates), from the Wikidata "head coach" property. Tenures without a start date are not published; caretaker coaches appear like the others.

- Files : `coach/coach.2c6f10d8.parquet` — **8 710 rows**
- Key : (club, coach_qid, start_date)

| Column | Type | Description |
|---|---|---|
| `club` | VARCHAR | Title of the club's Wikipedia page in `club`. |
| `coach_qid` | VARCHAR | Wikidata QID of the coach (join key with `squad.player_qid` when he was also a player in our database). |
| `coach_name` | VARCHAR | Coach name (Wikidata label). |
| `start_date` | DATE | Start of the tenure. |
| `end_date` | DATE | End of the tenure; empty if the tenure is ongoing or the end is not recorded. |
| `flag` | VARCHAR | Flag code of the coach's country (`fr`, `gb-eng`…), from Wikidata: country for sport (P1532), else citizenship (P27); empty if unknown. Same value on all of his tenures. |

### `coach_profile`

Coach profile (Wikidata): birth and Wikipedia pages, one row per coach of `coach`. Published only when `coaches` has read them.

- Files : `coach_profile/coach_profile.c06af6eb.parquet` — **4 387 rows**
- Key : (coach_qid)

| Column | Type | Description |
|---|---|---|
| `coach_qid` | VARCHAR | Wikidata QID of the coach (join key with `coach.coach_qid`). |
| `birth_date` | DATE | Date of birth, only when Wikidata gives the day. |
| `birth_year` | INTEGER | Year of birth, when Wikidata gives the year only. |
| `birth_place` | VARCHAR | Place of birth (Wikidata English label). |
| `wikipedia_en` | VARCHAR | Title of the English Wikipedia page. |
| `wikipedia_fr` | VARCHAR | Title of the French Wikipedia page. |
| `photo_url` | VARCHAR | Thumbnail (300 px) of the infobox photo, free licences only. |
| `photo_page` | VARCHAR | File page (source of the photo). |
| `photo_license` | VARCHAR | Licence of the file. |
| `photo_author` | VARCHAR | Author of the file. |

### `coach_career`

Coaching career from the infobox of the coach's English Wikipedia page ("Teams managed"): clubs and national teams, assistant roles included, one row per team in the infobox order. Complements `coach` (Wikidata tenures of the clubs with squads).

- Files : `coach_career/coach_career.7f7ca45e.parquet` — **38 052 rows**
- Key : (coach_qid, seq)

| Column | Type | Description |
|---|---|---|
| `coach_qid` | VARCHAR | Wikidata QID of the coach. |
| `seq` | INTEGER | Row rank in the infobox. |
| `start_year` | INTEGER | First year. |
| `end_year` | INTEGER | Last year; empty if ongoing or unknown. |
| `years_raw` | VARCHAR | Years as written in the infobox. |
| `team_name` | VARCHAR | Team coached (clubs, national teams). |
| `team_link` | VARCHAR | Title of the team's Wikipedia page when the infobox links it. |
| `assistant` | BOOLEAN | True for an assistant post ("(assistant)" in the infobox): not the head coach. |

### `match`

Matches: results, fixtures and details (ground, attendance, referee) of the league championships, the Champions League, World Cups, Euros, the Club World Cup, the Libertadores, the `world` repository and national teams since 1872. **Source: the open data of the OpenFootball project (github.com/openfootball, CC0)**, not Wikipedia; coverage depends on the competition (since 2000 for England, mostly recent seasons elsewhere). A match without a score has not been played yet.

- Files : `match/match.020a8702.parquet` — **191 238 rows**
- Key : (match_id)

| Column | Type | Description |
|---|---|---|
| `match_id` | INTEGER | Match identifier (join key with `match_goal`). |
| `competition` | VARCHAR | Our competition code (`ENG-PL`…) or `OF:<key>` when the competition does not exist in our data (`OF:worldcup`, `OF:euro`, `OF:en.3`…). |
| `season` | VARCHAR | Season (`2025/26`) or tournament year (`2022`). |
| `round` | VARCHAR | Matchday or round as written by the source (`Matchday 1`, `Round of 16`). |
| `group_name` | VARCHAR | Group (tournaments). |
| `match_date` | DATE | Match date. |
| `kickoff` | VARCHAR | Kick-off time, local, as written by the source. |
| `home_name` | VARCHAR | Home team, as written by the source. |
| `away_name` | VARCHAR | Away team, as written by the source. |
| `home_club` | VARCHAR | Title of the home club's Wikipedia page in `club`; empty if no club of the competition has that name (and for national teams). |
| `away_club` | VARCHAR | Title of the away club's Wikipedia page in `club`; empty if no club matches (and for national teams). |
| `ft_home` | INTEGER | Home goals at the end of regular time. |
| `ft_away` | INTEGER | Away goals at the end of regular time. |
| `ht_home` | INTEGER | Home goals at half-time. |
| `ht_away` | INTEGER | Away goals at half-time. |
| `et_home` | INTEGER | Home goals after extra time (cumulative). |
| `et_away` | INTEGER | Away goals after extra time (cumulative). |
| `pen_home` | INTEGER | Penalty shoot-out goals scored by the home team. |
| `pen_away` | INTEGER | Penalty shoot-out goals scored by the away team. |
| `ground` | VARCHAR | Ground, as written by the source. |
| `attendance` | INTEGER | Attendance. |
| `referee` | VARCHAR | Main referee. |
| `source_ref` | VARCHAR | File of the OpenFootball repository the row comes from (or the Wikipedia page for a match created from its matrix). |
| `result_source` | VARCHAR | Where the score comes from: empty = the OpenFootball match source; `wikipedia` = the results matrix of the season's Wikipedia page (current season, when OpenFootball lags). On disagreement, the OpenFootball score is kept. |

### `match_competition`

Name of the `OF:*` competitions of `match` (those we do not have as a championship), read from the source file's header; in English.

- Files : `match_competition/match_competition.420f56fa.parquet` — **33 rows**
- Key : (code)

| Column | Type | Description |
|---|---|---|
| `code` | VARCHAR | Code `OF:<key>` as in `match.competition`. |
| `name` | VARCHAR | Competition name, without the year (`FIFA World Cup`, `English League One`). |
| `wikipedia_title` | VARCHAR | Title of the competition's English Wikipedia page; qualifiers reuse the page of the tournament they lead to. Empty for friendlies. |
| `logo_url` | VARCHAR | Logo thumbnail (the infobox `image` field, hosted by Wikimedia); often non-free: see `logo_license`. |
| `logo_license` | VARCHAR | Licence of the logo file, as declared by Wikimedia. |

### `match_goal`

Goalscorers of a match, when the source gives them (World Cups, Euros).

- Files : `match_goal/match_goal.9d38f98b.parquet` — **192 782 rows**
- Key : (match_id, seq)

| Column | Type | Description |
|---|---|---|
| `match_id` | INTEGER | Match (`match.match_id`). |
| `seq` | INTEGER | Rank of the goal in the source's list. |
| `side` | VARCHAR | `home` or `away`: the team the goal counts for (for an own goal, the team that benefits). |
| `player_name` | VARCHAR | Scorer's name, as written by the source. |
| `player_qid` | VARCHAR | Wikidata QID of the player of our database this name was matched to (the club's squad that season, unambiguously); empty otherwise: a name alone designates nobody. |
| `minute` | VARCHAR | Minute (`37`, `90+4`). |
| `kind` | VARCHAR | `goal`, `penalty` or `own_goal`. |

### `match_lineup`

Line-ups of a match, when the source gives them (6 championships: Premier League, Bundesliga, Liga, Serie A, Ligue 1, Austrian Bundesliga, since 2025/26).

- Files : `match_lineup/match_lineup.306978ef.parquet` — **101 443 rows**
- Key : (match_id, side, seq)

| Column | Type | Description |
|---|---|---|
| `match_id` | INTEGER | Match (`match.match_id`). |
| `side` | VARCHAR | `home` or `away`. |
| `seq` | INTEGER | Writing order of the source: the goalkeeper first, then the lines, then the substitutes. |
| `player_name` | VARCHAR | Name as written by the source (the case varies: `MOHAMED SALAH`, `Hugo EKITIKE`); no player key. |
| `player_qid` | VARCHAR | Wikidata QID of the player of our database this name was matched to (the club's squad that season, unambiguously); empty otherwise: a name alone designates nobody. |
| `role` | VARCHAR | `start` (starter) or `sub` (came on during the match). |
| `minute` | VARCHAR | Minute a substitute came on; for a replaced starter, the minute he went off; empty otherwise. |
| `captain` | BOOLEAN | Captain. |

### `match_card`

Cards of a match, when the source gives the detail.

- Files : `match_card/match_card.b9b444f4.parquet` — **118 592 rows**
- Key : (match_id, seq)

| Column | Type | Description |
|---|---|---|
| `match_id` | INTEGER | Match (`match.match_id`). |
| `seq` | INTEGER | Rank in the source's list. |
| `side` | VARCHAR | `home` or `away`: the team of the booked player. |
| `player_name` | VARCHAR | Player, as written by the source. |
| `player_qid` | VARCHAR | Wikidata QID of the player of our database this name was matched to (the club's squad that season, unambiguously); empty otherwise: a name alone designates nobody. |
| `minute` | VARCHAR | Minute. |
| `kind` | VARCHAR | `yellow` or `red`. |

### `player_openfootball`

Height and birthplace from the `players` repository of OpenFootball (public domain), **only where the Wikipedia profile (`player_profile`) has none**: a Wikipedia value is never overwritten. A player is linked only by name AND exact birth date, never by name alone.

- Files : `player_openfootball/player_openfootball.ffab143d.parquet` — **798 rows**
- Key : (player_qid)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Wikidata QID of the player (join key with `player_profile.player_qid`). |
| `height_cm` | INTEGER | Height in centimetres; empty if Wikipedia already has one. |
| `birth_place` | VARCHAR | Birthplace (city); empty if Wikipedia already has one. |

### `player_external_id`

External identifiers of a player read from Wikidata (never guessed): Transfermarkt (P2446) and FBref (P5750). One row per player that has at least one; they serve as outbound links.

- Files : `player_external_id/player_external_id.92d07844.parquet` — **66 629 rows**
- Key : (player_qid)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Wikidata QID of the player (join key with `player_profile.player_qid`). |
| `transfermarkt_id` | VARCHAR | Transfermarkt identifier (`https://www.transfermarkt.com/-/profil/spieler/<id>`); empty if none. |
| `fbref_id` | VARCHAR | FBref identifier (`https://fbref.com/en/players/<id>/`); empty if none. |

### `top_scorer`

Top scorers of each league and each season, read from the "Top scorers" table of the season's Wikipedia page (no other computation). The rank is recomputed from the goals (standard competition ranking: 1, 2, 2, 4).

- Files : `top_scorer/top_scorer.bb65494c.parquet` — **1 863 rows**
- Key : (competition, season, rank, player_name)

| Column | Type | Description |
|---|---|---|
| `competition` | VARCHAR | Competition code (`ENG-PL`, `FRA-L1`…). |
| `season` | VARCHAR | Season, for example `2017/18`. |
| `rank` | INTEGER | Rank on goals; ties share the same rank. |
| `player_name` | VARCHAR | Player name as Wikipedia writes it. |
| `player_qid` | VARCHAR | Wikidata QID of the player when the database knows them, otherwise empty. |
| `club_name` | VARCHAR | Club as written in the table (the one of that season). |
| `club` | VARCHAR | Title of the club's Wikipedia page when known, otherwise empty (join with `club.wikipedia_title`). |
| `goals` | INTEGER | League goals scored. |

### `points_adjustment`

Points deducted in a league (sanctions), read from the season's Wikipedia page: scores don't show them, a table computed from matches has to add them.

- Files : `points_adjustment/points_adjustment.3556a07f.parquet` — **18 rows**
- Key : (competition, season, club)

| Column | Type | Description |
|---|---|---|
| `competition` | VARCHAR | Competition code (`ENG-PL`, `ITA-SA`…). |
| `season` | VARCHAR | Season, for example `2023/24`. |
| `club` | VARCHAR | Title of the club's English Wikipedia page (same key as the `club` table). |
| `points` | INTEGER | Points deducted (a negative number). |
| `source_lang` | VARCHAR | Language of the Wikipedia page read (`en`, or the local language when only that one gives the sanction). |
| `source_title` | VARCHAR | Title of the page read. |

### `tournament_squad`

Squads of the World Cups and Euros, one row per player, from the edition's "squads" Wikipedia page.

- Files : `tournament_squad/tournament_squad.ec5d13f1.parquet` — **15 147 rows**
- Key : (competition, season, team, player_name)

| Column | Type | Description |
|---|---|---|
| `competition` | VARCHAR | `OF:worldcup` or `OF:euro`. |
| `season` | VARCHAR | Edition year. |
| `team` | VARCHAR | National team (English name). |
| `shirt_number` | INTEGER | Shirt number. |
| `position` | VARCHAR | GK, DF, MF or FW. |
| `player_name` | VARCHAR | Player name. |
| `player_qid` | VARCHAR | Wikidata QID when the player has an English page. |
| `birth_date` | DATE | Date of birth. |
| `caps` | INTEGER | Caps before the tournament. |
| `goals` | INTEGER | International goals before the tournament. |
| `club_name` | VARCHAR | Club at the time. |
| `captain` | BOOLEAN | True for the captain. |

### `tournament_edition`

World Cup and Euro editions with their logo.

- Files : `tournament_edition/tournament_edition.2e0f9b98.parquet` — **40 rows**
- Key : (competition, season)

| Column | Type | Description |
|---|---|---|
| `competition` | VARCHAR | `OF:worldcup` or `OF:euro`. |
| `season` | VARCHAR | Edition year. |
| `wikipedia_title` | VARCHAR | English Wikipedia page of the edition. |
| `logo_url` | VARCHAR | Logo thumbnail read from the infobox (hosted by Wikimedia); often **non-free**: see `logo_license`. |
| `logo_license` | VARCHAR | Licence of the file. |

### `selection_match`

France national team matches since 2000, from the French Wikipedia.

- Files : `selection_match/selection_match.34336953.parquet` — **359 rows**
- Key : (team, match_date)

| Column | Type | Description |
|---|---|---|
| `team` | VARCHAR | National team followed (`FRA`). |
| `match_date` | DATE | Match date. |
| `competition` | VARCHAR | Title given by the page. |
| `opponent` | VARCHAR | Opponent (French name). |
| `opponent_flag` | VARCHAR | Opponent flag code. |
| `at_home` | BOOLEAN | True when the team is listed first. |
| `goals_for` | INTEGER | Goals scored. |
| `goals_against` | INTEGER | Goals conceded. |
| `pens_for` | INTEGER | Shoot-out penalties scored. |
| `pens_against` | INTEGER | Shoot-out penalties conceded. |
| `stadium` | VARCHAR | Stadium. |
| `referee` | VARCHAR | Referee. |
| `players_source` | VARCHAR | `sheet` (match sheet), `table` (playing time); empty: players unknown. |
| `source_title` | VARCHAR | French Wikipedia page read. |

### `selection_goal`

Goalscorers of those matches; France's are written only when their number matches the score.

- Files : `selection_goal/selection_goal.14bfae39.parquet` — **957 rows**
- Key : (team, match_date, seq)

| Column | Type | Description |
|---|---|---|
| `team` | VARCHAR | National team followed. |
| `match_date` | DATE | Match date. |
| `seq` | INTEGER | Reading order. |
| `side` | VARCHAR | `for` or `against`. |
| `player_name` | VARCHAR | Scorer. |
| `player_qid` | VARCHAR | Wikidata QID (the team's scorers). |
| `minute` | VARCHAR | Minute. |
| `kind` | VARCHAR | `goal`, `penalty` or `own_goal`. |

### `selection_appearance`

France players who took the field; a match without a reliable list is not detailed.

- Files : `selection_appearance/selection_appearance.67a10a10.parquet` — **5 286 rows**
- Key : (team, match_date, player_title)

| Column | Type | Description |
|---|---|---|
| `team` | VARCHAR | National team followed. |
| `match_date` | DATE | Match date. |
| `player_name` | VARCHAR | Player. |
| `player_qid` | VARCHAR | Wikidata QID. |
| `player_title` | VARCHAR | Title of the French Wikipedia page. |
| `started` | BOOLEAN | True for a starter; empty: unknown. |
| `minute` | VARCHAR | Match sheet: minute he came on; table: minutes played. |
| `captain` | BOOLEAN | True for the captain. |

### `selection_callup`

Squad of each gathering: version of the current-squad template on the day of the first match.

- Files : `selection_callup/selection_callup.c09d2eff.parquet` — **1 884 rows**
- Key : (team, list_date, player_title)

| Column | Type | Description |
|---|---|---|
| `team` | VARCHAR | National team followed. |
| `list_date` | DATE | Date of the gathering's first match. |
| `player_name` | VARCHAR | Player. |
| `player_qid` | VARCHAR | Wikidata QID. |
| `player_title` | VARCHAR | Title of the French Wikipedia page. |
| `shirt_number` | INTEGER | Shirt number. |
| `position` | VARCHAR | GK, DF, MF or FW. |
| `caps` | INTEGER | Caps at that date. |
| `goals` | INTEGER | International goals at that date. |
| `club_name` | VARCHAR | Club at that date. |

### `selection_coach`

Head coaches of the France national team, tenure by tenure, from Wikidata ("head coach" property).

- Files : `selection_coach/selection_coach.6fe04a76.parquet` — **18 rows**
- Key : (team, coach_qid, start_date)

| Column | Type | Description |
|---|---|---|
| `team` | VARCHAR | National team followed (`FRA`). |
| `coach_qid` | VARCHAR | Wikidata QID of the coach. |
| `coach_name` | VARCHAR | Name. |
| `start_date` | DATE | Start of the tenure. |
| `end_date` | DATE | End of the tenure; empty: still in charge. |

### `national_team`

Senior men's national teams: the infobox and crest of their English Wikipedia page. Free texts (nickname, records, landmark matches) are kept in English.

- Files : `national_team/national_team.f1b3ab48.parquet` — **230 rows**
- Key : (title)

| Column | Type | Description |
|---|---|---|
| `title` | VARCHAR | Title of the team's English Wikipedia page (key of the four `national_team_*` tables). |
| `name` | VARCHAR | English name of the country. |
| `fifa_code` | VARCHAR | FIFA code. |
| `logo_url` | VARCHAR | Crest (Wikipedia image); an existing value is never replaced. |
| `nickname` | VARCHAR | Nickname. |
| `association` | VARCHAR | Football association. |
| `confederation` | VARCHAR | Continental confederation. |
| `coach` | VARCHAR | Head coach. |
| `captain` | VARCHAR | Captain. |
| `most_caps` | VARCHAR | Most capped player (number of caps). |
| `top_scorer` | VARCHAR | Top scorer (number of goals). |
| `home_stadium` | VARCHAR | Home stadium. |
| `rank` | INTEGER | Current FIFA ranking. |
| `rank_date` | VARCHAR | Date of the current ranking, as written on the page. |
| `rank_high` | INTEGER | Highest FIFA ranking. |
| `rank_high_date` | VARCHAR | Date of the highest ranking. |
| `rank_low` | INTEGER | Lowest FIFA ranking. |
| `rank_low_date` | VARCHAR | Date of the lowest ranking. |
| `first_game` | VARCHAR | First match (one line per match). |
| `biggest_win` | VARCHAR | Biggest win (one line per match). |
| `biggest_loss` | VARCHAR | Biggest defeat (one line per match). |
| `squad_date` | DATE | Date the caps of `national_team_squad` are counted up to. |
| `revid` | BIGINT | Revision of the page read. |

### `national_team_record`

Appearances in final tournaments, from the infobox.

- Files : `national_team_record/national_team_record.39895101.parquet` — **561 rows**
- Key : (title, seq)

| Column | Type | Description |
|---|---|---|
| `title` | VARCHAR | National team (`national_team.title`). |
| `seq` | INTEGER | Order on the page. |
| `competition` | VARCHAR | Competition. |
| `appearances` | VARCHAR | Number of appearances, with the page's wording. |
| `best` | VARCHAR | Best result. |

### `national_team_honour`

Honours, from the page's "Honours" section (friendly tournaments left out).

- Files : `national_team_honour/national_team_honour.910d61b1.parquet` — **924 rows**
- Key : (title, seq)

| Column | Type | Description |
|---|---|---|
| `title` | VARCHAR | National team (`national_team.title`). |
| `seq` | INTEGER | Order on the page. |
| `competition` | VARCHAR | Competition. |
| `place` | INTEGER | 1, 2 or 3. |
| `years` | VARCHAR | Years, as written on the page. |

### `national_team_squad`

Last known squad of each national team ("Current squad" or "Latest squad" section).

- Files : `national_team_squad/national_team_squad.27900a88.parquet` — **5 263 rows**
- Key : (title, seq)

| Column | Type | Description |
|---|---|---|
| `title` | VARCHAR | National team (`national_team.title`). |
| `seq` | INTEGER | Order on the page. |
| `shirt_number` | INTEGER | Shirt number. |
| `position` | VARCHAR | GK, DF, MF or FW. |
| `player_name` | VARCHAR | Player name. |
| `player_qid` | VARCHAR | Wikidata QID of the player, when the database knows them. |
| `birth_date` | DATE | Date of birth. |
| `caps` | INTEGER | Caps at `national_team.squad_date`. |
| `goals` | INTEGER | International goals at that date. |
| `club_name` | VARCHAR | Club. |
| `captain` | BOOLEAN | Marked as captain in the list. |
| `club` | VARCHAR | Title of the club's English Wikipedia page. |

### `national_team_alias`

Titles under which player careers name a national team (redirects included), pointing to its current page.

- Files : `national_team_alias/national_team_alias.56d331cf.parquet` — **278 rows**
- Key : (alias)

| Column | Type | Description |
|---|---|---|
| `alias` | VARCHAR | Title written in the career (`national.team_link`, `stat_national.team_link`). |
| `title` | VARCHAR | National team (`national_team.title`). |

### `player_profile`

Profile read from the English Wikipedia infobox: full name, birthplace, height, death and **photo** (one row per player with at least one of these). Values **published as is by Wikipedia, unverified**.

- Files : `player_profile/player_profile.f1e957bf.parquet` — **65 185 rows**
- Key : (player_qid or player)

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID (join key with `squad.player_qid`). |
| `player` | VARCHAR | Player name (fallback key: `'name:' || player` when `player_qid` is empty). |
| `full_name` | VARCHAR | Full name (`full_name` of the infobox). |
| `birth_place` | VARCHAR | Birthplace, as text (city, region, country). |
| `height_cm` | INTEGER | Height in cm (between 140 and 220, otherwise empty). |
| `death_date` | VARCHAR | Death date `YYYY-MM-DD` (or the year alone); empty for a living player. |
| `photo_caption` | VARCHAR | Caption of the infobox photo. |
| `photo_url` | VARCHAR | Thumbnail (300 px) of the infobox photo, for a living player; removed if the file's licence is non-free (`enrich --what photos`). |
| `photo_page` | VARCHAR | File page on Wikipedia / Wikimedia Commons (attribution and full licence). |
| `photo_license` | VARCHAR | Licence of the photo (`CC BY-SA 4.0`…); empty until it has been checked. |
| `photo_author` | VARCHAR | Author of the photo, as declared on the file page; empty until it has been checked. |

### `birth`

Birth dates (Wikidata P569) of identified players.

- Files : `birth/birth.dda2bcd3.parquet` — **68 278 rows**
- Key : player_qid

| Column | Type | Description |
|---|---|---|
| `player_qid` | VARCHAR | Player's Wikidata QID. |
| `birth_date` | VARCHAR | Date formatted `YYYY-MM-DD` (text). |
| `precision` | INTEGER | Wikidata precision: 9 = year only, 10 = month, 11 = day. **An age is computed only if the precision is 11.** |

### `entity_wiki`

Wikipedia page of a club or a player in each language (en, fr, it, de, es for clubs; en, fr for players).

- Files : `entity_wiki/entity_wiki.432e03d8.parquet` — **109 563 rows**
- Key : (qid, lang)

| Column | Type | Description |
|---|---|---|
| `qid` | VARCHAR | Wikidata QID of the club or player. |
| `lang` | VARCHAR | Wikipedia language code. |
| `title` | VARCHAR | Title of the page in that language. |


## Work tables (`work`)

`work_*/` files of the manifest (`work` key): what the working database keeps beyond the Parquet files the website reads. They rebuild a COMPLETE database (`openfootball restore-db`) and are not read by the website. They carry natural keys (club title, season, player QID or name), never an internal number.

| Files | rows | Description |
|---|---|---|
| `work_squad_movement/work_squad_movement.808a3d4e.parquet` | 63 327 | player movements: date, transfer window, origin or destination club, loan or transfer |
| `work_loan_out/work_loan_out.7335f6a7.parquet` | 25 568 | players loaned out elsewhere (not in their parent club's squad, hence not in `squad`) |
| `work_entity_label/work_entity_label.f3341b47.parquet` | 10 057 | English and French labels of Wikidata entities (cities, stadiums, leagues, clubs) |
| `work_player_alias/work_player_alias.c402c405.parquet` | 2 | name patches mapping a player name to their Wikipedia page |
| `work_amendment_log/work_amendment_log.90119f18.parquet` | 888 | log of corrections made to seasons or club-seasons |
| `work_competition_wikidata/work_competition_wikidata.e5980bb3.parquet` | 92 | Wikidata identifier of competitions |
| `work_club_work/work_club_work.e441f049.parquet` | 40 660 | Wikidata identifiers of clubs (country, city, stadium, league) whose labels are in `entity_label` |

