# Update players' careers, appearances, goals and caps

[Français](../fr/update-players.md)

> For the **routine** update (transfer window, non-retired players), read [update-current-season.md](update-current-season.md) first:
> `careers --active --fresh` re-reads only active players and bypasses the cache. This page details the full read.

Source: the **infobox** of each player's **English** Wikipedia page (`Infobox football biography`).
What we read:
- **Senior career** (`years1`, `clubs1`, `caps1`, `goals1`…) → table `player_career`;
  loans are spotted by `→` or `(loan)`.
- **National team** (`national_team1`, `national_years1`, `national_caps1`, `national_goals1`…, youth
  teams included) → table `player_national`.

These figures are **published as is, unverified** (the site says so). A non-numeric value gives `NULL`
(nothing is guessed). "Youth" rows and totals ("Total") are ignored.

## Other languages (`careers-i18n`)

One page's figures are not another's: Pléa's French page counts every competition (135 appearances at Nice), the English one the league only (112). `careers-i18n` therefore also reads the infobox of the player's **French, German, Italian, Portuguese, Spanish, Dutch and Turkish** pages (titles through the Wikidata links) and keeps, row by row, the fullest:

- **not every language is read for everyone**: French and Spanish are read for every player, like English; Portuguese only for Portuguese and Brazilian players and those who played at a club or in a league of Portugal; German for Germans, Swiss, Austrians and those who played in Germany; Italian for Italians and those who played in Italy; Dutch for Dutch and Surinamese players and those who played in the Netherlands; Turkish for Turks and those who played in Turkey (squad nationality, country of the career clubs);
- **no page is chosen as a whole**: the combination is made **field by field and row by row** (a club from English, the height from French, caps from Italian);
- **English stays the base**; another language never removes anything: it replaces a row's appearances and goals only by **higher, plausible** figures (at most double plus a margin, with no fewer goals), and fills the missing ones;
- **a row is recognised by its years** (and the loan), not by the club name, which changes from one language to another; when in doubt (two rows with the same years) nothing is guessed; no row is ever added to an existing career;
- **a player with no English career** (missing page, or no infobox) receives the one of the fullest foreign page, with his caps, the clubs linked through their Wikidata QID;
- **the profile is filled the same way**: full name, birth city, height and photo of `player_profile` are filled by another language only when **empty** (when several languages give a value, the one most of them agree on) (never replaced; the death date is not read). A photo is taken only if its file exists on English Wikipedia or Wikimedia Commons **under a free licence** (licence and author read on the way); it also replaces a non-free photo;
- **provenance is kept row by row**: `source_lang`, `source_title` and `source_revid` of `player_career` name the page that gave the row's figures;
- formats read: `parcours senior` / `parcours pro` (fr), `vereine_tabelle` (de), `Squadre` (it), `ano` / `clubes` / `jogos(golos)` or `ano1`… (pt), `seizoen` / `club` / `wedstr(goals)` (nl), `kulüpyıl1` / `kulüp1` / `maç1` (tr; the Turkish page counts the league only, like the English one: it fills gaps and provides profile and caps). Spanish has no per-club table: only the **senior national team totals** (`veces internacional`) are read; a misaligned table is ignored.

```bash
openfootball careers-i18n --active --fresh   # non-retired players, pages re-read (weekly run)
openfootball careers-i18n                    # every player linked to Wikidata (first run, several hours the first time)
openfootball careers-i18n --limit 300        # trial
```

After `careers --active --fresh` (which rewrites the rows in English), rerun `careers-i18n --active --fresh`; the weekly run does it.

## Best photo (`best-photos`)

A player often has several free photos (one per language's infobox). `best-photos` replaces a photo **only in two cases**, **without looking at the image**, from two facts of the file (its pixels and its height over width):

- **the photo is badly framed** (a narrow, tall photo, more than about 1.4 times as tall as wide, shows the player full body, so a tiny face; a very wide one shows a team or an action) and another is clearly better framed (a portrait close to square or slightly tall, scoring at least 25 % higher);
- **the photo is really small** (under 150,000 pixels, about 390 x 390) and another has at least four times more pixels.

A photo is **never replaced by a worse-framed one**, and more pixels alone are not enough (a bigger photo can show a smaller face: a first version doing so was corrected in 1.47.2). A player with a single free photo, or whose photo is acceptable, is left alone, and a photo is never removed. Not measured: whether the player faces the camera, or real sharpness (that would need image analysis).

```bash
openfootball best-photos --dry-run   # counts what would change, writes nothing
scripts/best_photos.sh               # one-off run: restores the last release, chooses, exports, publishes a corrective release
```

**One-off, not scheduled.** The daily and weekly runs never choose a photo: and `careers --fresh` (weekly) no longer replaces a published free photo, nor erases a full name, birth city or height filled from another language. Rerun `scripts/best_photos.sh` now and then (once a season is enough) to pick up new photos.

## Player profile and photo

The same infobox also gives the **full name**, the **birthplace**, the **height**, the **death** and the file name of the
**photo** (table `player_profile`, exported as `player_profile`). They are read by `careers` (new players, and re-reads with
`--refresh` / `--active`) or on their own by:

```bash
openfootball profiles --offline        # profiles of players that do not have one yet, from the cache: NO request
```

**Photos.** Without a request, the export publishes the Wikipedia address of the file (`Special:FilePath/<file>?width=300`) for **living**
players, with a link to the file page (licence and author). To show the author and licence under the photo, and remove
any non-free photo:

```bash
openfootball enrich --what photos      # ≈ 900 requests (licence, author, thumbnail); re-reads only unverified files
```

No "strong foot": neither the English infobox nor Wikidata publishes it in a usable way.

## How it works

| Step | Command | Effect |
|---|---|---|
| Import new players | `openfootball careers` | processes only players **without a career**: those linked to an English page, then those found by Wikidata QID (English sitelink) |
| Re-read everything | `openfootball careers --refresh` | erases then rewrites career **and** caps of every player linked to an English page |
| Non-retired players | `openfootball careers --active --fresh` | re-reads, bypassing the cache, those of the current season or whose career is open |
| Trial | `openfootball careers --limit 50` | only 50 players |

A player has a career only if he is **linked**: known English page (`link_lang = 'en'`) or Wikidata QID with an English
sitelink. Players without a link (`reconcile --names` found no evidence) stay without a career,
age or caps: this is visible in `PROGRESS.md`.

## Procedure: integrate new squads

```bash
export OPENFOOTBALL_CONTACT="your-contact"
cp data/work/openfootball.duckdb data/work/backup_$(date +%F).duckdb
openfootball reconcile            # one player = one QID (merges cross-language duplicates)
openfootball reconcile --names    # also attaches players without a link (name + career evidence)
openfootball enrich --what players   # wiki links per language + birth dates (gives the age)
openfootball careers              # careers + caps of new players
openfootball progress             # PROGRESS.md: how many players without a career/age
```

## Procedure: refresh the figures (appearances, goals, caps) of an already imported player

**Pitfall: the cache never expires.** The pages read are stored in `cache/wikipedia_en_lead/` (one file
per title) and `careers --refresh` re-reads them **from that cache**, hence without any new figure. To get fresh
data:

1. Set the cache aside (do not delete it: it serves as a fallback):
   ```bash
   mv cache/wikipedia_en_lead cache/wikipedia_en_lead.$(date +%F)
   ```
2. Rerun the full read (long: one API call per batch of 50 pages, allow tens of minutes
   for tens of thousands of players; resumable, the new cache fills as it goes):
   ```bash
   openfootball careers --refresh
   ```
3. If the read is interrupted, rerun the same command: pages already fetched are in the cache.

For **a single player**: delete only his cache file (the name is a hash of the title; the simplest is to move the
whole folder as above), or run `careers --refresh --limit N` after moving the cache — the order is that of player identifiers.

## Recommended frequency
- Current season: after each `backfill --open` (transfer window) → `reconcile --names` → `careers` (new players).
- Career figures update: at the end of the season (cache moved, then `careers --refresh`), before the export.
- A **frozen** season keeps its squads; only players' careers/figures (outside the freeze) evolve.

## Troubleshooting
- `N sans infobox exploitable` (N without a usable infobox): player page without `Infobox football biography` (or a redirect page); the
  player stays without a career. Fix the page on Wikipedia or accept the gap.
- `pages absentes` (missing pages): outdated English title; `careers` then retries by Wikidata QID.
- Incomplete career for a player: compare with the page; if the infobox uses another template (name variant),
  add its name to `_INFOBOX` (`openfootball/parse/infobox.py`) and a test with a real excerpt
  in `tests/fixtures/*.wiki` (see `tests/test_careers.py`).
- Caps field misread: `parse_national` accepts `national_team1` and `nationalteam1`; add the missing variant
  and a test.
- Export: `openfootball export --out web/public/data` writes `career` and `national` (hashed Parquet files).
