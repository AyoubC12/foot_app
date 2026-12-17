"""English version of the data dictionary (see `schema_doc.py` for the French one, which is the reference).

Same structure as `schema_doc.TABLES`: table -> (role, natural key, {column: description}). A test fails if a table or a
column of the French dictionary is missing here: the two languages cannot drift apart.
"""
from __future__ import annotations

TABLES_EN: dict[str, tuple[str, str, dict[str, str]]] = {
    "squad": (
        "A club's squad for one season: **one row = one player in a club's squad that season**. "
        "One file per season (`squad/<season>.<sha8>.parquet`). Players loaned out elsewhere (`loan_out`) are not listed.",
        "(season, club, player_qid or player)",
        {
            "season": "Season, formatted `2025/26` (= `season.label`).",
            "competition": "League code, e.g. `FRA-L1` (= `competition.code`).",
            "club": "Title of the club's English Wikipedia page (= `club.wikipedia_title`).",
            "player": "Player name as published on the source page.",
            "player_qid": "Player's Wikidata QID. **Empty if the player could not be identified**: his identity is then his name alone (fallback key: `'name:' || player`).",
            "link_lang": "Language of the player's Wikipedia page cited on the source page (`en`, `it`…). Empty for pages without links (fr, es).",
            "link_title": "Title of that Wikipedia page of the player.",
            "shirt_number": "Shirt number (0 to 99). Empty if absent from the source.",
            "position": "Position: `GK` goalkeeper, `DF` defender, `MF` midfielder, `FW` forward. Empty if not stated.",
            "nationality": "Nationality as published (free text, in the page's language: `France`, `España`, `IRL`…).",
            "nat_flag": "Flag code (flag-icons: `fr`, `gb-eng`, `ie`…) derived from the nationality; empty if not recognised.",
            "stint": "Status at the club: `unknown` (nothing specific), `arrived_mid` (joined during the season), `left_mid` (left during the season: he played for the club before), `loan_in` (loaned **to** this club). Players loaned elsewhere (`loan_out`) are not exported. Movements come from the \"Transfers\" tables of the English pages.",
            "stint_date": "Date of the movement (`YYYY-MM-DD`) for `arrived_mid`, `left_mid` or a loan; empty if the page gives no date.",
            "stint_window": "Transfer window (`winter`, `summer`) when the page names it without an exact date.",
            "stint_other_club": "Club he comes from (`arrived_mid`, `loan_in`) or goes to (`left_mid`), as written on the page.",
            "confidence": "Level of evidence: `attested` = cited in the squad published on the source page.",
            "source": "Origin of the row: `wikipedia_season` (\"club season\" page).",
            "source_section": "Title of the section or table of the page where the player was read.",
            "source_lang": "Language of the **main** source page of the squad (`en`, `fr`, `it`, `es`): the country's own language first.",
            "source_title": "Title of that main page.",
            "source_revid": "Wikipedia revision number that was read (to retrieve the exact version).",
            "listed_in": "Languages of the pages that list this player, by priority (`fr,it`: cited by the French and the Italian page). A player cited by several pages is better attested.",
        },
    ),
    "club_season": (
        "One row = **a club in a league for one season** (with or without a squad). One file per season "
        "(`club_season/<season>.<sha8>.parquet`).",
        "(season, club)",
        {
            "season": "Season, `2025/26`.",
            "competition": "League code (`competition.code`).",
            "club": "Title of the club's English Wikipedia page (`club.wikipedia_title`).",
            "source_lang": "Language of the **main** page whose squad was read; empty if no squad could be established. The other pages used are in `squad_source`.",
            "source_title": "Title of that main page.",
            "source_revid": "Wikipedia revision that was read.",
            "players": "Number of players in `squad` for this club and season (0 = no squad).",
            "known_gap_reason": "If the squad is missing and the gap was validated by hand: the reason. Otherwise empty.",
        },
    ),
    "squad_source": (
        "The \"club season\" pages whose **union** makes the squad: a squad is read from every language of the country "
        "(the country's language first, then English, Italian…) to be as complete as possible. **One row = one page used.**",
        "(season, club, source_lang)",
        {
            "season": "Season, `2025/26`.",
            "competition": "League code.",
            "club": "Title of the club's Wikipedia page.",
            "rank": "Priority of the source: 1 = main source (the one in `club_season.source_*`).",
            "source_lang": "Language of the page.",
            "source_title": "Title of the page.",
            "source_revid": "Wikipedia revision that was read.",
            "players_read": "Players of the main squad read from this page (and found in the merged squad).",
            "players_added": "Players this page adds that no higher-priority source had.",
        },
    ),
    "club": (
        "Every known football club (≈ 43,000, source: Wikidata). `has_squads` tells the clubs whose squads we have.",
        "wikidata_qid (wikipedia_title is also unique when present)",
        {
            "wikidata_qid": "The club's Wikidata identifier (e.g. `Q483020`).",
            "wikipedia_title": "Title of the English Wikipedia page; empty if the club has none.",
            "name_en": "English name (Wikidata label).",
            "name_fr": "French name (Wikidata label).",
            "name_local": "Name in the club's language; replaced by the English name if it is in a non-Latin script.",
            "nickname": "Nickname; hidden if in a non-Latin script.",
            "category": "Wikidata category (men, women, youth…).",
            "country_code": "Internal country code (`ENG`, `FRA`, `ITA`, `ESP`, `DEU`) — **only for clubs with squads** (= `country.code`).",
            "country_iso": "ISO 3166-1 alpha-2 country code, upper case (`FR`).",
            "country": "Country name as published by Wikidata.",
            "city": "City; English label if the published name is in a non-Latin script, empty if none exists or if the known headquarters is a facility.",
            "stadium": "Stadium; same rule as `city`.",
            "stadium_capacity": "Stadium capacity (seats).",
            "division": "Current level in the pyramid (1 = top flight).",
            "league": "Current league; same rule as `city`.",
            "founded": "Foundation date: full ISO date or year only, as published.",
            "colors": "Colour names, separated by ` | `.",
            "colors_hex": "Colours in hexadecimal (`#0B61AC`), separated by ` | ` (same order as `colors`).",
            "website": "Official website.",
            "logo_url": "Logo thumbnail read from the infobox of the English Wikipedia page (hosted by Wikimedia). Many are **non-free** (fair use): see `logo_license`.",
            "logo_license": "Licence of the logo file (`CC BY-SA`, `Public domain`, `non-free`…).",
            "logo_commons_url": "Free logo on Wikimedia Commons, used as a fallback.",
            "wikipedia_en_url": "URL of the English Wikipedia page.",
            "wikipedia_local_url": "URL of the Wikipedia page in the club's language.",
            "wikipedia_count": "Number of language versions of the Wikipedia page: a notability indicator.",
            "lon": "Longitude (WGS 84).",
            "lat": "Latitude (WGS 84).",
            "transfermarkt_id": "The club's Transfermarkt identifier (link only: no Transfermarkt data is used).",
            "fbref_id": "FBref identifier (link only).",
            "worldfootball_id": "WorldFootball identifier (link only).",
            "has_squads": "True if the club has at least one squad in `club_season`.",
        },
    ),
    "competition": (
        "The competitions covered: leagues in scope, partial leagues of countries outside the scope, and cups (`UEFA-CL`, `CONMEBOL-CL`…).", "code",
        {
            "code": "League code: `<COUNTRY>-<ABBREVIATION>`, e.g. `FRA-L1`.",
            "name_en": "English name.", "name_fr": "French name.",
            "country_code": "The league's country (`country.code`).",
            "level": "Level in the pyramid (1 = first division). 5: domestic cup or supercup (no club or squad per season, only a list of winners).",
            "wikipedia_title": "Title of the league's English Wikipedia page.",
            "logo_url": "League logo thumbnail read from the infobox of its Wikipedia page (hosted by Wikimedia). Often **non-free**: see `logo_license`.",
            "logo_license": "Licence of the logo file (`Public domain`, `Fair use`…).",
            "wikidata_qid": "The league's Wikidata QID, when known.",
        },
    ),
    "country": (
        "The countries covered by `competition`.", "code",
        {
            "code": "Internal 3-letter code (`FRA`, `ENG`…).",
            "name_en": "English name.", "name_fr": "French name.",
            "flag": "flag-icons code (`fr`, `gb-eng`).",
        },
    ),
    "season": (
        "The seasons present and their state.", "label",
        {
            "label": "Season, `2025/26`.",
            "start_year": "Start year (2025 for 2025/26).",
            "status": "`open` = current season (may change at each release), `backfill` = over but not frozen, `frozen` = frozen (immutable).",
            "content_hash": "Content fingerprint, set only for a frozen season: `verify-release` rejects any release that changes it.",
        },
    ),
    "competition_club": (
        "Clubs taking part in a competition, by season: the league's clubs (from `club_season`) **and** those that take part "
        "in addition to their league (continental cups, table `competition_entry`).", "(season, competition, club)",
        {
            "season": "Season, `2025/26`.",
            "competition": "Competition code (`UEFA-CL`, `ENG-PL`…), key of `competition.code`.",
            "club": "Title of the club's Wikipedia page, key of `club.wikipedia_title`.",
        },
    ),
    "known_gap": (
        "Squads that cannot be found and whose absence was **explicitly validated** (the source does not exist).", "(season, club)",
        {
            "season": "Season, `2012/13`.",
            "club": "Title of the club's Wikipedia page.",
            "reason": "Reason for the gap (e.g. \"page missing\").",
        },
    ),
    "career": (
        "A player's senior career, read from the infobox of his **English** Wikipedia page, completed by the infoboxes of his French, German, Italian, Portuguese, Spanish, Dutch and Turkish pages (`careers-i18n`): **one row = one spell at a club**. The English page is the base; another language only replaces a row's appearances and goals by higher, plausible figures (one page counts every competition, another the league only) and fills the missing ones, and never adds a row to an existing career. A player with no English career receives the one of the best foreign page.",
        "(player_qid or player, seq)",
        {
            "player_qid": "Player's Wikidata QID (join key with `squad.player_qid`).",
            "player": "Player name (fallback key: `'name:' || player` when `player_qid` is empty).",
            "seq": "Rank of the spell in the infobox (1, 2, 3…).",
            "start_year": "Start year of the spell.",
            "end_year": "End year; **empty = ongoing or unknown**.",
            "years_raw": "Years as published (`2015–2021`).",
            "club_name": "Club name as published in the infobox.",
            "club_link": "Title of the cited club's Wikipedia page (may be a redirect).",
            "club_qid": "Club's Wikidata QID, resolved from `club_link` (= `club.wikidata_qid`); empty if not found.",
            "loan": "True if the spell is a loan (arrow `→` or `(loan)` in the infobox).",
            "apps": "Appearances, **as published by Wikipedia, unverified**.",
            "goals": "Goals, **as published by Wikipedia, unverified**.",
            "source_lang": "Language of the page the row's figures come from (`en`, or `fr`, `de`, `it`, `pt` when that page gave fuller figures or the only career).",
            "source_title": "Title of that page.",
            "source_revid": "Wikipedia revision that was read.",
        },
    ),
    "national": (
        "National-team appearances (youth included), read from the infobox: **one row = one team**. Completed like `career` (`careers-i18n`): the highest plausible number of caps and goals is kept; a player with no English caps receives the rows of the best foreign page.",
        "(player_qid or player, seq)",
        {
            "player_qid": "Player's Wikidata QID.",
            "player": "Player name.",
            "seq": "Rank in the infobox.",
            "years_raw": "Years as published.",
            "team_name": "Team: `France`, `France U21`…",
            "team_link": "Title of the team's Wikipedia page.",
            "caps": "Caps, **as published, unverified**.",
            "goals": "International goals, **as published, unverified**.",
        },
    ),
    "stat_club": (
        "Career statistics **by club, season and competition**, read from the player's English Wikipedia page completed season by season from the Italian, Spanish and French pages (see `stat_source`) "
        "(players of Champions League clubs from the 7 major countries, since 2010), then consolidated with the \"club season\" pages (`club_page_stat`): a missing value is filled, a block that is behind moves forward, "
        "a missing season is added, nothing is lowered. **One row = one club, one season, one competition group.** "
        "Values **as published, unverified**; an empty cell or \"—\" is empty, not zero.",
        "(player_qid or player, seq)",
        {
            "player_qid": "Player's Wikidata QID.",
            "player": "Player name (key fallback: `'name:' || player`).",
            "seq": "Rank in the table.",
            "club": "Club, as written.",
            "club_link": "Title of the club's Wikipedia page.",
            "club_qid": "Club's Wikidata QID, when known.",
            "season": "Season `2008–09`, or the year alone (`2022`) for a calendar-year league.",
            "division": "Division, as written.",
            "competition_group": "Competition group: `League`, `National cup`, `League cup`, `Continental` (or `Europe`), `Other`.",
            "apps": "Appearances.",
            "goals": "Goals.",
            "assists": "Assists, when the page gives them.",
        },
    ),
    "club_page_stat": (
        "Matches, goals and assists per player read from the \"club season\" Wikipedia pages (en, it, fr, es, de) of the five big leagues, since 2010. "
        "Second source of `stat_club`, which consolidates them; published here as read.",
        "(player_qid or player, club, season, competition_group)",
        {
            "player_qid": "Wikidata QID of the player.",
            "player": "Player name (fallback key: `'name:' || player`).",
            "club": "Title of the club's English Wikipedia page (same key as the `club` table).",
            "season": "Season `2025/26`.",
            "competition_group": "`League`, `National cup`, `League cup`, `Continental` or `Other`.",
            "apps": "Matches played.",
            "goals": "Goals; empty for a goalkeeper (the page gives goals conceded) or when the page doesn't say.",
            "assists": "Assists, when the page gives them.",
            "source_lang": "Language of the page read.",
            "source_title": "Title of the page read.",
        },
    ),
    "stat_national": (
        "National-team statistics **by team and year**, read from the \"Career statistics\" section (same scope as `stat_club`). "
        "Values **as published, unverified**.",
        "(player_qid or player, seq)",
        {
            "player_qid": "Player's Wikidata QID.",
            "player": "Player name.",
            "seq": "Rank in the table.",
            "team": "Team: `France`, `Portugal U21`…",
            "team_link": "Title of the team's Wikipedia page.",
            "year": "Year (`2014`) or period (`2014–15`).",
            "competition_group": "`Competitive`, `Friendly`, or `Total` when the page does not split them.",
            "apps": "Caps.",
            "goals": "International goals.",
        },
    ),
    "stat_source": (
        "Provenance of the statistics: the pages read for each player (one row per contributing page; a player without a table keeps one row).", "(player_qid or player, source_lang)",
        {
            "player_qid": "Player's Wikidata QID.",
            "player": "Player name.",
            "source_title": "Title of the Wikipedia page read.",
            "source_revid": "Revision read.",
            "source_lang": "Language of that page (`en`, `it`, `es`, `fr`): one row per page contributing to the player's statistics.",
            "club_rows": "Rows read into `stat_club`.",
            "national_rows": "Rows read into `stat_national`.",
        },
    ),
    "winner": (
        "Honours: the winner of each season of a competition, from Wikidata (one row per winner; joint winners give two rows).", "(competition, season_start, winner_qid)",
        {
            "competition": "Competition code (`FRA-L1`, `UEFA-CL`…).",
            "season_start": "Start year of the season (`2003` for 2003/04; the calendar year for a league played over one year).",
            "winner_name": "English Wikidata label of the winner.",
            "winner_qid": "Wikidata QID of the winner.",
            "club": "Title of the club's Wikipedia page in `club` when the winner is there; empty otherwise.",
            "season_qid": "Wikidata QID of the season (the row's source).",
        },
    ),
    "award": (
        "Individual awards: the ranking of every Ballon d'Or edition (since 1956), the winners (and rankings when the page gives them) of the other awards, and the “teams of the year” (one row per player), from Wikipedia pages.", "(award, year, rank, player_name)",
        {
            "award": "Award (`BALLON_DOR`, `FIFA_WORLD_PLAYER`, `FIFA_BEST`, `UEFA_BEST_PLAYER`, `GOLDEN_SHOE`, `AFRICAN_FOOTBALLER_FF`, `AFRICAN_FOOTBALLER_CAF`, `SOUTH_AMERICAN_EL_MUNDO`, `SOUTH_AMERICAN_EL_PAIS`, `GOLDEN_BOY`, `KOPA`, `YASHIN`, `GERD_MULLER`, `PFA_PLAYERS`, `FWA`, `UCL_PLAYER`, `UCL_YOUNG_PLAYER`, `UCL_GOALKEEPER`, `UCL_DEFENDER`, `UCL_MIDFIELDER`, `UCL_FORWARD`, `UEFA_TEAM_OF_THE_YEAR`, `FIFPRO_WORLD_XI`). Season-based awards are dated by the year the season ends.",
            "year": "Edition year (of the ceremony, or the end of the season).",
            "rank": "Rank (1 = winner; several winners when tied). Some editions only give the podium. For a “team of the year”, the order of the list: goalkeeper, defenders, midfielders, forwards.",
            "player": "Player name in the `squad` table (fallback key `name:<name>` when `player_qid` is empty); empty when the player is not recognised.",
            "player_name": "Player name.",
            "player_qid": "Wikidata QID of the player (join key with `squad.player_qid`); empty if his page has no item.",
            "club_name": "Club at the time of the edition, as written on the page.",
            "club": "Title of the club's Wikipedia page in `club` when it is there; empty otherwise.",
            "points": "Points received; empty when the page does not give them.",
        },
    ),
    "national_title": (
        "National-team titles: for each edition of a national-team competition (World Cup, Euro, Copa América, Africa Cup of Nations, Asian Cup, Gold Cup, Confederations Cup), the players of the winning team, from the edition's squads page on Wikipedia. A listed player may not have played.", "(competition, year, player_name)",
        {
            "competition": "`WORLD_CUP`, `EURO`, `COPA_AMERICA`, `AFCON`, `ASIAN_CUP`, `GOLD_CUP` or `CONFEDERATIONS_CUP`.",
            "year": "Edition year.",
            "team": "Winning team (English name).",
            "player_name": "Player name.",
            "player_qid": "Wikidata QID of the player (join key with `squad.player_qid`); empty if his page has no item.",
            "shirt_number": "Shirt number in the list; empty if not given.",
            "position": "Position written in the list (`GK`, `DF`, `MF`, `FW`).",
        },
    ),
    "coach": (
        "Coaches: one tenure per row (a coach of a club between two dates), from the Wikidata \"head coach\" property. Tenures without a start date are not published; caretaker coaches appear like the others.", "(club, coach_qid, start_date)",
        {
            "club": "Title of the club's Wikipedia page in `club`.",
            "coach_qid": "Wikidata QID of the coach (join key with `squad.player_qid` when he was also a player in our database).",
            "coach_name": "Coach name (Wikidata label).",
            "start_date": "Start of the tenure.",
            "end_date": "End of the tenure; empty if the tenure is ongoing or the end is not recorded.",
            "flag": "Flag code of the coach's country (`fr`, `gb-eng`…), from Wikidata: country for sport (P1532), else citizenship (P27); empty if unknown. Same value on all of his tenures.",
        },
    ),
    "coach_profile": (
        "Coach profile (Wikidata): birth and Wikipedia pages, one row per coach of `coach`. Published only when `coaches` has read them.", "(coach_qid)",
        {
            "coach_qid": "Wikidata QID of the coach (join key with `coach.coach_qid`).",
            "birth_date": "Date of birth, only when Wikidata gives the day.",
            "birth_year": "Year of birth, when Wikidata gives the year only.",
            "birth_place": "Place of birth (Wikidata English label).",
            "wikipedia_en": "Title of the English Wikipedia page.",
            "wikipedia_fr": "Title of the French Wikipedia page.",
            "photo_url": "Thumbnail (300 px) of the infobox photo, free licences only.",
            "photo_page": "File page (source of the photo).",
            "photo_license": "Licence of the file.",
            "photo_author": "Author of the file.",
        },
    ),
    "coach_career": (
        "Coaching career from the infobox of the coach's English Wikipedia page (\"Teams managed\"): clubs and national teams, assistant roles included, one row per team in the infobox order. Complements `coach` (Wikidata tenures of the clubs with squads).", "(coach_qid, seq)",
        {
            "coach_qid": "Wikidata QID of the coach.",
            "seq": "Row rank in the infobox.",
            "start_year": "First year.",
            "end_year": "Last year; empty if ongoing or unknown.",
            "years_raw": "Years as written in the infobox.",
            "team_name": "Team coached (clubs, national teams).",
            "team_link": "Title of the team's Wikipedia page when the infobox links it.",
            "assistant": "True for an assistant post (\"(assistant)\" in the infobox): not the head coach.",
        },
    ),
    "match": (
        "Matches: results, fixtures and details (ground, attendance, referee) of the league championships, the Champions League, World Cups, Euros, the Club World Cup, the Libertadores, the `world` repository and national teams since 1872. "
        "**Source: the open data of the OpenFootball project (github.com/openfootball, CC0)**, not Wikipedia; coverage depends on the competition (since 2000 for England, mostly recent seasons elsewhere). "
        "A match without a score has not been played yet.", "(match_id)",
        {
            "match_id": "Match identifier (join key with `match_goal`).",
            "competition": "Our competition code (`ENG-PL`…) or `OF:<key>` when the competition does not exist in our data (`OF:worldcup`, `OF:euro`, `OF:en.3`…).",
            "season": "Season (`2025/26`) or tournament year (`2022`).",
            "round": "Matchday or round as written by the source (`Matchday 1`, `Round of 16`).",
            "group_name": "Group (tournaments).",
            "match_date": "Match date.",
            "kickoff": "Kick-off time, local, as written by the source.",
            "home_name": "Home team, as written by the source.",
            "away_name": "Away team, as written by the source.",
            "home_club": "Title of the home club's Wikipedia page in `club`; empty if no club of the competition has that name (and for national teams).",
            "away_club": "Title of the away club's Wikipedia page in `club`; empty if no club matches (and for national teams).",
            "ft_home": "Home goals at the end of regular time.",
            "ft_away": "Away goals at the end of regular time.",
            "ht_home": "Home goals at half-time.",
            "ht_away": "Away goals at half-time.",
            "et_home": "Home goals after extra time (cumulative).",
            "et_away": "Away goals after extra time (cumulative).",
            "pen_home": "Penalty shoot-out goals scored by the home team.",
            "pen_away": "Penalty shoot-out goals scored by the away team.",
            "ground": "Ground, as written by the source.",
            "attendance": "Attendance.",
            "referee": "Main referee.",
            "source_ref": "File of the OpenFootball repository the row comes from (or the Wikipedia page for a match created from its matrix).",
            "result_source": "Where the score comes from: empty = the OpenFootball match source; `wikipedia` = the results matrix of the season's Wikipedia page (current season, when OpenFootball lags). On disagreement, the OpenFootball score is kept.",
        },
    ),
    "match_goal": (
        "Goalscorers of a match, when the source gives them (World Cups, Euros).", "(match_id, seq)",
        {
            "match_id": "Match (`match.match_id`).",
            "seq": "Rank of the goal in the source's list.",
            "side": "`home` or `away`: the team the goal counts for (for an own goal, the team that benefits).",
            "player_name": "Scorer's name, as written by the source.",
            "player_qid": "Wikidata QID of the player of our database this name was matched to (the club's squad that season, unambiguously); empty otherwise: a name alone designates nobody.",
            "minute": "Minute (`37`, `90+4`).",
            "kind": "`goal`, `penalty` or `own_goal`.",
        },
    ),
    "match_competition": (
        "Name of the `OF:*` competitions of `match` (those we do not have as a championship), read from the source file's header; in English.", "(code)",
        {
            "code": "Code `OF:<key>` as in `match.competition`.",
            "name": "Competition name, without the year (`FIFA World Cup`, `English League One`).",
            "wikipedia_title": "Title of the competition's English Wikipedia page; qualifiers reuse the page of the tournament they lead to. Empty for friendlies.",
            "logo_url": "Logo thumbnail (the infobox `image` field, hosted by Wikimedia); often non-free: see `logo_license`.",
            "logo_license": "Licence of the logo file, as declared by Wikimedia.",
        },
    ),
    "match_lineup": (
        "Line-ups of a match, when the source gives them (6 championships: Premier League, Bundesliga, Liga, Serie A, Ligue 1, Austrian Bundesliga, since 2025/26).", "(match_id, side, seq)",
        {
            "match_id": "Match (`match.match_id`).",
            "side": "`home` or `away`.",
            "seq": "Writing order of the source: the goalkeeper first, then the lines, then the substitutes.",
            "player_name": "Name as written by the source (the case varies: `MOHAMED SALAH`, `Hugo EKITIKE`); no player key.",
            "player_qid": "Wikidata QID of the player of our database this name was matched to (the club's squad that season, unambiguously); empty otherwise: a name alone designates nobody.",
            "role": "`start` (starter) or `sub` (came on during the match).",
            "minute": "Minute a substitute came on; for a replaced starter, the minute he went off; empty otherwise.",
            "captain": "Captain.",
        },
    ),
    "match_card": (
        "Cards of a match, when the source gives the detail.", "(match_id, seq)",
        {
            "match_id": "Match (`match.match_id`).",
            "seq": "Rank in the source's list.",
            "side": "`home` or `away`: the team of the booked player.",
            "player_name": "Player, as written by the source.",
            "player_qid": "Wikidata QID of the player of our database this name was matched to (the club's squad that season, unambiguously); empty otherwise: a name alone designates nobody.",
            "minute": "Minute.",
            "kind": "`yellow` or `red`.",
        },
    ),
    "player_openfootball": (
        "Height and birthplace from the `players` repository of OpenFootball (public domain), **only where the Wikipedia profile (`player_profile`) has none**: a Wikipedia value is never overwritten. "
        "A player is linked only by name AND exact birth date, never by name alone.", "(player_qid)",
        {
            "player_qid": "Wikidata QID of the player (join key with `player_profile.player_qid`).",
            "height_cm": "Height in centimetres; empty if Wikipedia already has one.",
            "birth_place": "Birthplace (city); empty if Wikipedia already has one.",
        },
    ),
    "tournament_squad": (
        "Squads of the World Cups and Euros, one row per player, from the edition's \"squads\" Wikipedia page.", "(competition, season, team, player_name)",
        {
            "competition": "`OF:worldcup` or `OF:euro`.",
            "season": "Edition year.",
            "team": "National team (English name).",
            "shirt_number": "Shirt number.",
            "position": "GK, DF, MF or FW.",
            "player_name": "Player name.",
            "player_qid": "Wikidata QID when the player has an English page.",
            "birth_date": "Date of birth.",
            "caps": "Caps before the tournament.",
            "goals": "International goals before the tournament.",
            "club_name": "Club at the time.",
            "captain": "True for the captain.",
        },
    ),
    "tournament_edition": (
        "World Cup and Euro editions with their logo.", "(competition, season)",
        {
            "competition": "`OF:worldcup` or `OF:euro`.",
            "season": "Edition year.",
            "wikipedia_title": "English Wikipedia page of the edition.",
            "logo_url": "Logo thumbnail read from the infobox (hosted by Wikimedia); often **non-free**: see `logo_license`.",
            "logo_license": "Licence of the file.",
        },
    ),
    "selection_match": (
        'France national team matches since 2000, from the French Wikipedia.', '(team, match_date)',
        {
            'team': 'National team followed (`FRA`).',
            'match_date': 'Match date.',
            'competition': 'Title given by the page.',
            'opponent': 'Opponent (French name).',
            'opponent_flag': 'Opponent flag code.',
            'at_home': 'True when the team is listed first.',
            'goals_for': 'Goals scored.',
            'goals_against': 'Goals conceded.',
            'pens_for': 'Shoot-out penalties scored.',
            'pens_against': 'Shoot-out penalties conceded.',
            'stadium': 'Stadium.',
            'referee': 'Referee.',
            'players_source': '`sheet` (match sheet), `table` (playing time); empty: players unknown.',
            'source_title': 'French Wikipedia page read.',
        },
    ),
    "selection_goal": (
        "Goalscorers of those matches; France's are written only when their number matches the score.", '(team, match_date, seq)',
        {
            'team': 'National team followed.',
            'match_date': 'Match date.',
            'seq': 'Reading order.',
            'side': '`for` or `against`.',
            'player_name': 'Scorer.',
            'player_qid': "Wikidata QID (the team's scorers).",
            'minute': 'Minute.',
            'kind': '`goal`, `penalty` or `own_goal`.',
        },
    ),
    "selection_appearance": (
        'France players who took the field; a match without a reliable list is not detailed.', '(team, match_date, player_title)',
        {
            'team': 'National team followed.',
            'match_date': 'Match date.',
            'player_name': 'Player.',
            'player_qid': 'Wikidata QID.',
            'player_title': 'Title of the French Wikipedia page.',
            'started': 'True for a starter; empty: unknown.',
            'minute': 'Match sheet: minute he came on; table: minutes played.',
            'captain': 'True for the captain.',
        },
    ),
    "selection_callup": (
        'Squad of each gathering: version of the current-squad template on the day of the first match.', '(team, list_date, player_title)',
        {
            'team': 'National team followed.',
            'list_date': "Date of the gathering's first match.",
            'player_name': 'Player.',
            'player_qid': 'Wikidata QID.',
            'player_title': 'Title of the French Wikipedia page.',
            'shirt_number': 'Shirt number.',
            'position': 'GK, DF, MF or FW.',
            'caps': 'Caps at that date.',
            'goals': 'International goals at that date.',
            'club_name': 'Club at that date.',
        },
    ),
    "selection_coach": (
        'Head coaches of the France national team, tenure by tenure, from Wikidata ("head coach" property).', "(team, coach_qid, start_date)",
        {
            'team': 'National team followed (`FRA`).',
            'coach_qid': 'Wikidata QID of the coach.',
            'coach_name': 'Name.',
            'start_date': 'Start of the tenure.',
            'end_date': 'End of the tenure; empty: still in charge.',
        },
    ),
    "national_team": (
        "Senior men's national teams: the infobox and crest of their English Wikipedia page. Free texts (nickname, records, landmark matches) are kept in English.", "(title)",
        {
            "title": "Title of the team's English Wikipedia page (key of the four `national_team_*` tables).",
            "name": "English name of the country.",
            "fifa_code": "FIFA code.",
            "logo_url": "Crest (Wikipedia image); an existing value is never replaced.",
            "nickname": "Nickname.",
            "association": "Football association.",
            "confederation": "Continental confederation.",
            "coach": "Head coach.",
            "captain": "Captain.",
            "most_caps": "Most capped player (number of caps).",
            "top_scorer": "Top scorer (number of goals).",
            "home_stadium": "Home stadium.",
            "rank": "Current FIFA ranking.",
            "rank_date": "Date of the current ranking, as written on the page.",
            "rank_high": "Highest FIFA ranking.",
            "rank_high_date": "Date of the highest ranking.",
            "rank_low": "Lowest FIFA ranking.",
            "rank_low_date": "Date of the lowest ranking.",
            "first_game": "First match (one line per match).",
            "biggest_win": "Biggest win (one line per match).",
            "biggest_loss": "Biggest defeat (one line per match).",
            "squad_date": "Date the caps of `national_team_squad` are counted up to.",
            "revid": "Revision of the page read.",
        },
    ),
    "national_team_record": (
        "Appearances in final tournaments, from the infobox.", "(title, seq)",
        {
            "title": "National team (`national_team.title`).",
            "seq": "Order on the page.",
            "competition": "Competition.",
            "appearances": "Number of appearances, with the page's wording.",
            "best": "Best result.",
        },
    ),
    "national_team_honour": (
        "Honours, from the page's \"Honours\" section (friendly tournaments left out).", "(title, seq)",
        {
            "title": "National team (`national_team.title`).",
            "seq": "Order on the page.",
            "competition": "Competition.",
            "place": "1, 2 or 3.",
            "years": "Years, as written on the page.",
        },
    ),
    "national_team_squad": (
        "Last known squad of each national team (\"Current squad\" or \"Latest squad\" section).", "(title, seq)",
        {
            "title": "National team (`national_team.title`).",
            "seq": "Order on the page.",
            "shirt_number": "Shirt number.",
            "position": "GK, DF, MF or FW.",
            "player_name": "Player name.",
            "player_qid": "Wikidata QID of the player, when the database knows them.",
            "birth_date": "Date of birth.",
            "caps": "Caps at `national_team.squad_date`.",
            "goals": "International goals at that date.",
            "club_name": "Club.",
            "club": "Title of the club's English Wikipedia page.",
            "captain": "Marked as captain in the list.",
        },
    ),
    "national_team_alias": (
        "Titles under which player careers name a national team (redirects included), pointing to its current page.", "(alias)",
        {
            "alias": "Title written in the career (`national.team_link`, `stat_national.team_link`).",
            "title": "National team (`national_team.title`).",
        },
    ),
    "competition_brand": (
        "Sponsored name and logo of a league by season (list taken by hand from Wikipedia). A season outside every period keeps the name and logo of `competition`.", "(code, from_year)",
        {
            "code": "Competition code (`competition.code`).",
            "from_year": "Start year of the first season of the period.",
            "to_year": "Start year of the last season; empty for the current period.",
            "name": "Name used during the period; empty: the usual name.",
            "logo_url": "Logo of the period; empty: no known logo (the site then shows the next known one).",
            "logo_license": "Licence of the file.",
            "source_lang": "Language of the wiki hosting the file.",
            "source_file": "File name on that wiki.",
        },
    ),
    "points_adjustment": (
        "Points deducted in a league (sanctions), read from the season's Wikipedia page: scores don't show them, a table computed from matches has to add them.",
        "(competition, season, club)",
        {
            "competition": "Competition code (`ENG-PL`, `ITA-SA`…).",
            "season": "Season, for example `2023/24`.",
            "club": "Title of the club's English Wikipedia page (same key as the `club` table).",
            "points": "Points deducted (a negative number).",
            "source_lang": "Language of the Wikipedia page read (`en`, or the local language when only that one gives the sanction).",
            "source_title": "Title of the page read.",
        },
    ),
    "transfer": (
        "Transfers and loans read from Wikipedia's transfer lists (one page per window and country: \"List of English football transfers summer 2025\"). "
        "The fee exists only when the page gives it (mostly England, Spain, Italy); the French and German lists almost never do. "
        "A move read in two lists (out of one club, into the other) is merged.", "(season, transfer_window, country, source_title, player_name, from_club, to_club)",
        {
            "season": "Season of the move's date (1 July), or of the page's window when the row has no date. Example `2025/26`.",
            "transfer_window": "`summer` or `winter`, from the page title.",
            "country": "Country of the list: `ENG`, `FRA`, `ESP`, `DEU`, `ITA`.",
            "kind": "`transfer` or `loan`.",
            "moved_on": "Date of the move (`YYYY-MM-DD`). Empty for the per-club lists (France, Germany, part of Spain) which give no date.",
            "end_on": "End of the loan, when the page gives it.",
            "player_qid": "Wikidata QID of the player, when he is in the database. Empty otherwise.",
            "player_name": "Player name, as written in the list.",
            "player_link": "Title of the player's English Wikipedia page.",
            "nationality": "Country code of the list's flag, when there is one.",
            "from_club": "Club left, as written (`Unattached`: no club).",
            "from_link": "Title of the English Wikipedia page of the club left (same key as the `club` table).",
            "from_club_key": "Key of the club left in the `club` and `squad` tables (`club` column); empty when the club is not recognised.",
            "to_club": "Club joined, as written.",
            "to_link": "Title of the English Wikipedia page of the club joined (same key as the `club` table).",
            "to_club_key": "Key of the club joined in the `club` and `squad` tables (`club` column); empty when the club is not recognised.",
            "fee_text": "The list's \"Fee\" cell, cleaned (`£12m`, `Free`, `Undisclosed`…).",
            "fee_kind": "`fee` (known amount), `free`, `undisclosed`, `loan`, `swap`. Empty: the list says nothing about the fee.",
            "fee_amount": "Published amount, in the page's currency. Never for a loan or a co-ownership.",
            "fee_currency": "`GBP`, `EUR` or `USD`.",
            "fee_eur": "Amount in euros, at the average rate of the transfer's year: APPROXIMATE (good for orders of magnitude, not an exact price).",
            "source_title": "Title of the Wikipedia page the row comes from.",
        },
    ),
    "top_scorer": (
        "Top scorers of each league and each season, read from the \"Top scorers\" table of the season's Wikipedia page (no other computation). "
        "The rank is recomputed from the goals (standard competition ranking: 1, 2, 2, 4).", "(competition, season, rank, player_name)",
        {
            "competition": "Competition code (`ENG-PL`, `FRA-L1`…).",
            "season": "Season, for example `2017/18`.",
            "rank": "Rank on goals; ties share the same rank.",
            "player_name": "Player name as Wikipedia writes it.",
            "player_qid": "Wikidata QID of the player when the database knows them, otherwise empty.",
            "club_name": "Club as written in the table (the one of that season).",
            "club": "Title of the club's Wikipedia page when known, otherwise empty (join with `club.wikipedia_title`).",
            "goals": "League goals scored.",
        },
    ),
    "player_external_id": (
        "External identifiers of a player read from Wikidata (never guessed): Transfermarkt (P2446) and FBref (P5750). One row per player that has at least one; they serve as outbound links.", "(player_qid)",
        {
            "player_qid": "Wikidata QID of the player (join key with `player_profile.player_qid`).",
            "transfermarkt_id": "Transfermarkt identifier (`https://www.transfermarkt.com/-/profil/spieler/<id>`); empty if none.",
            "fbref_id": "FBref identifier (`https://fbref.com/en/players/<id>/`); empty if none.",
        },
    ),
    "player_profile": (
        "Profile read from the English Wikipedia infobox: full name, birthplace, height, death and **photo** (one row per player "
        "with at least one of these). Values **published as is by Wikipedia, unverified**.",
        "(player_qid or player)",
        {
            "player_qid": "Player's Wikidata QID (join key with `squad.player_qid`).",
            "player": "Player name (fallback key: `'name:' || player` when `player_qid` is empty).",
            "full_name": "Full name (`full_name` of the infobox).",
            "birth_place": "Birthplace, as text (city, region, country).",
            "height_cm": "Height in cm (between 140 and 220, otherwise empty).",
            "death_date": "Death date `YYYY-MM-DD` (or the year alone); empty for a living player.",
            "photo_caption": "Caption of the infobox photo.",
            "photo_url": "Thumbnail (300 px) of the infobox photo, for a living player; removed if the file's licence is non-free (`enrich --what photos`).",
            "photo_page": "File page on Wikipedia / Wikimedia Commons (attribution and full licence).",
            "photo_license": "Licence of the photo (`CC BY-SA 4.0`…); empty until it has been checked.",
            "photo_author": "Author of the photo, as declared on the file page; empty until it has been checked.",
        },
    ),
    "birth": (
        "Birth dates (Wikidata P569) of identified players.", "player_qid",
        {
            "player_qid": "Player's Wikidata QID.",
            "birth_date": "Date formatted `YYYY-MM-DD` (text).",
            "precision": "Wikidata precision: 9 = year only, 10 = month, 11 = day. **An age is computed only if the precision is 11.**",
        },
    ),
    "entity_wiki": (
        "Wikipedia page of a club or a player in each language (en, fr, it, de, es for clubs; en, fr for players).",
        "(qid, lang)",
        {
            "qid": "Wikidata QID of the club or player.",
            "lang": "Wikipedia language code.",
            "title": "Title of the page in that language.",
        },
    ),
}

WORK_EN = ("Work tables (`work`)",
           "`work_*/` files of the manifest (`work` key): what the working database keeps beyond the Parquet files the website reads. They rebuild a COMPLETE database "
           "(`openfootball restore-db`) and are not read by the website. They carry natural keys (club title, season, player QID or name), never an internal number.",
           {"squad_movement": "player movements: date, transfer window, origin or destination club, loan or transfer",
            "loan_out": "players loaned out elsewhere (not in their parent club's squad, hence not in `squad`)",
            "entity_label": "English and French labels of Wikidata entities (cities, stadiums, leagues, clubs)",
            "player_alias": "name patches mapping a player name to their Wikipedia page",
            "amendment_log": "log of corrections made to seasons or club-seasons",
            "competition_wikidata": "Wikidata identifier of competitions",
            "club_work": "Wikidata identifiers of clubs (country, city, stadium, league) whose labels are in `entity_label`"})

INTRO_EN = """# OpenFootballBase — data dictionary

Football club squads by season, built **only** from Wikipedia (CC BY-SA 4.0) and Wikidata (CC0).
This file describes the Parquet files of this release; it is generated at export time, from the files themselves.
[Version française : `SCHEMA.fr.md`](SCHEMA.fr.md).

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
"""

LABELS_EN = {"tables": "Tables", "files": "Files", "rows": "rows", "key": "Key", "col": "Column", "type": "Type",
             "desc": "Description", "undoc": "**(undocumented)**", "perseason": "files (one per season), e.g."}
