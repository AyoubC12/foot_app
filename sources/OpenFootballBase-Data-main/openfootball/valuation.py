"""Valeur estimée des joueurs en activité, en euros, saison par saison (depuis 2000–01).

Modèle calibré en local sur les valeurs de marché de Transfermarkt (jeu « player-scores » de dcaribou, non redistribué ni copié dans la base) :
régression du log de la valeur, à la fin de chaque saison, sur des variables que la base connaît, avec un effet par saison (l'inflation du marché),
puis un recalage cubique pour que les stars ne soient pas tirées vers la moyenne. Variables : niveau sportif des matchs de la saison et de la précédente
(force du championnat x poids de la division), matchs, buts et passes décisives par match, âge (courbe à plis : repli après 27 puis 31 ans, pas de bonus
de jeunesse au-delà de ce que les matchs apportent), poste, présence du club en coupe d'Europe, sélections, titres et distinctions, et la notoriété du joueur (nombre d'éditions linguistiques de Wikipédia
qui ont sa page, table `player_sitelinks`), seul signal de superstar que la base ait.
Ordre de grandeur, pas un prix de transfert : erreur médiane d'un facteur 1,66 sur un échantillon de test (R² 0,73 sur le log). Les premières versions
reprenaient les bêtas de l'article du CIES Football Observatory (Poli, Besson et Ravenel, 2024) ; la calibration locale les remplace.
Limites : classement UEFA, sélections, palmarès et notoriété pris tels qu'aujourd'hui ; saison en cours prolongée par la précédente ; l'effet de saison au-delà de 2025 est celui de 2025.
"""
from __future__ import annotations

import math
import os
import re
import time
from pathlib import Path
from datetime import date
from typing import Callable

import duckdb

NON_UEFA_MAX = 0.6                              # un championnat hors UEFA ne dépasse pas ce niveau (rang FIFA de la sélection x 0,55, faute de classement par confédération)
DEFAULT_STRENGTH = 0.1                          # pays ou club inconnu
DIVISION_WEIGHT = {1: 1.0, 2: 0.5, 3: 0.25}     # puis 0,125 ; division inconnue : 0,25
FIRST_SEASON = 2000                              # avant, trop peu de joueurs ont des statistiques de club pour un classement par saison

# Coefficients du log de la valeur (voir scripts/calibrate_value/README.md pour la méthode). Variables : voir _VALUE_FEATURES.
VALUE_COEF = {
    "level_r": -0.1152,
    "level_p": -0.2095,
    "lapps_r": 0.0396,
    "lapps_p": 0.0479,
    "rate_fw_r": -0.3064,
    "rate_o_r": -0.5122,
    "rate_p": 0.4874,
    "inter": 0.0995,
    "europe": 0.6685,
    "gk": 0.0532,
    "df": 0.2335,
    "mf": 0.2281,
    "age_y": 0.2156,
    "age_y2": 0.0079,
    "age_h1": -0.0956,
    "age_h2": -0.2047,
    "ast_r": 1.5946,
    "ast_p": 0.4779,
    "lcaps": -0.3289,
    "lawards": 0.0057,
    "ltitles": 0.0507,
    "y_lvl": -0.2027,
    "y_apps": -0.0678,
    "lvl_apps": 0.2259,
    "fame": 1.3518,
    "fame_rate": 0.3050,
    "fame_lvl": -0.0574,
    "fame_age": 0.0273,
    "fame2": -0.0190,
    "fame_caps": 0.0881,
    "fame_eu": -0.0921,
    "fame_apps": -0.0427,
    "fame_gk": 0.0589,
    "fame_df": -0.0129,
    "rate_apps": 0.5857,
    "rate2": -1.7758,
    "ast_fw": -0.3150,
    "eu_age": -0.0502,
    "eu_apps": 0.0183,
    "caps_age": -0.0030,
    "lvl_gk": 0.0788,
    "lvl_df": 0.0470,
    "age_h3": 0.0760,
    "age_y3": 0.0849,
    "lvl2": 0.3680,
    "lvlp_apps": 0.2232,
    "cfame": -0.4222,
    "cf_rate": -0.1411,
    "cf_apps": 0.0965,
    "cf_fame": -0.1970,
    "cf_age": 0.0221,
    "cf2": 0.2319,
}
YEAR_EFFECT = {2003: 8.820, 2004: 8.980, 2005: 8.983, 2006: 9.167, 2007: 9.252, 2008: 9.280, 2009: 9.284, 2010: 9.328, 2011: 9.318, 2012: 9.329, 2013: 9.342, 2014: 9.374, 2015: 9.395, 2016: 9.432, 2017: 9.651, 2018: 9.822, 2019: 9.811, 2020: 9.888, 2021: 9.914, 2022: 9.985, 2023: 10.171, 2024: 10.302, 2025: 10.491}
STAGE2 = (12.1282, 0.7313, 0.1162, -0.0132)                 # recalage : log valeur = a + b*(p-12) + c*(p-12)^2 + d*(p-12)^3
EUR_FLOOR = 50_000
EUR_CEIL = 200_000_000                                       # le plus haut de la calibration (Transfermarkt n'a jamais dépassé 200 M€)
STAGE2_LINEAR_FROM = 5.0                                     # p - 12 au-delà duquel le recalage devient une droite
SMEAR, SMEAR_PIVOT, SMEAR_EXP = 0.3, 8e6, 0.7                    # le modèle prédit la médiane ; une somme (effectif) est une moyenne : de +45 % pour les petites valeurs à rien en haut (mesuré sur le test)
LAST_EFFECT_YEAR = 2025                                      # dernière saison calibrée : les suivantes reprennent son effet club
CLUB_EFFECT_FILE = str(Path(__file__).parent / "data" / "club_value_effect.csv")
STAGE2_LINEAR_BELOW = -2.5                                   # idem vers le bas (le cubique remonterait pour les très petites valeurs)
# Écart de poste au-dessus de ~1,2 M€ (en log, progressif jusqu'à ~9 M€) : à stats égales, le marché paie plus les défenseurs et gardiens que le modèle (mesuré sur la calibration).
POS_BOOST = {"DF": 0.12, "GK": 0.10, "MF": 0.03, "FW": -0.03}
# Ancrage sur les prix de transfert réels (table `transfer`, prix publiés par les listes de Wikipédia). L'écart entre le prix (en euros) et la valeur du modèle à la fenêtre prédit l'écart
# du modèle à Transfermarkt, de moins en moins avec le temps ; poids mesurés par régression sur les valeurs Transfermarkt (3 500 transferts d'été, 660 d'hiver), indexés par t - y :
# t = saison de la valeur (« 2015–16 » : 2015), y = saison de la fenêtre (« 2015/16 » : 2015). Été : le prix suit la valeur de fin de saison précédente (t = y - 1) ; hiver : la saison de la fenêtre.
FEE_WEIGHT = {"summer": {-2: 0.12, -1: 0.38, 0: 0.20, 1: 0.14, 2: 0.12, 3: 0.08, 4: 0.05},
              "winter": {-1: 0.10, 0: 0.31, 1: 0.12, 2: 0.08, 3: 0.07, 4: 0.07}}
FEE_RESIDUAL_MAX = 1.5                                       # écart prix / modèle plafonné (en log : x4,5) : un prix mal lu ou un montant lié à des bonus ne doit pas tout déplacer
STAGE2_TAIL = 1.0                                            # pente de cette droite, en part de la tangente (le haut de l'échelle est peu sûr : on ne l'étire qu'à moitié)

# Expression SQL de chaque variable, sur les colonnes de la table _feat (+ passes décisives par match et palmarès, joints plus bas).
_VALUE_FEATURES = {
    "level_r": "level_r",
    "level_p": "level_p",
    "lapps_r": "ln(1+apps_r)",
    "lapps_p": "ln(1+apps_p)",
    "rate_fw_r": "rate_r*CAST(coalesce(position='FW', false) AS INTEGER)",
    "rate_o_r": "rate_r*CAST(coalesce(position<>'FW', true) AS INTEGER)",
    "rate_p": "rate_p",
    "inter": "CAST(international AS INTEGER)",
    "europe": "europe_r",
    "gk": "CAST(coalesce(position='GK', false) AS INTEGER)",
    "df": "CAST(coalesce(position='DF', false) AS INTEGER)",
    "mf": "CAST(coalesce(position='MF', false) AS INTEGER)",
    "age_y": "least(0, age-23)",
    "age_y2": "least(0, age-23)*least(0, age-23)",
    "age_h1": "greatest(0, age-27)",
    "age_h2": "greatest(0, age-31)",
    "ast_r": "ast_r",
    "ast_p": "ast_p",
    "lcaps": "ln(1+coalesce(caps,0))",
    "lawards": "ln(1+coalesce(awards_pts,0))",
    "ltitles": "ln(1+coalesce(titles,0))",
    "y_lvl": "least(0, age-23)*level_r",
    "y_apps": "least(0, age-23)*ln(1+apps_r)",
    "lvl_apps": "level_r*ln(1+apps_r)",
    "fame": "lfame",
    "fame_rate": "lfame*rate_r",
    "fame_lvl": "lfame*level_r",
    "fame_age": "lfame*least(0, age-23)",
    "fame2": "lfame*lfame",
    "fame_caps": "lfame*ln(1+coalesce(caps,0))",
    "fame_eu": "lfame*europe_r",
    "fame_apps": "lfame*ln(1+apps_r)",
    "fame_gk": "lfame*CAST(coalesce(position='GK', false) AS INTEGER)",
    "fame_df": "lfame*CAST(coalesce(position='DF', false) AS INTEGER)",
    "rate_apps": "rate_r*ln(1+apps_r)",
    "rate2": "rate_r*rate_r",
    "ast_fw": "ast_r*CAST(coalesce(position='FW', false) AS INTEGER)",
    "eu_age": "europe_r*greatest(0, age-27)",
    "eu_apps": "europe_r*ln(1+apps_r)",
    "caps_age": "ln(1+coalesce(caps,0))*greatest(0, age-27)",
    "lvl_gk": "level_r*CAST(coalesce(position='GK', false) AS INTEGER)",
    "lvl_df": "level_r*CAST(coalesce(position='DF', false) AS INTEGER)",
    "age_h3": "greatest(0, age-34)",
    "age_y3": "greatest(0, 19-age)",
    "lvl2": "level_r*level_r",
    "lvlp_apps": "level_p*ln(1+apps_p)",
    "cfame": "cfame_r",
    "cf_rate": "cfame_r*rate_r",
    "cf_apps": "cfame_r*ln(1+apps_r)",
    "cf_fame": "cfame_r*lfame",
    "cf_age": "cfame_r*least(0, age-23)",
    "cf2": "cfame_r*cfame_r",
}


def parse_uefa_ranking(wikitext: str) -> list[tuple[str, float]]:
    """(code drapeau FIFA, total des cinq saisons) dans l'ordre du tableau « Current ranking » de la page « UEFA coefficient »."""
    a = wikitext.index("===Current ranking===")
    table = re.sub(r"<!--.*?-->|<ref.*?</ref>|<ref[^>]*/>", "", wikitext[a:wikitext.index("|}", a)], flags=re.S)
    out = []
    for row in table.split("\n|-")[2:]:
        flag = re.search(r"\{\{flagicon\|(\w+)\}\}", row)
        nums = re.findall(r"\|\s*'*(\d+\.\d{3})'*", row)
        if flag and nums:
            out.append((flag.group(1), float(nums[-1])))
    return out


def import_uefa_ranking(con: duckdb.DuckDBPyConnection, wp, *, log: Callable[[str], None] = print) -> int:
    """Remplace `uefa_country_coefficient` par le classement courant de la page Wikipedia « UEFA coefficient »."""
    from openfootball.countries import country_of_fifa
    page = wp.get_pages(["UEFA coefficient"])[0]
    if not page.wikitext:
        raise RuntimeError("page « UEFA coefficient » introuvable")
    m = re.search(r"As of (\d{1,2} \w+ \d{4})", page.wikitext)
    rows, seen = [], set()
    for rank, (flag, coef) in enumerate(parse_uefa_ranking(page.wikitext), 1):
        code = country_of_fifa(flag)[0]
        if code and code not in seen:                                   # les Féroé sont rattachées au Danemark : on garde la mieux classée
            seen.add(code)
            rows.append((code, rank, coef, m.group(1) if m else None))
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM uefa_country_coefficient")
        con.executemany("INSERT INTO uefa_country_coefficient VALUES (?, ?, ?, ?)", rows)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    log(f"  classement UEFA : {len(rows)} associations")
    return len(rows)


_NOT_LANGUAGE = {"commonswiki", "specieswiki", "metawiki", "wikidatawiki", "mediawikiwiki"}


def import_sitelinks(con: duckdb.DuckDBPyConnection, *, log: Callable[[str], None] = print, pause: float = 0.4) -> int:
    """Remplit `player_sitelinks` (nombre d'éditions linguistiques de Wikipédia par joueur, depuis Wikidata) pour les joueurs qui n'y sont pas encore.
    Reprenable : chaque lot de 50 est enregistré avant le suivant. Retourne le nombre de joueurs ajoutés."""
    import requests
    todo = [r[0] for r in con.execute("""SELECT DISTINCT w.qid FROM player_wikidata w JOIN player_birth b ON b.player_id = w.player_id
        WHERE w.qid NOT IN (SELECT qid FROM player_sitelinks) ORDER BY 1""").fetchall()]
    contact = os.environ.get("OPENFOOTBALL_CONTACT", "unset")
    session = requests.Session()
    session.headers["User-Agent"] = f"OpenFootballBaseBot/0.1 (open football squads project; contact: {contact})"
    added = 0
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        for attempt in range(4):
            r = session.get("https://www.wikidata.org/w/api.php", timeout=60, params={"action": "wbgetentities", "ids": "|".join(batch), "props": "sitelinks", "format": "json"})
            if r.status_code == 200:
                break
            time.sleep(3 * (attempt + 1))
        else:
            raise RuntimeError(f"Wikidata : HTTP {r.status_code} pour un lot de joueurs")
        rows = [(q, sum(1 for k in e.get("sitelinks", {}) if k.endswith("wiki") and k not in _NOT_LANGUAGE)) for q, e in r.json().get("entities", {}).items() if "missing" not in e]
        con.executemany("INSERT OR REPLACE INTO player_sitelinks (qid, sitelinks) VALUES (?, ?)", rows)
        added += len(rows)
        if (i // 50) % 20 == 0:
            log(f"  notoriété : {i + len(batch)}/{len(todo)}")
        time.sleep(pause)
    log(f"  notoriété : {added} joueurs ajoutés")
    return added


def _season_label(start: int) -> str:
    return f"{start}–{str(start + 1)[2:]}"


def _anchor_on_fees(con: duckdb.DuckDBPyConnection) -> int:
    """Rapproche la valeur d'un joueur des prix de transfert connus (`FEE_WEIGHT`). Pour chaque transfert payant lié à un joueur : écart r = log(prix en euros) - log(valeur du modèle à la fenêtre),
    puis chaque saison du joueur gagne poids x r (le transfert dont le poids est le plus fort pour cette saison). À lancer dans la transaction de `compute_values`, une fois `player_value` remplie ;
    la calibration Transfermarkt (`scripts/calibrate_value`) lit les variables avant ce recalage. Retourne le nombre de lignes déplacées."""
    w = ", ".join(f"('{k}', {d}, {x})" for k, tab in FEE_WEIGHT.items() for d, x in tab.items())
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _pv AS SELECT player_id, try_cast(left(season, 4) AS INTEGER) AS t, value_eur FROM player_value""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _adj AS
        WITH ev AS (SELECT player_id, try_cast(left(season, 4) AS INTEGER) AS y, transfer_window AS win, avg(ln(fee_eur)) AS lf
                    FROM transfer WHERE kind = 'transfer' AND fee_kind = 'fee' AND fee_eur > 0 AND player_id IS NOT NULL GROUP BY 1, 2, 3),
             res AS (SELECT e.player_id, e.y, e.win,
                            greatest(-{FEE_RESIDUAL_MAX}, least({FEE_RESIDUAL_MAX},
                                e.lf - CASE e.win WHEN 'summer' THEN ln(a.value_eur) ELSE 0.5 * (ln(a.value_eur) + ln(b.value_eur)) END)) AS r
                     FROM ev e JOIN _pv a ON a.player_id = e.player_id AND a.t = e.y - 1
                     LEFT JOIN _pv b ON b.player_id = e.player_id AND b.t = e.y
                     WHERE e.win = 'summer' OR b.value_eur IS NOT NULL),
             wt(win, d, w) AS (VALUES {w})
        SELECT r.player_id, r.y + wt.d AS t, wt.w * r.r AS adj
        FROM res r JOIN wt ON wt.win = r.win
        QUALIFY row_number() OVER (PARTITION BY r.player_id, r.y + wt.d ORDER BY wt.w DESC, r.y DESC) = 1""")
    pivot = f"{SMEAR_PIVOT}"
    con.execute(f"""UPDATE player_value SET score = n.s,
            value_eur = CAST(greatest({EUR_FLOOR}, round(least({EUR_CEIL}, exp(n.s) * (1 + {SMEAR} / (1 + power(exp(n.s) / {pivot}, {SMEAR_EXP})))) / 10000) * 10000) AS BIGINT),
            value_index = CAST(greatest(1, least(100, round(100 * ln(greatest(exp(n.s), {EUR_FLOOR}) / {EUR_FLOOR}) / ln(2e8 / {EUR_FLOOR})))) AS INTEGER)
        FROM (SELECT v.player_id, v.season, round(least(ln({EUR_CEIL}), v.score + a.adj), 4) AS s FROM player_value v
              JOIN _adj a ON a.player_id = v.player_id AND a.t = try_cast(left(v.season, 4) AS INTEGER)) n
        WHERE player_value.player_id = n.player_id AND player_value.season = n.season""")
    return con.execute("SELECT count(*) FROM _adj a JOIN _pv p ON p.player_id = a.player_id AND p.t = a.t").fetchone()[0]


def compute_values(con: duckdb.DuckDBPyConnection, *, today: date | None = None, first: int = FIRST_SEASON, log: Callable[[str], None] = print) -> int:
    """Remplace `player_value` : un indice par joueur et par saison depuis `first`. À lancer après `ratings` (statut d'international et poste) et `uefa-ranking`.
    Pour la saison t, « récent » = la saison t et « avant » = la saison t-1 ; l'âge est celui du 30 juin qui la clôt (ou d'aujourd'hui pour la saison en cours)."""
    from openfootball.countries import country_of_fifa
    today = today or date.today()
    cur = today.year if today.month >= 7 else today.year - 1          # la saison en cours a commencé en `cur`
    # Force des championnats : UEFA par la racine du coefficient rapporté au premier ; ailleurs, la force de la sélection du pays (rang FIFA).
    # Le classement UEFA est celui d'aujourd'hui, appliqué à toutes les saisons (pas d'historique en base).
    strength: dict[str, float] = {}
    top = con.execute("SELECT max(coefficient) FROM uefa_country_coefficient").fetchone()[0]
    for code, coef in con.execute("SELECT country_code, coefficient FROM uefa_country_coefficient").fetchall():
        strength[code] = (coef / top) ** 0.5
    for fifa, rank, high in con.execute("SELECT fifa_code, rank, rank_high FROM national_team WHERE fifa_code IS NOT NULL AND rank IS NOT NULL").fetchall():
        code = country_of_fifa(fifa)[0]
        if code and code not in strength:
            s = max(0.0, min(1.0, 1 - math.log((rank * (high or rank)) ** 0.5) / math.log(200)))
            strength[code] = min(NON_UEFA_MAX, 0.55 * s)
    con.execute("CREATE OR REPLACE TEMP TABLE _league (country_code VARCHAR, strength DOUBLE)")
    con.executemany("INSERT INTO _league VALUES (?, ?)", list(strength.items()))
    div = " ".join(f"WHEN {k} THEN {v}" for k, v in DIVISION_WEIGHT.items())
    con.execute("""CREATE OR REPLACE TEMP TABLE _clubs AS
        SELECT c.id AS club_id, c.wikipedia_title AS link, l.strength AS league, c.division
        FROM club c LEFT JOIN _league l ON l.country_code = c.country_code
        WHERE c.wikipedia_title IS NOT NULL QUALIFY row_number() OVER (PARTITION BY c.wikipedia_title ORDER BY c.id) = 1""")
    # Le club d'une ligne de statistiques : le titre exact, sinon un autre titre Wikipédia du même club (entity_wiki : redirections, autres graphies),
    # sinon le titre sans ponctuation ni accents (« Paris Saint-Germain FC » et « F.C. »). Sans cela, le PSG de Mbappé valait la ligue par défaut.
    norm = "regexp_replace(lower(strip_accents({})), '[^a-z0-9]', '', 'g')"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _lk AS
        SELECT 1 AS kind, link AS key, club_id FROM _clubs
        UNION ALL SELECT * FROM (SELECT 2, e.title, c.club_id FROM entity_wiki e JOIN club k ON k.wikidata_qid = e.qid JOIN _clubs c ON c.club_id = k.id
                                 QUALIFY row_number() OVER (PARTITION BY e.title ORDER BY c.club_id) = 1)
        UNION ALL SELECT * FROM (SELECT 3, {norm.format('link')} AS n, club_id FROM _clubs QUALIFY row_number() OVER (PARTITION BY n ORDER BY club_id) = 1)""")
    con.execute("""CREATE OR REPLACE TEMP TABLE _lvl AS          -- division du club saison par saison, lue sur son championnat
        SELECT cs.club_id, se.start_year AS y, min(co.level) AS lvl FROM club_season cs JOIN season se ON se.id = cs.season_id
        JOIN competition co ON co.id = cs.competition_id WHERE co.level IN (1, 2) GROUP BY 1, 2""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _europe AS
        SELECT x.club_id, t.t, least(1, count(DISTINCT x.start_year) / 5.0) AS share
        FROM (SELECT DISTINCT e.club_id, se.start_year FROM competition_entry e JOIN season se ON se.id = e.season_id) x
        JOIN generate_series({first}, {cur}) t(t) ON x.start_year BETWEEN t.t - 4 AND t.t GROUP BY 1, 2""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _rows AS
        SELECT s.player_id, try_cast(left(s.season, 4) AS INTEGER) AS y, cl.club_id, s.apps, coalesce(s.goals, 0) AS goals,
               CASE WHEN cl.club_id IS NULL THEN {DEFAULT_STRENGTH}
                    ELSE coalesce(cl.league, {DEFAULT_STRENGTH}) * CASE coalesce(lv.lvl, cl.division, 3) {div} ELSE 0.125 END END AS strength
        FROM player_stat_club s
        LEFT JOIN _lk k1 ON k1.kind = 1 AND k1.key = s.club_link LEFT JOIN _lk k2 ON k2.kind = 2 AND k2.key = s.club_link
        LEFT JOIN _lk k3 ON k3.kind = 3 AND k3.key = {norm.format('s.club_link')}
        LEFT JOIN _clubs cl ON cl.club_id = coalesce(k1.club_id, k2.club_id, k3.club_id)
        LEFT JOIN _lvl lv ON lv.club_id = cl.club_id AND lv.y = try_cast(left(s.season, 4) AS INTEGER)
        WHERE s.apps >= 0 AND try_cast(left(s.season, 4) AS INTEGER) BETWEEN {first - 1} AND {cur}""")
    # Étoffe d'un club une saison donnée : notoriété moyenne (log des éditions Wikipedia) de ses 20 joueurs les plus utilisés ; dit la taille et la richesse du club
    # mieux que le seul classement UEFA (le même championnat contient le Real et un promu).
    con.execute("""CREATE OR REPLACE TEMP TABLE _clubfame AS
        SELECT club_id, y, avg(lf) AS cf FROM (
            SELECT r.club_id, r.y, ln(1 + coalesce(sl.sitelinks, 0)) AS lf,
                   row_number() OVER (PARTITION BY r.club_id, r.y ORDER BY r.apps DESC) AS rk
            FROM _rows r LEFT JOIN player_wikidata pw ON pw.player_id = r.player_id LEFT JOIN player_sitelinks sl ON sl.qid = pw.qid
            WHERE r.club_id IS NOT NULL) WHERE rk <= 20 GROUP BY 1, 2""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _blocks AS
        SELECT u.player_id, u.t, u.blk, sum(u.apps) AS apps, sum(u.goals) AS goals, sum((u.apps + 0.01) * u.strength) / sum(u.apps + 0.01) AS level,
               sum((u.apps + 0.01) * coalesce(eu.share, 0)) / sum(u.apps + 0.01) AS europe,    -- + 0.01 : un joueur de l'effectif sans match garde son club
               sum((u.apps + 0.01) * coalesce(cf.cf, 0)) / sum(u.apps + 0.01) AS cfame,
               arg_max(u.club_id, u.apps + 0.01) AS club_id
        FROM (SELECT *, y AS t, 'r' AS blk FROM _rows UNION ALL SELECT *, y + 1 AS t, 'p' AS blk FROM _rows
              -- saison en cours : à peine commencée, ses matchs seuls feraient chuter tout le monde ; on y ajoute la saison précédente (plafonnée ci-dessous)
              UNION ALL SELECT *, y + 1 AS t, 'r' AS blk FROM _rows WHERE y = {cur} - 1 AND {cur} > 0) u
        LEFT JOIN _europe eu ON eu.club_id = u.club_id AND eu.t = u.t
        LEFT JOIN _clubfame cf ON cf.club_id = u.club_id AND cf.y = u.y GROUP BY 1, 2, 3""")
    # Saison en cours : deux saisons mises en commun ne doivent pas compter plus que la saison complète la plus chargée (45 matchs).
    con.execute(f"UPDATE _blocks SET goals = goals * 45.0 / apps, apps = 45 WHERE blk = 'r' AND t = {cur} AND apps > 45")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _feat AS
        SELECT r.player_id, r.t, r.apps AS apps_r, r.goals AS goals_r, r.level AS level_r, r.europe AS europe_r, r.cfame AS cfame_r, r.club_id,
               coalesce(p.apps, 0) AS apps_p, coalesce(p.level, 0) AS level_p, coalesce(p.goals, 0) / (coalesce(p.apps, 0) + 10.0) AS rate_p,
               r.goals / (r.apps + 10.0) AS rate_r,
               date_diff('day', b.birth_date, least(DATE '{today.isoformat()}', make_date(r.t + 1, 6, 30))) / 365.25 AS age,
               coalesce(pr.caps, 0) > 0 AS international, pr.position
        FROM _blocks r LEFT JOIN _blocks p ON p.player_id = r.player_id AND p.t = r.t AND p.blk = 'p'
        JOIN player_birth b ON b.player_id = r.player_id LEFT JOIN player_rating pr ON pr.player_id = r.player_id
        WHERE r.blk = 'r' AND r.t BETWEEN {first} AND {cur}
          AND date_diff('year', b.birth_date, least(DATE '{today.isoformat()}', make_date(r.t + 1, 6, 30))) BETWEEN 15 AND 45""")

    con.execute("""CREATE OR REPLACE TEMP TABLE _ast AS SELECT player_id, try_cast(left(season, 4) AS INTEGER) AS y, sum(coalesce(assists, 0)) AS a
        FROM player_stat_club WHERE apps > 0 GROUP BY 1, 2""")
    con.execute("CREATE OR REPLACE TEMP TABLE _year (t INTEGER, eff DOUBLE)")
    con.executemany("INSERT INTO _year VALUES (?, ?)", [(t, YEAR_EFFECT[min(max(t, 2003), 2025)]) for t in range(first - 1, cur + 2)])
    lin = " + ".join(f"({VALUE_COEF[k]}) * ({e})" for k, e in _VALUE_FEATURES.items())
    a, b1, b2, b3 = STAGE2
    # Au-delà de p = X0 le cubique redescendrait (tous les meilleurs au même plafond) : on le prolonge par sa tangente, et la valeur est plafonnée à EUR_CEIL.
    X0 = STAGE2_LINEAR_FROM
    slope = STAGE2_TAIL * (b1 + 2 * b2 * X0 + 3 * b3 * X0 * X0)
    boost = "CASE position " + " ".join(f"WHEN '{k}' THEN {v}" for k, v in POS_BOOST.items()) + " ELSE 0 END"
    XL = STAGE2_LINEAR_BELOW
    slope_lo = b1 + 2 * b2 * XL + 3 * b3 * XL * XL
    # Effet club-saison (écart moyen, rétréci, entre la valeur de marché et celle du modèle, appris à la calibration) : le marché paie le club que les variables ne voient pas.
    con.execute(f"CREATE OR REPLACE TEMP TABLE _club_eff AS SELECT club_link, t, eff FROM read_csv('{CLUB_EFFECT_FILE}', header = true)")
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM player_value")
        con.execute(f"""CREATE OR REPLACE TEMP TABLE _fx AS      -- variables du modèle : _feat + passes décisives, palmarès, notoriété, niveau de marché de la saison
            SELECT _feat.*, coalesce(a1.a, 0) / (apps_r + 10.0) AS ast_r, coalesce(a0.a, 0) / (apps_p + 10.0) AS ast_p,
                   pr.caps, pr.titles, pr.awards_pts, ln(1 + coalesce(sl.sitelinks, 0)) AS lfame, y.eff, coalesce(ce.eff, 0) AS ceff
            FROM _feat LEFT JOIN _ast a1 ON a1.player_id = _feat.player_id AND a1.y = _feat.t
            LEFT JOIN _ast a0 ON a0.player_id = _feat.player_id AND a0.y = _feat.t - 1
            LEFT JOIN player_rating pr ON pr.player_id = _feat.player_id LEFT JOIN player_wikidata pw ON pw.player_id = _feat.player_id LEFT JOIN player_sitelinks sl ON sl.qid = pw.qid
            LEFT JOIN _clubs cc ON cc.club_id = _feat.club_id LEFT JOIN _club_eff ce ON ce.club_link = cc.link AND ce.t = least(_feat.t, {LAST_EFFECT_YEAR})
            JOIN _year y ON y.t = _feat.t""")
        con.execute(f"""INSERT INTO player_value
            WITH v0 AS (SELECT *, {lin} + eff - 12 AS p FROM _fx), v AS (SELECT *, least(greatest(p, {XL}), {X0}) AS pc FROM v0),
                 w AS (SELECT *, least(ln({EUR_CEIL}), {a} + {b1} * pc + {b2} * pc ^ 2 + {b3} * pc ^ 3 + {slope} * greatest(p - {X0}, 0) + {slope_lo} * least(p - {XL}, 0) + ceff + {boost} * least(1, greatest(0, ({a} + {b1} * pc + {b2} * pc ^ 2 + {b3} * pc ^ 3 - 14) / 3))) AS lv FROM v)
            SELECT player_id, t || '–' || lpad(CAST((t + 1) % 100 AS VARCHAR), 2, '0'),
                   CAST(greatest(1, least(100, round(100 * ln(greatest(exp(lv), {EUR_FLOOR}) / {EUR_FLOOR}) / ln(2e8 / {EUR_FLOOR})))) AS INTEGER),
                   round(age, 1), position, international, round(level_r, 3), apps_r, goals_r, round(europe_r, 2), round(lv, 4),
                   CAST(greatest({EUR_FLOOR}, round(least({EUR_CEIL}, exp(lv) * (1 + {SMEAR} / (1 + power(exp(lv) / {SMEAR_PIVOT}, {SMEAR_EXP})))) / 10000) * 10000) AS BIGINT)
            FROM w""")
        anchored = _anchor_on_fees(con)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    n = con.execute("SELECT count(*) FROM player_value").fetchone()[0]
    log(f"  prix de transfert : {anchored} valeurs ancrées")
    log(f"  valeur : {n} indices (joueur, saison) de {_season_label(first)} à {_season_label(cur)}")
    return n
