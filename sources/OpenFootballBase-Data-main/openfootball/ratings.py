"""Notes de joueurs (cartes) : un niveau (bleu, bronze, argent, or, platine) et une note de 45 à 99, calculés sur la base elle-même.

Trois blocs de points :
- **stats** (0 à 40) : matchs, buts et passes décisives en club, classés contre les joueurs de MÊME poste et de MÊME décennie de naissance
  (moitié sur le total, moitié sur le rythme depuis 16 ans). Les buts et passes ne comptent ni pour les gardiens ni pour les défenseurs.
- **palmarès** (0 à 30) : les titres du club dont le joueur est dans l'effectif listé la saison du titre (approximation : il a pu partir ou peu jouer).
- **niveau de marché** (0 à 30) : le meilleur rang de la valeur estimée du joueur (`player_value`) parmi tous les joueurs d'une même saison (le rang, pas les euros : l'inflation du marché ne pénalise pas les anciens) ; il ouvre l'argent et l'or sans palmarès.
- **distinctions** : Ballon d'Or, prix FIFA et UEFA, Soulier d'or, onze de l'année… (`AWARD_POINTS`), sans plafond ; elles seules ouvrent le platine.
Un joueur sans statistiques de club reçoit quand même une carte, notée d'après son palmarès et ses distinctions (bleue, sauf distinction).
"""
from __future__ import annotations

from typing import Callable

import duckdb

# Distinctions : points au lauréat (rang 1), aux 2e-3e, aux rangs suivants. Le Ballon d'Or a son barème propre (voir `_award_sql`).
AWARD_POINTS: dict[str, tuple[int, int, int]] = {
    "BALLON_DOR": (60, 40, 0),                       # 4e-10e : 20, 11e-30e : 8
    "FIFA_WORLD_PLAYER": (30, 12, 0), "FIFA_BEST": (30, 12, 0), "UEFA_BEST_PLAYER": (30, 12, 0),
    "AFRICAN_FOOTBALLER_FF": (30, 12, 0), "AFRICAN_FOOTBALLER_CAF": (30, 12, 0),
    "SOUTH_AMERICAN_EL_MUNDO": (30, 12, 0), "SOUTH_AMERICAN_EL_PAIS": (30, 12, 0),
    "GOLDEN_SHOE": (25, 0, 0), "UCL_PLAYER": (20, 0, 0), "YASHIN": (20, 0, 0),
    "GOLDEN_BOY": (15, 0, 0), "KOPA": (15, 0, 0), "GERD_MULLER": (15, 0, 0), "PFA_PLAYERS": (15, 0, 0),
    "UCL_GOALKEEPER": (15, 0, 0), "UCL_DEFENDER": (15, 0, 0), "UCL_MIDFIELDER": (15, 0, 0), "UCL_FORWARD": (15, 0, 0),
    "FWA": (10, 0, 0), "UCL_YOUNG_PLAYER": (10, 0, 0),
    "UEFA_TEAM_OF_THE_YEAR": (8, 8, 8), "FIFPRO_WORLD_XI": (8, 8, 8),     # onze : le rang est l'ordre de la liste, chaque apparition vaut autant
}
TITLE_POINTS = {5: 8, 1: 4}                         # niveau de compétition : continentale/internationale 8, championnat 4, le reste (coupes) 2
TIER_BASE = {"bleu": 45, "bronze": 60, "argent": 70, "or": 80, "platine": 90}
TIER_CURVE = {"or": 3}                              # l'or est large (plus de 2 000 joueurs) : un exposant sur le rang étire le haut, pour qu'un top 10 % ne reçoive pas la même note que le tout premier
TIER_WIDTH = {"bleu": 14.99, "bronze": 9.99, "argent": 9.99, "or": 9.99, "platine": 9.99}
CAPS_MAX, CAPS_FULL, CAPS_FLOOR = 15, 100, 0.25     # sélections : 15 points à 100 sélections dans la meilleure sélection ; une sélection au rang 200 pèse 25 %
NATIONAL_TITLES_MAX, TITLES_MAX = 20, 40            # titres de sélection (au plus 20) ajoutés aux titres de club (au plus 30), le tout plafonné à 40
# Seuils des niveaux (voir `_TIER_SQL`) ; « jeu » = stats de club + sélections.
PLATINE_DIST, OR_DIST = 55, 8
OR_STATS, OR_TITLES = 36, 20                        # or aussi : stats dans les 10 % hauts ET palmarès de 20 points (sans distinction)
ARGENT_STATS, ARGENT_TITLES, BRONZE_STATS = 30, 12, 20
VALUE_MAX, VALUE_FROM, VALUE_EXP = 30, 0.90, 1.2       # niveau de marché : 0 sous le rang 90 %, 30 points au meilleur rang
OR_JEU, ARGENT_JEU = 52, 40                          # or (sans palmarès) et argent atteints avec stats + sélections + niveau de marché          # argent : stats dans le quart haut OU palmarès de 12 points


def _award_sql() -> str:
    cases = []
    for code, (first, podium, rest) in AWARD_POINTS.items():
        if code == "BALLON_DOR":
            cases.append(f"WHEN a.award = '{code}' THEN CASE WHEN a.rank = 1 THEN {first} WHEN a.rank <= 3 THEN {podium} WHEN a.rank <= 10 THEN 20 ELSE 8 END")
        elif code in ("UEFA_TEAM_OF_THE_YEAR", "FIFPRO_WORLD_XI"):
            cases.append(f"WHEN a.award = '{code}' THEN {first}")
        else:
            cases.append(f"WHEN a.award = '{code}' THEN CASE WHEN a.rank = 1 THEN {first} WHEN a.rank <= 3 THEN {podium} ELSE {rest} END")
    return "CASE " + " ".join(cases) + " ELSE 0 END"


def build_scores(con: duckdb.DuckDBPyConnection) -> int:
    """Crée la table temporaire `scored` : un joueur par ligne avec ses points (stats, palmarès, distinctions). Retourne le nombre de joueurs."""
    con.execute("""CREATE OR REPLACE TEMP TABLE _stats AS
        SELECT player_id, sum(coalesce(apps,0)) apps, sum(coalesce(goals,0)) goals, sum(coalesce(assists,0)) assists,
               min(try_cast(left(season,4) AS INTEGER)) first_year, max(try_cast(left(season,4) AS INTEGER)) last_year
        FROM player_stat_club GROUP BY 1 HAVING sum(coalesce(apps,0)) > 0""")
    con.execute("""CREATE OR REPLACE TEMP TABLE _pos AS
        SELECT player_id, position_code FROM (
          SELECT player_id, position_code, row_number() OVER (PARTITION BY player_id ORDER BY count(*) DESC, position_code) rn
          FROM player_club_season WHERE position_code IS NOT NULL GROUP BY player_id, position_code) WHERE rn = 1""")
    con.execute("""CREATE OR REPLACE TEMP TABLE _vp AS         -- meilleur rang de valeur d'une saison : 0 (le plus bas) à 1 (le plus haut), parmi les joueurs évalués de la saison
        SELECT player_id, max(pr) AS pk FROM (SELECT player_id, percent_rank() OVER (PARTITION BY season ORDER BY value_eur) AS pr FROM player_value) GROUP BY 1""")
    con.execute("""CREATE OR REPLACE TEMP TABLE _raw AS
        SELECT s.*, coalesce(po.position_code, '?') pos, coalesce(year(b.birth_date), s.first_year - 20) birth_year,
               CASE coalesce(po.position_code, '?') WHEN 'FW' THEN s.apps + 4*(s.goals+s.assists) WHEN 'MF' THEN s.apps + 2*(s.goals+s.assists) ELSE s.apps END AS raw
        FROM _stats s LEFT JOIN _pos po USING (player_id) LEFT JOIN player_birth b USING (player_id)""")
    con.execute("""CREATE OR REPLACE TEMP TABLE _pct AS
        SELECT *, percent_rank() OVER (PARTITION BY pos, birth_year / 10 ORDER BY raw) AS p_raw,
                  percent_rank() OVER (PARTITION BY pos, birth_year / 10 ORDER BY raw / greatest(1, last_year - birth_year - 16)) AS p_rate
        FROM _raw""")
    con.execute("""CREATE OR REPLACE TEMP TABLE _titles AS
        SELECT pcs.player_id, w.competition_id, w.season_start, max(c.level) lvl
        FROM player_club_season pcs
        JOIN club_season cs ON cs.id = pcs.club_season_id JOIN season se ON se.id = cs.season_id
        JOIN competition_winner w ON w.club_id = cs.club_id AND w.season_start = se.start_year
        JOIN competition c ON c.id = w.competition_id GROUP BY 1, 2, 3""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _pal AS
        SELECT player_id, least(30, sum(CASE lvl WHEN 5 THEN {TITLE_POINTS[5]} WHEN 1 THEN {TITLE_POINTS[1]} ELSE 2 END)) pal_pts, count(*) n_titles
        FROM _titles GROUP BY 1""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _dist AS
        SELECT w.player_id, sum({_award_sql()}) dist_pts
        FROM award_ranking a JOIN player_wikidata w ON w.qid = a.player_qid GROUP BY 1""")
    # Force d'une sélection : 1 pour le rang FIFA 1, 0 vers le rang 200 ; moyenne géométrique du rang actuel et du meilleur rang (sélection forte aujourd'hui ou autrefois).
    con.execute("""CREATE OR REPLACE TEMP TABLE _strength AS
        SELECT title, greatest(0, least(1, 1 - ln(sqrt(coalesce(rank, 120) * coalesce(rank_high, rank, 120))) / ln(200))) AS s FROM national_team""")
    # Sélections A seulement (les jeunes n'ont pas de fiche `national_team`) ; chaque joueur est pesé par la force de la sélection qu'il a servie.
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _caps AS
        SELECT player_id, sum(caps) caps,
               least({CAPS_MAX}, sum({CAPS_MAX} * least(1, coalesce(caps, 0) / {CAPS_FULL}.0) * ({CAPS_FLOOR} + (1 - {CAPS_FLOOR}) * st.s))) caps_pts
        FROM player_national pn
        JOIN national_team nt ON nt.title = coalesce((SELECT a.title FROM national_team_alias a WHERE a.alias = pn.team_link), pn.team_link)
        JOIN _strength st ON st.title = nt.title GROUP BY 1""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _ntitles AS
        SELECT w.player_id, count(DISTINCT t.competition || t.year) n,
               least({NATIONAL_TITLES_MAX}, sum(CASE t.competition WHEN 'WORLD_CUP' THEN 20 WHEN 'CONFEDERATIONS_CUP' THEN 3 WHEN 'GOLD_CUP' THEN 5 ELSE 8 END)) pts
        FROM (SELECT DISTINCT competition, year, player_qid FROM national_title WHERE player_qid IS NOT NULL) t
        JOIN player_wikidata w ON w.qid = t.player_qid GROUP BY 1""")
    con.execute(f"""CREATE OR REPLACE TEMP TABLE scored AS
        SELECT p.id AS player_id, p.name, coalesce(r.pos, po.position_code, '?') AS position, r.player_id IS NOT NULL AS has_stats,
               coalesce(r.apps, 0) apps, coalesce(r.goals, 0) goals, coalesce(r.assists, 0) assists, r.birth_year,
               coalesce(round(40 * (0.5 * r.p_raw + 0.5 * r.p_rate), 1), 0) AS stats_pts,
               coalesce(cp.caps, 0) AS caps, coalesce(round(cp.caps_pts, 1), 0) AS caps_pts,
               least({TITLES_MAX}, coalesce(pal.pal_pts, 0) + coalesce(nt.pts, 0)) AS titles_pts, coalesce(pal.n_titles, 0) + coalesce(nt.n, 0) AS n_titles,
               coalesce(d.dist_pts, 0) AS awards_pts,
               round({VALUE_MAX} * power(greatest(0, least(1, (coalesce(vp.pk, 0) - {VALUE_FROM}) / (1 - {VALUE_FROM}))), {VALUE_EXP}), 1) AS value_pts
        FROM player p LEFT JOIN _pct r ON r.player_id = p.id LEFT JOIN _pos po ON po.player_id = p.id
        LEFT JOIN _pal pal ON pal.player_id = p.id LEFT JOIN _dist d ON d.player_id = p.id
        LEFT JOIN _caps cp ON cp.player_id = p.id LEFT JOIN _ntitles nt ON nt.player_id = p.id
        LEFT JOIN _vp vp ON vp.player_id = p.id""")
    return con.execute("SELECT count(*) FROM scored").fetchone()[0]


_TIER_SQL = f"""CASE
    WHEN awards_pts >= {PLATINE_DIST} THEN 'platine'
    WHEN awards_pts >= {OR_DIST} THEN 'or'
    WHEN NOT has_stats THEN 'bleu'
    WHEN stats_pts + caps_pts >= {OR_STATS} AND titles_pts >= {OR_TITLES} THEN 'or'
    WHEN stats_pts + caps_pts + value_pts >= {OR_JEU} THEN 'or'
    WHEN stats_pts + caps_pts >= {ARGENT_STATS} OR titles_pts >= {ARGENT_TITLES} OR stats_pts + caps_pts + value_pts >= {ARGENT_JEU} THEN 'argent'
    WHEN stats_pts + caps_pts >= {BRONZE_STATS} THEN 'bronze'
    ELSE 'bleu' END"""


def compute_ratings(con: duckdb.DuckDBPyConnection, *, log: Callable[[str], None] = print) -> int:
    """Remplace `player_rating` : niveau et note (45 à 99) de chaque joueur de la base."""
    n = build_scores(con)
    base = " ".join(f"WHEN '{t}' THEN {b}" for t, b in TIER_BASE.items())
    width = " ".join(f"WHEN '{t}' THEN {w}" for t, w in TIER_WIDTH.items())
    curve = " ".join(f"WHEN '{t}' THEN {c}" for t, c in TIER_CURVE.items())
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM player_rating")
        con.execute(f"""INSERT INTO player_rating
            WITH t AS (SELECT *, {_TIER_SQL} AS tier, stats_pts + caps_pts + value_pts + titles_pts + least(awards_pts, 100) AS total FROM scored)
            SELECT player_id, tier,
                   CAST(CASE tier {base} END + floor(CASE tier {width} END * power(percent_rank() OVER (PARTITION BY tier ORDER BY total), CASE tier {curve} ELSE 1 END)) AS INTEGER) AS rating,
                   nullif(position, '?'), apps, goals, assists, caps, n_titles, stats_pts, caps_pts, titles_pts, awards_pts
            FROM t""")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    counts = dict(con.execute("SELECT tier, count(*) FROM player_rating GROUP BY 1").fetchall())
    log(f"  notes : {n} joueurs, " + ", ".join(f"{t} {counts.get(t, 0)}" for t in TIER_BASE))
    return n
