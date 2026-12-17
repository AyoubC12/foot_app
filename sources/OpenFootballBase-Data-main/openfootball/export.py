"""Export Parquet par saison + manifest (SPEC §6, D5, D9) et garde de continuité entre releases.

Les fichiers sont nommés `<table>/<nom>.<sha8>.parquet` : le nom suit le contenu, donc une partition
figée garde le même nom d'une release à l'autre et un navigateur ne la re-télécharge jamais.
`retrieved_at` n'est pas exporté (varie d'un run à l'autre sans changer les données).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from openfootball.clubstats import consolidate
from openfootball.countries import flag_code
from openfootball.enrich import NON_LATIN

# Clubs féminins : catégorie Wikidata (« football féminin »), « (women) », « W.F.C. », « Féminin », « Femminile », « Frauen », « Ladies »…
WOMEN_CLUB = r"(\(women\)|\bwomen\b|\bW\.?F\.?C\.?\b|féminin|feminin|femminile|femenino|\bfrauen\b|\bladies\b)"
# Le « siège » de Wikidata est parfois un équipement et non une ville (« centre d'entraînement Robert-Louis-Dreyfus ») : on ne publie alors pas de ville.
FACILITY = r"^(stade|centre|complexe?|estadio|stadio|domaine|siège|hôtel de ville|ciudad deportiva)\b|\b(stadium|arena|palace|sport center|football centre)$"
# Clubs des grands championnats dont le siège Wikidata n'est pas leur ville (centre d'entraînement, bâtiment, arrondissement, commune voisine) ou est filtré ci-dessus.
CITY_FIX = {
    "AS Monaco FC": "Monaco", "Aston Villa F.C.": "Birmingham", "Athletic Bilbao": "Bilbao", "Cagliari Calcio": "Cagliari", "Elche CF": "Elche",
    "Fenerbahçe S.K. (football)": "Istanbul", "Lille OSC": "Lille", "Montpellier HSC": "Montpellier", "Nottingham Forest F.C.": "Nottingham",
    "Olympique Lyonnais": "Lyon", "Olympique de Marseille": "Marseille", "SS Lazio": "Rome", "Stade Rennais F.C.": "Rennes", "Stade de Reims": "Reims",
    "Tottenham Hotspur F.C.": "Londres", "West Ham United F.C.": "Londres",
}
from openfootball.schema_doc import build_schema_doc

_SQUAD = """
SELECT s.label AS season, co.code AS competition, cl.wikipedia_title AS club,
       p.name AS player, w.qid AS player_qid, p.link_lang, p.link_title,
       pcs.shirt_number, pcs.position_code AS position, pcs.nationality_raw AS nationality,
       nm.flag AS nat_flag,
       pcs.stint, pcs.confidence, pcs.source, pcs.source_section,
       (SELECT string_agg(r.source_lang, ',' ORDER BY ss.rank) FROM squad_row_source r
          JOIN squad_source ss ON ss.club_season_id = r.club_season_id AND ss.source_lang = r.source_lang
         WHERE r.club_season_id = pcs.club_season_id AND r.player_id = pcs.player_id) AS listed_in,
       (SELECT strftime(m.moved_on, '%Y-%m-%d') FROM squad_movement m WHERE m.club_season_id = pcs.club_season_id
          AND m.player_id = pcs.player_id AND (m.mid_season OR m.kind = 'loan') ORDER BY m.mid_season DESC, m.moved_on NULLS LAST LIMIT 1) AS stint_date,
       (SELECT m.transfer_window FROM squad_movement m WHERE m.club_season_id = pcs.club_season_id
          AND m.player_id = pcs.player_id AND (m.mid_season OR m.kind = 'loan') ORDER BY m.mid_season DESC, m.moved_on NULLS LAST LIMIT 1) AS stint_window,
       (SELECT m.other_club FROM squad_movement m WHERE m.club_season_id = pcs.club_season_id
          AND m.player_id = pcs.player_id AND (m.mid_season OR m.kind = 'loan') ORDER BY m.mid_season DESC, m.moved_on NULLS LAST LIMIT 1) AS stint_other_club,
       cs.source_lang, cs.source_title, cs.source_revid
FROM player_club_season pcs
JOIN club_season cs ON cs.id = pcs.club_season_id
JOIN season s ON s.id = cs.season_id
JOIN competition co ON co.id = cs.competition_id
JOIN club cl ON cl.id = cs.club_id
JOIN player p ON p.id = pcs.player_id
LEFT JOIN player_wikidata w ON w.player_id = p.id
LEFT JOIN nat_map nm ON nm.raw = pcs.nationality_raw
WHERE s.id = {sid} AND pcs.stint <> 'loan_out'       -- un joueur prêté ailleurs n'est pas dans l'effectif de son club d'origine
ORDER BY cl.wikipedia_title, pcs.shirt_number NULLS LAST, p.name"""

_CLUB_SEASON = """
SELECT s.label AS season, co.code AS competition, cl.wikipedia_title AS club,
       cs.source_lang, cs.source_title, cs.source_revid,
       (SELECT count(*) FROM player_club_season x WHERE x.club_season_id = cs.id AND x.stint <> 'loan_out') AS players,
       kg.reason AS known_gap_reason
FROM club_season cs
JOIN season s ON s.id = cs.season_id
JOIN competition co ON co.id = cs.competition_id
JOIN club cl ON cl.id = cs.club_id
LEFT JOIN known_gap kg ON kg.club_season_id = cs.id
WHERE s.id = {sid}
ORDER BY cl.wikipedia_title"""

_CAREER = """
SELECT w.qid AS player_qid, p.name AS player, c.seq, c.start_year, c.end_year, c.years_raw, c.club_name,
       c.club_link, coalesce(cl.wikidata_qid, m.qid) AS club_qid, c.loan, c.apps, c.goals,
       c.source_lang, c.source_title, c.source_revid
FROM player_career c JOIN player p ON p.id = c.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
LEFT JOIN club cl ON cl.wikipedia_title = c.club_link
LEFT JOIN club_link_qid m ON m.link_title = c.club_link
ORDER BY coalesce(w.qid, 'name:' || p.name), c.seq"""

# Profil d'infobox. Photo : tant que la licence n'est pas vérifiée (`enrich --what photos`), on publie l'adresse Wikipedia du fichier
# (miniature 300 px) pour un joueur en vie, avec un lien vers la page du fichier ; une licence non libre la retire (`image_free` faux).
_PHOTO_URL = ("CASE WHEN pp.image_free IS FALSE THEN NULL WHEN pp.image_url IS NOT NULL THEN pp.image_url "
              "WHEN pp.image_file IS NOT NULL AND pp.death_date IS NULL "
              "THEN 'https://en.wikipedia.org/wiki/Special:FilePath/' || url_encode(pp.image_file) || '?width=300' END")
_PROFILE = f"""
SELECT w.qid AS player_qid, p.name AS player, pp.full_name, pp.birth_place, pp.height_cm, pp.death_date,
       pp.image_caption AS photo_caption, {_PHOTO_URL} AS photo_url,
       CASE WHEN pp.image_free IS FALSE THEN NULL WHEN {_PHOTO_URL} IS NULL THEN NULL
            ELSE coalesce(pp.image_page, 'https://en.wikipedia.org/wiki/File:' || url_encode(replace(pp.image_file, ' ', '_'))) END AS photo_page,
       CASE WHEN pp.image_free THEN pp.image_license END AS photo_license, CASE WHEN pp.image_free THEN pp.image_author END AS photo_author
FROM player_profile pp JOIN player p ON p.id = pp.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
WHERE pp.full_name IS NOT NULL OR pp.birth_place IS NOT NULL OR pp.height_cm IS NOT NULL OR pp.death_date IS NOT NULL OR pp.image_file IS NOT NULL
ORDER BY coalesce(w.qid, 'name:' || p.name)"""

_RATING = """
SELECT w.qid AS player_qid, p.name AS player, r.tier, r.rating, r.position, r.apps, r.goals, r.assists, r.caps, r.titles,
       r.stats_pts, r.caps_pts, r.titles_pts, r.awards_pts
FROM player_rating r JOIN player p ON p.id = r.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
ORDER BY coalesce(w.qid, 'name:' || p.name), r.rating DESC"""

_VALUE = """
SELECT w.qid AS player_qid, p.name AS player, v.season, v.value_index, v.age, v.position, v.international, v.level_recent, v.apps_recent, v.goals_recent,
       v.club_europe, v.value_eur
FROM player_value v JOIN player p ON p.id = v.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
ORDER BY coalesce(w.qid, 'name:' || p.name), v.season"""

_TRANSFER = """
SELECT t.season, t.transfer_window, t.country, t.kind, strftime(t.moved_on, '%Y-%m-%d') AS moved_on, strftime(t.end_on, '%Y-%m-%d') AS end_on,
       w.qid AS player_qid, p.name AS player, t.player_name, t.player_link, t.nationality, t.from_club, t.from_link, cf.wikipedia_title AS from_club_key,
       t.to_club, t.to_link, ct.wikipedia_title AS to_club_key, t.fee_text, t.fee_kind, t.fee_amount, t.fee_currency, t.fee_eur, t.source_title
FROM transfer t LEFT JOIN player_wikidata w ON w.player_id = t.player_id LEFT JOIN player p ON p.id = t.player_id
LEFT JOIN club cf ON cf.id = t.from_club_id LEFT JOIN club ct ON ct.id = t.to_club_id
ORDER BY t.season, t.transfer_window, t.country, t.source_title, t.moved_on NULLS LAST, t.player_name, t.kind, t.from_club, t.to_club, t.fee_amount"""

_STAT_CLUB = """
SELECT w.qid AS player_qid, p.name AS player, c.seq, c.club, c.club_link, coalesce(cl.wikidata_qid, m.qid) AS club_qid, c.season, c.division,
       c.competition_group, c.apps, c.goals, c.assists
FROM stat_club_merged c JOIN player p ON p.id = c.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
LEFT JOIN club cl ON cl.wikipedia_title = c.club_link
LEFT JOIN club_link_qid m ON m.link_title = c.club_link
ORDER BY coalesce(w.qid, 'name:' || p.name), c.seq"""

_CLUB_PAGE_STAT = """
SELECT w.qid AS player_qid, p.name AS player, c.wikipedia_title AS club, s.season_label AS season, s.competition_group, s.apps, s.goals, s.assists, s.source_lang, s.source_title
FROM club_season_stat s JOIN player p ON p.id = s.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id JOIN club c ON c.id = s.club_id
ORDER BY c.wikipedia_title, s.season_label, coalesce(w.qid, 'name:' || p.name), s.competition_group"""

_STAT_NATIONAL = """
SELECT w.qid AS player_qid, p.name AS player, n.seq, n.team, n.team_link, n.year, n.competition_group, n.apps, n.goals
FROM player_stat_national n JOIN player p ON p.id = n.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
ORDER BY coalesce(w.qid, 'name:' || p.name), n.seq"""

_WINNER = """
SELECT co.code AS competition, w.season_start, w.winner_name, w.winner_qid, cl.wikipedia_title AS club, w.season_qid
FROM competition_winner w JOIN competition co ON co.id = w.competition_id LEFT JOIN club cl ON cl.id = w.club_id
ORDER BY co.code, w.season_start, w.winner_name"""

_AWARD = """
SELECT a.award, a.year, a.rank, a.player_name, a.player_qid, a.club_name, cl.wikipedia_title AS club, a.points
FROM award_ranking a LEFT JOIN club cl ON cl.id = a.club_id
ORDER BY a.award, a.year, a.rank, a.player_name"""

_TOURNAMENT_SQUAD = """SELECT competition_code AS competition, season_label AS season, team_name AS team, shirt_number, position, player_name, player_qid, birth_date, caps, goals,
       club_name, captain FROM tournament_squad ORDER BY competition_code, season_label, team_name, shirt_number, player_name"""

_TOURNAMENT_EDITION = """SELECT competition_code AS competition, season_label AS season, wikipedia_title, logo_url, logo_license
FROM tournament_edition ORDER BY competition_code, season_label"""

_NATIONAL_TEAMS = {
    "national_team": "SELECT * EXCLUDE (retrieved_at) FROM national_team ORDER BY title",
    "national_team_record": "SELECT * FROM national_team_record ORDER BY title, seq",
    "national_team_honour": "SELECT * FROM national_team_honour ORDER BY title, seq",
    "national_team_squad": "SELECT * EXCLUDE (player_link, club_link), club_link AS club FROM national_team_squad ORDER BY title, seq",
    "national_team_alias": "SELECT * FROM national_team_alias ORDER BY alias",
}

_SELECTION = {
    "selection_match": "SELECT * FROM selection_match ORDER BY team, match_date",
    "selection_goal": "SELECT * FROM selection_goal ORDER BY team, match_date, seq",
    "selection_appearance": "SELECT * FROM selection_appearance ORDER BY team, match_date, player_title",
    "selection_callup": "SELECT * FROM selection_callup ORDER BY team, list_date, player_title",
    "selection_coach": "SELECT * FROM selection_coach ORDER BY team, start_date",
}

_TOP_SCORER = """SELECT t.competition_code AS competition, t.season_label AS season, t.rank, t.player_name, t.player_qid, t.club_name, cl.wikipedia_title AS club, t.goals
FROM top_scorer t LEFT JOIN club cl ON cl.id = t.club_id
ORDER BY t.competition_code, t.season_label, t.rank, t.player_name"""

_POINTS_ADJUSTMENT = """SELECT p.competition_code AS competition, p.season_label AS season, cl.wikipedia_title AS club, p.points, p.source_lang, p.source_title
FROM points_adjustment p JOIN club cl ON cl.id = p.club_id
ORDER BY p.competition_code, p.season_label, cl.wikipedia_title"""

_NATIONAL_TITLE = """
SELECT competition, year, team, player_name, player_qid, shirt_number, position FROM national_title ORDER BY competition, year, player_name"""

_COACH_PROFILE = """
SELECT coach_qid, birth_date, birth_year, birth_place, wikipedia_en, wikipedia_fr,
       image_url AS photo_url, image_page AS photo_page, image_license AS photo_license, image_author AS photo_author FROM coach_profile ORDER BY coach_qid"""

_COACH_CAREER = """
SELECT coach_qid, seq, start_year, end_year, years_raw, team_name, team_link, assistant FROM coach_career ORDER BY coach_qid, seq"""

_COACH = """
SELECT cl.wikipedia_title AS club, k.coach_qid, k.coach_name, k.start_date, k.end_date, k.flag
FROM club_coach k JOIN club cl ON cl.id = k.club_id ORDER BY cl.wikipedia_title, k.start_date, k.coach_name"""

_MATCH = """
SELECT m.id AS match_id, m.competition_code AS competition, m.season_label AS season, m.round, m.group_name, m.match_date, m.kickoff,
       m.home_name, m.away_name, hc.wikipedia_title AS home_club, ac.wikipedia_title AS away_club,
       m.ft_home, m.ft_away, m.ht_home, m.ht_away, m.et_home, m.et_away, m.pen_home, m.pen_away,
       m.ground, m.attendance, m.referee, m.source_ref, rs.source AS result_source
FROM match m LEFT JOIN match_result_source rs ON rs.match_id = m.id LEFT JOIN club hc ON hc.id = m.home_club_id LEFT JOIN club ac ON ac.id = m.away_club_id
ORDER BY m.competition_code, m.season_label, m.match_date NULLS LAST, m.id"""

_MATCH_GOAL = """SELECT g.match_id, g.seq, g.side, g.player_name, w.qid AS player_qid, g.minute, g.kind
FROM match_goal g LEFT JOIN player_wikidata w ON w.player_id = g.player_id ORDER BY g.match_id, g.seq"""
_MATCH_LINEUP = """SELECT l.match_id, l.side, l.seq, l.player_name, w.qid AS player_qid, l.role, l.minute, l.captain
FROM match_lineup l LEFT JOIN player_wikidata w ON w.player_id = l.player_id ORDER BY l.match_id, l.side, l.seq"""
_MATCH_CARD = """SELECT c.match_id, c.seq, c.side, c.player_name, w.qid AS player_qid, c.minute, c.kind
FROM match_card c LEFT JOIN player_wikidata w ON w.player_id = c.player_id ORDER BY c.match_id, c.seq"""
_PLAYER_OPENFOOTBALL = """SELECT w.qid AS player_qid, o.height_cm, o.birth_place
FROM player_openfootball o JOIN player_wikidata w ON w.player_id = o.player_id ORDER BY w.qid"""
_PLAYER_EXTERNAL_ID = """SELECT w.qid AS player_qid, e.transfermarkt_id, e.fbref_id
FROM player_external_id e JOIN player_wikidata w ON w.player_id = e.player_id ORDER BY w.qid"""
_MATCH_COMPETITION = """SELECT mc.code, mc.name, i.wikipedia_title, i.logo_url, i.logo_license
FROM match_competition mc LEFT JOIN competition_info i ON i.code = mc.code ORDER BY mc.code"""

_STAT_SOURCE = """
SELECT w.qid AS player_qid, p.name AS player, s.source_title, s.source_revid, s.club_rows, s.national_rows, s.lang AS source_lang
FROM player_stat_source s JOIN player p ON p.id = s.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
ORDER BY coalesce(w.qid, 'name:' || p.name), s.lang <> 'en', s.lang"""

_NATIONAL = """
SELECT w.qid AS player_qid, p.name AS player, n.seq, n.years_raw, n.team_name, n.team_link, n.caps, n.goals
FROM player_national n JOIN player p ON p.id = n.player_id LEFT JOIN player_wikidata w ON w.player_id = p.id
ORDER BY coalesce(w.qid, 'name:' || p.name), n.seq"""

def _city() -> str:
    """Ville publiée : la correction du club, sinon le siège Wikidata, sauf s'il s'agit d'un équipement."""
    city = _latin_or_english("city", "ci")
    fixes = " ".join(f"WHEN '{club}' THEN '{name}'" for club, name in CITY_FIX.items())
    return f"CASE c.wikipedia_title {fixes} ELSE CASE WHEN regexp_matches({city}, '{FACILITY}', 'i') THEN NULL ELSE {city} END END"


def _latin_or_english(col: str, label: str) -> str:
    """Texte publié tel quel s'il est en alphabet latin ; sinon son libellé anglais Wikidata (ou NULL : on n'affiche
    pas du russe, de l'arabe ou du chinois à un lecteur qui ne le lit pas)."""
    return f"CASE WHEN regexp_matches(c.{col}, '{NON_LATIN}') THEN {label}.label ELSE c.{col} END"


_SQUAD_SOURCE = """
SELECT s.label AS season, co.code AS competition, cl.wikipedia_title AS club, ss.rank, ss.source_lang, ss.source_title,
       ss.source_revid, ss.players_read, ss.players_added
FROM squad_source ss JOIN club_season cs ON cs.id = ss.club_season_id JOIN season s ON s.id = cs.season_id
JOIN competition co ON co.id = cs.competition_id JOIN club cl ON cl.id = cs.club_id
ORDER BY s.start_year, cl.wikipedia_title, ss.rank"""

_GLOBAL = {
    "club": "SELECT c.wikidata_qid, c.wikipedia_title, "
            # Le titre de la page Wikipedia anglaise suit les renommages de près, le libellé Wikidata en retard (« Lopes Tavares F.C. » pour
            # Athletic Newham) : le titre fait foi, sauf s'il porte une précision entre parenthèses (« (2023) », « (women) »).
            "CASE WHEN c.wikipedia_title IS NOT NULL AND c.wikipedia_title NOT LIKE '%(%' THEN c.wikipedia_title "
            "ELSE coalesce(le.label, c.name_en) END AS name_en, "
            "coalesce(lf.label, c.name_fr) AS name_fr, "
            f"CASE WHEN regexp_matches(c.name_local, '{NON_LATIN}') AND c.name_en IS NOT NULL THEN c.name_en "
            "WHEN c.wikipedia_title IS NOT NULL AND c.wikipedia_title NOT LIKE '%(%' AND c.name_local = coalesce(le.label, c.name_en) THEN c.wikipedia_title "
            "ELSE c.name_local END AS name_local, "
            f"CASE WHEN regexp_matches(c.nickname, '{NON_LATIN}') THEN NULL ELSE c.nickname END AS nickname, "
            "c.category, c.country_code, "
            f"c.country_iso, c.country, {_city()} AS city, "
            f"{_latin_or_english('stadium', 'st')} AS stadium, c.stadium_capacity, c.division, "
            f"{_latin_or_english('league', 'lg')} AS league, c.founded, "
            "c.colors, c.colors_hex, c.website, c.logo_url, c.logo_license, c.logo_commons_url, "
            "c.wikipedia_en_url, c.wikipedia_local_url, c.wikipedia_count, c.lon, c.lat, c.transfermarkt_id, "
            "c.fbref_id, c.worldfootball_id, "
            "EXISTS (SELECT 1 FROM club_season cs WHERE cs.club_id = c.id) AS has_squads FROM club c "
            "LEFT JOIN entity_label le ON le.qid = c.wikidata_qid AND le.lang = 'en' "
            "LEFT JOIN entity_label lf ON lf.qid = c.wikidata_qid AND lf.lang = 'fr' "
            "LEFT JOIN entity_label ci ON ci.qid = c.city_qid AND ci.lang = 'en' "
            "LEFT JOIN entity_label st ON st.qid = c.stadium_qid AND st.lang = 'en' "
            "LEFT JOIN entity_label lg ON lg.qid = c.league_qid AND lg.lang = 'en' "
            # Les clubs féminins ne sont pas publiés (le site ne couvre que le football masculin) sauf s'ils ont un effectif (volley-ball, clubs mixtes : faux positifs du motif).
            f"WHERE EXISTS (SELECT 1 FROM club_season cs WHERE cs.club_id = c.id) OR NOT regexp_matches(coalesce(c.category, '') || ' ' || coalesce(c.wikipedia_title, '') || ' ' || coalesce(c.name_en, ''), '{WOMEN_CLUB}', 'i') "
            "ORDER BY has_squads DESC, c.wikidata_qid NULLS LAST, c.id",   # les clubs à effectifs d'abord : le site ne lit que ces groupes

    "birth": "SELECT w.qid AS player_qid, strftime(b.birth_date, '%Y-%m-%d') AS birth_date, b.precision "
             "FROM player_birth b JOIN player_wikidata w ON w.player_id = b.player_id ORDER BY w.qid",
    "entity_wiki": "SELECT qid, lang, title FROM entity_wiki ORDER BY qid, lang",
    "competition": "SELECT c.code, c.name_en, c.name_fr, c.country_code, c.level, c.wikidata_qid, i.wikipedia_title, i.logo_url, i.logo_license "
                   "FROM competition c LEFT JOIN competition_info i ON i.code = c.code ORDER BY c.code",
    "season": "SELECT label, start_year, status, content_hash FROM season ORDER BY start_year",
    "country": "SELECT code, name_en, name_fr, flag FROM country_export ORDER BY code",
}


def _write(con, sql: str, out: Path, table: str, stem: str) -> dict:
    folder = out / table
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f".{stem}.tmp"
    rg = ", ROW_GROUP_SIZE 2048" if table == "club" else ""      # petits groupes : la lecture par plages ne télécharge que les groupes utiles
    con.execute(f"COPY ({sql}) TO '{tmp}' (FORMAT PARQUET, COMPRESSION ZSTD{rg})")
    digest = hashlib.sha256(tmp.read_bytes()).hexdigest()
    final = folder / f"{stem}.{digest[:8]}.parquet"
    os.replace(tmp, final)
    rows = con.execute(f"SELECT count(*) FROM read_parquet('{final}')").fetchone()[0]
    return {"path": final.relative_to(out).as_posix(), "sha256": digest, "rows": rows}


def export_all(con: duckdb.DuckDBPyConnection, out_dir: str | Path) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    # Nationalité brute -> code de drapeau : table temporaire jointe dans la requête d'effectif.
    con.execute("CREATE OR REPLACE TEMP TABLE nat_map (raw VARCHAR PRIMARY KEY, flag VARCHAR)")
    for (raw,) in con.execute("SELECT DISTINCT nationality_raw FROM player_club_season "
                              "WHERE nationality_raw IS NOT NULL").fetchall():
        flag = flag_code(raw)
        if flag:
            con.execute("INSERT INTO nat_map VALUES (?, ?)", [raw, flag])
    # Pays couverts : nom fr/en + code de drapeau (le site n'embarque aucune liste de pays).
    con.execute("CREATE OR REPLACE TEMP TABLE country_export (code VARCHAR PRIMARY KEY, name_en VARCHAR, name_fr VARCHAR, flag VARCHAR)")
    for code, en, fr in con.execute("SELECT code, name_en, name_fr FROM country").fetchall():
        con.execute("INSERT INTO country_export VALUES (?, ?, ?, ?)", [code, en, fr, flag_code(code) or flag_code(en)])
    manifest: dict = {
        "format": 1,
        "schema_version": con.execute("SELECT max(version) FROM schema_migrations").fetchone()[0],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seasons": {}, "tables": {},
    }
    for sid, label, status, chash in con.execute(
            "SELECT id, label, status, content_hash FROM season ORDER BY start_year").fetchall():
        n_cs, with_squad, gaps = con.execute("""
            SELECT count(*), count(*) FILTER (WHERE EXISTS (SELECT 1 FROM player_club_season p WHERE p.club_season_id = cs.id)),
                   count(*) FILTER (WHERE EXISTS (SELECT 1 FROM known_gap k WHERE k.club_season_id = cs.id))
            FROM club_season cs WHERE cs.season_id = ?""", [sid]).fetchone()
        stem = label.replace("/", "-")
        manifest["seasons"][label] = {
            "status": status, "content_hash": chash,
            "coverage": {"club_seasons": n_cs, "with_squad": with_squad, "known_gaps": gaps},
            "files": {
                "squad": _write(con, _SQUAD.format(sid=int(sid)), out, "squad", stem),
                "club_season": _write(con, _CLUB_SEASON.format(sid=int(sid)), out, "club_season", stem),
            },
        }
    for name, sql in _GLOBAL.items():
        manifest["tables"][name] = _write(con, sql, out, name, name)
    manifest["tables"]["career"] = _write(con, _CAREER, out, "career", "career")
    manifest["tables"]["national"] = _write(con, _NATIONAL, out, "national", "national")
    consolidate(con)                                                     # `stat_club` : pages des joueurs, complétées par les pages « saison du club »
    if con.execute("SELECT count(*) FROM club_season_stat").fetchone()[0]:
        manifest["tables"]["club_page_stat"] = _write(con, _CLUB_PAGE_STAT, out, "club_page_stat", "club_page_stat")
    for name, sql in (("stat_club", _STAT_CLUB), ("stat_national", _STAT_NATIONAL), ("stat_source", _STAT_SOURCE)):
        if con.execute(f"SELECT count(*) FROM player_{name}").fetchone()[0]:           # table publiée seulement si `stats` a été lancé
            manifest["tables"][name] = _write(con, sql, out, name, name)
    if con.execute("SELECT count(*) FROM competition_winner").fetchone()[0]:               # palmarès : publié seulement si `honours` a été lancé
        manifest["tables"]["winner"] = _write(con, _WINNER, out, "winner", "winner")
    if con.execute("SELECT count(*) FROM award_ranking").fetchone()[0]:                      # classements publiés seulement si `awards` a été lancé
        manifest["tables"]["award"] = _write(con, _AWARD, out, "award", "award")
    if con.execute("SELECT count(*) FROM player_rating").fetchone()[0]:                      # cartes des joueurs : publiées seulement si `ratings` a été lancé
        manifest["tables"]["player_rating"] = _write(con, _RATING, out, "player_rating", "player_rating")
    if con.execute("SELECT count(*) FROM player_value").fetchone()[0]:                       # indice de valeur : publié seulement si `values` a été lancé
        manifest["tables"]["player_value"] = _write(con, _VALUE, out, "player_value", "player_value")
    if con.execute("SELECT count(*) FROM transfer").fetchone()[0]:                           # transferts des listes de Wikipédia : publiés seulement si `transfer-lists` a été lancé
        manifest["tables"]["transfer"] = _write(con, _TRANSFER, out, "transfer", "transfer")
    if con.execute("SELECT count(*) FROM top_scorer").fetchone()[0]:                         # classements des buteurs : publiés seulement si `topscorers` a été lancé
        manifest["tables"]["top_scorer"] = _write(con, _TOP_SCORER, out, "top_scorer", "top_scorer")
    if con.execute("SELECT count(*) FROM points_adjustment").fetchone()[0]:                  # retraits de points : publiés seulement si `deductions` a été lancé
        manifest["tables"]["points_adjustment"] = _write(con, _POINTS_ADJUSTMENT, out, "points_adjustment", "points_adjustment")
    if con.execute("SELECT count(*) FROM competition_brand").fetchone()[0]:                  # nom et logo par saison : publiés seulement si `brands` a été lancé
        manifest["tables"]["competition_brand"] = _write(con, "SELECT * FROM competition_brand ORDER BY code, from_year", out, "competition_brand", "competition_brand")
    if con.execute("SELECT count(*) FROM tournament_squad").fetchone()[0]:
        manifest["tables"]["tournament_squad"] = _write(con, _TOURNAMENT_SQUAD, out, "tournament_squad", "tournament_squad")
    if con.execute("SELECT count(*) FROM tournament_edition").fetchone()[0]:
        manifest["tables"]["tournament_edition"] = _write(con, _TOURNAMENT_EDITION, out, "tournament_edition", "tournament_edition")
    if con.execute("SELECT count(*) FROM selection_match").fetchone()[0]:                    # équipe de France : publiée seulement si `selection` a été lancé
        for name, sql in _SELECTION.items():
            manifest["tables"][name] = _write(con, sql, out, name, name)
    if con.execute("SELECT count(*) FROM national_team").fetchone()[0]:                      # fiches des sélections : publiées seulement si `teams` a été lancé
        for name, sql in _NATIONAL_TEAMS.items():
            manifest["tables"][name] = _write(con, sql, out, name, name)
    if con.execute("SELECT count(*) FROM national_title").fetchone()[0]:                     # titres en sélection : publiés seulement si `nationals` a été lancé
        manifest["tables"]["national_title"] = _write(con, _NATIONAL_TITLE, out, "national_title", "national_title")
    if con.execute("SELECT count(*) FROM club_coach").fetchone()[0]:                         # entraîneurs : publiés seulement si `coaches` a été lancé
        manifest["tables"]["coach"] = _write(con, _COACH, out, "coach", "coach")
        if con.execute("SELECT count(*) FROM coach_profile").fetchone()[0]:                  # fiches (naissance, Wikipedia) : publiées seulement si `coaches` les a lues
            manifest["tables"]["coach_profile"] = _write(con, _COACH_PROFILE, out, "coach_profile", "coach_profile")
        if con.execute("SELECT count(*) FROM coach_career").fetchone()[0]:                    # carrières d'infobox : publiées seulement si `coaches` les a lues
            manifest["tables"]["coach_career"] = _write(con, _COACH_CAREER, out, "coach_career", "coach_career")
    if con.execute("SELECT count(*) FROM match").fetchone()[0]:                              # matchs : publiés seulement si `matches` a été lancé
        manifest["tables"]["match"] = _write(con, _MATCH, out, "match", "match")
        manifest["tables"]["match_competition"] = _write(con, _MATCH_COMPETITION, out, "match_competition", "match_competition")
        manifest["tables"]["match_goal"] = _write(con, _MATCH_GOAL, out, "match_goal", "match_goal")
        if con.execute("SELECT count(*) FROM match_lineup").fetchone()[0]:
            manifest["tables"]["match_lineup"] = _write(con, _MATCH_LINEUP, out, "match_lineup", "match_lineup")
            manifest["tables"]["match_card"] = _write(con, _MATCH_CARD, out, "match_card", "match_card")
    if con.execute("SELECT count(*) FROM player_openfootball").fetchone()[0]:                # taille et lieu d'OpenFootball : publiés seulement si `players-data` a été lancé
        manifest["tables"]["player_openfootball"] = _write(con, _PLAYER_OPENFOOTBALL, out, "player_openfootball", "player_openfootball")
    if con.execute("SELECT count(*) FROM player_external_id").fetchone()[0]:                 # Transfermarkt et FBref (Wikidata) : publiés seulement si `enrich --what playerids` a été lancé
        manifest["tables"]["player_external_id"] = _write(con, _PLAYER_EXTERNAL_ID, out, "player_external_id", "player_external_id")
    manifest["tables"]["player_profile"] = _write(con, _PROFILE, out, "player_profile", "player_profile")
    manifest["tables"]["squad_source"] = _write(con, _SQUAD_SOURCE, out, "squad_source", "squad_source")
    manifest["tables"]["known_gap"] = _write(con, """
        SELECT s.label AS season, cl.wikipedia_title AS club, k.reason
        FROM known_gap k JOIN club_season cs ON cs.id = k.club_season_id
        JOIN season s ON s.id = cs.season_id JOIN club cl ON cl.id = cs.club_id
        ORDER BY s.start_year, cl.wikipedia_title""", out, "known_gap", "known_gap")
    manifest["tables"]["competition_club"] = _write(con, """
        SELECT s.label AS season, co.code AS competition, cl.wikipedia_title AS club
        FROM club_season cs JOIN season s ON s.id = cs.season_id JOIN competition co ON co.id = cs.competition_id
        JOIN club cl ON cl.id = cs.club_id
        UNION
        SELECT s.label, co.code, cl.wikipedia_title
        FROM competition_entry e JOIN season s ON s.id = e.season_id JOIN competition co ON co.id = e.competition_id
        JOIN club cl ON cl.id = e.club_id
        ORDER BY 1, 2, 3""", out, "competition_club", "competition_club")
    from openfootball.worksnap import export_work
    manifest["work"] = export_work(con, out)             # tables de travail (mouvements, prêts, libellés…) : une base restaurée ne les perd plus ; le site ne les lit pas
    manifest["home"] = _write_home(con, out, manifest)
    (out / "SCHEMA.md").write_text(build_schema_doc(out, manifest, "en"), encoding="utf-8")      # dictionnaire de données, joint à la release
    (out / "SCHEMA.fr.md").write_text(build_schema_doc(out, manifest, "fr"), encoding="utf-8")
    manifest["docs"] = {"schema": "SCHEMA.md", "schema_fr": "SCHEMA.fr.md"}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


# À la une de l'accueil : listes FIXES (QID Wikidata, dans l'ordre d'affichage), pas un classement : un classement par notoriété
# laissait entrer n'importe quel club ajouté plus tard (Coritiba avec le Brésil).
HOME_COMPETITIONS = ("ENG-PL", "UEFA-CL", "UEFA-EL", "DEU-BL", "ESP-LL", "ITA-SA", "FRA-L1", "USA-MLS")
HOME_CLUBS = ("Q9617", "Q18656", "Q1130849", "Q132885", "Q15789", "Q41420", "Q8682", "Q7156", "Q8701", "Q1543", "Q631", "Q1422")
# Arsenal, Manchester United, Liverpool, Marseille, Bayern, Dortmund, Real Madrid, Barcelone, Atlético, AC Milan, Inter, Juventus


def _write_home(con, out: Path, manifest: dict) -> dict:
    """`home.<sha8>.json` : de quoi afficher l'accueil sans attendre le moteur de requêtes (DuckDB-WASM, ≈ 8 Mo).
    `countries[].clubs` compte les clubs qui ont de VRAIS joueurs : une ligne `club_season` sans joueur (résultats, classement) ne fait pas un effectif,
    sinon la Bulgarie (53 clubs, 4 avec un effectif) passait avant les Pays-Bas (30 sur 31)."""
    squads = ", ".join(f"'{(out / s['files']['squad']['path']).as_posix()}'" for s in manifest["seasons"].values())
    players = con.execute(f"SELECT count(DISTINCT coalesce(player_qid, 'n:' || player)) FROM read_parquet([{squads}], union_by_name=true)").fetchone()[0] if squads else 0
    countries = [{"code": c, "name_en": en, "name_fr": fr, "flag": flag, "comps": comps, "clubs": clubs}
                 for c, en, fr, flag, comps, clubs in con.execute("""
        SELECT ce.code, ce.name_en, ce.name_fr, ce.flag,
               (SELECT count(*) FROM competition x WHERE x.country_code = ce.code),
               (SELECT count(*) FROM club c WHERE c.country_code = ce.code AND EXISTS (SELECT 1 FROM club_season cs JOIN player_club_season p ON p.club_season_id = cs.id WHERE cs.club_id = c.id))
        FROM country_export ce ORDER BY ce.code""").fetchall() if comps]
    clubs = [{"wikipedia_title": t, "name_en": en, "name_fr": fr, "logo_url": logo, "colors_hex": colors, "season": season}
             for t, en, fr, logo, colors, season in con.execute(f"""
        SELECT c.wikipedia_title, coalesce(le.label, c.name_en), coalesce(lf.label, c.name_fr), c.logo_url, c.colors_hex,
               (SELECT max(s.label) FROM club_season cs JOIN season s ON s.id = cs.season_id
                WHERE cs.club_id = c.id AND EXISTS (SELECT 1 FROM player_club_season p WHERE p.club_season_id = cs.id))
        FROM club c
        LEFT JOIN entity_label le ON le.qid = c.wikidata_qid AND le.lang = 'en'
        LEFT JOIN entity_label lf ON lf.qid = c.wikidata_qid AND lf.lang = 'fr'
        WHERE EXISTS (SELECT 1 FROM club_season cs WHERE cs.club_id = c.id AND EXISTS (SELECT 1 FROM player_club_season p WHERE p.club_season_id = cs.id))
          AND c.wikidata_qid IN ({", ".join("?" for _ in HOME_CLUBS)})
        ORDER BY list_position(?, c.wikidata_qid)""", [*HOME_CLUBS, list(HOME_CLUBS)]).fetchall()]
    marks = ", ".join("?" for _ in HOME_COMPETITIONS)
    by_code = {r[0]: {"code": r[0], "name_en": r[1], "name_fr": r[2], "country_code": r[3], "logo_url": r[4], "flag": r[5]}
               for r in con.execute(f"""SELECT co.code, co.name_en, co.name_fr, co.country_code, i.logo_url, ce.flag
                                        FROM competition co LEFT JOIN competition_info i ON i.code = co.code
                                        LEFT JOIN country_export ce ON ce.code = co.country_code
                                        WHERE co.code IN ({marks})""", list(HOME_COMPETITIONS)).fetchall()}
    competitions = [by_code[c] for c in HOME_COMPETITIONS if c in by_code]
    body = json.dumps({"stats": {"clubs": con.execute("SELECT count(*) FROM club").fetchone()[0], "players": players},
                       "countries": countries, "clubs": clubs, "competitions": competitions}, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(body.encode()).hexdigest()
    path = out / "home" / f"home.{digest[:8]}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return {"path": path.relative_to(out).as_posix(), "sha256": digest}


def pack(out_dir: str | Path, archive: str | Path) -> Path:
    """Archive unique pour la release GitHub (les assets sont plats, l'arbre Parquet ne l'est pas).
    Le workflow Pages la dézippe dans `site/data/`. Ordre et métadonnées normalisés."""
    out, archive = Path(out_dir), Path(archive)
    archive.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in out.rglob("*") if p.is_file() and not p.name.startswith("."))

    def norm(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mtime = 0
        return info

    with archive.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w") as tar:        # mtime=0 : l'en-tête gzip ne doit pas dater l'archive
        for f in files:
            tar.add(f, arcname=f.relative_to(out).as_posix(), filter=norm)
    return archive


def verify_continuity(new: dict, previous: dict | None) -> list[str]:
    """Garde D9 : une saison figée de la release précédente doit être inchangée dans la nouvelle."""
    if previous is None:
        return []
    errors = []
    for label, old in previous.get("seasons", {}).items():
        if old.get("status") != "frozen":
            continue
        cur = new.get("seasons", {}).get(label)
        if cur is None:
            errors.append(f"{label}: saison figée absente de la nouvelle release")
        elif cur.get("status") != "frozen":
            errors.append(f"{label}: n'est plus figée")
        elif cur.get("content_hash") != old.get("content_hash"):
            errors.append(f"{label}: empreinte modifiée ({old.get('content_hash', '')[:10]}… -> "
                          f"{(cur.get('content_hash') or '')[:10]}…)")
    return errors
