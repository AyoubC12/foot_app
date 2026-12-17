"""Reconstitue une base de travail DuckDB à partir d'une release de données (fichiers Parquet + `manifest.json`).

Utile pour repartir d'une release sur une autre machine, ou après la perte de `data/work/openfootball.duckdb`.
La base obtenue a le schéma courant (migrations) et permet de relancer `backfill`, `transfers`, `reconcile`, `careers`, `export`…

Ce que la release ne contient PAS (donc non restauré) :
  - les identifiants internes (régénérés ; seuls comptent les QID et les titres de pages) ;
  - `image_file` des photos hors adresse Wikipedia ;
  - les caches Wikipedia / Wikidata (`cache/`) : sans eux, les commandes relisent le réseau.
Depuis la clé `work` du manifeste (voir `worksnap.py`), les releases portent aussi les joueurs prêtés ailleurs (`loan_out`), le détail des
mouvements (`squad_movement`), `player_alias`, `amendment_log`, `entity_label` et les `club.*_qid` : la base restaurée est complète.
Une release d'avant cette clé donne une base sans ces données : `openfootball recover-work` les reprend depuis une ancienne base de travail.
"""
from __future__ import annotations

import json
import shutil
import hashlib
import tarfile
import tempfile
from pathlib import Path
from typing import Callable

import requests

from openfootball.db import connect, migrate

REPO = "florentfougeres/OpenFootballBase-Data"


def download_release(tag: str, dest: Path, *, repo: str = REPO, log: Callable[[str], None] = print) -> Path:
    """Télécharge l'archive `*-data.tar.gz` d'une release publique (`tag` : `data-1.10.0`, ou `latest`). Aucune authentification."""
    api = f"https://api.github.com/repos/{repo}/releases/" + ("latest" if tag == "latest" else f"tags/{tag}")
    r = requests.get(api, timeout=60, headers={"Accept": "application/vnd.github+json"})
    r.raise_for_status()
    release = r.json()
    asset = next((a for a in release["assets"] if a["name"].endswith("-data.tar.gz")), None)
    if asset is None:
        raise RuntimeError(f"release {release['tag_name']} : aucune archive *-data.tar.gz")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / asset["name"]
    log(f"téléchargement de {release['tag_name']} ({release['name']}) : {asset['name']}, {asset['size'] / 1e6:.0f} Mo")
    with requests.get(asset["browser_download_url"], stream=True, timeout=300) as resp:
        resp.raise_for_status()
        with open(target, "wb") as f:
            shutil.copyfileobj(resp.raw, f)
    return target


def extract_archive(archive: Path, dest: Path) -> Path:
    """Dézippe une archive de release dans `dest` (refuse les chemins qui sortent du dossier)."""
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tar:
        for m in tar.getmembers():
            if Path(m.name).is_absolute() or ".." in Path(m.name).parts:
                raise RuntimeError(f"archive suspecte : {m.name}")
        tar.extractall(dest, filter="data")
    manifest = next(dest.rglob("manifest.json"), None)
    if manifest is None:
        raise RuntimeError("manifest.json introuvable dans l'archive")
    return manifest.parent


def _manifest_files(node) -> list[dict]:
    """Toutes les entrées `{path, sha256, …}` du manifeste, où qu'elles soient (tables, saisons)."""
    if isinstance(node, dict):
        found = [node] if "path" in node and "sha256" in node else []
        return found + [f for v in node.values() for f in _manifest_files(v)]
    if isinstance(node, list):
        return [f for v in node for f in _manifest_files(v)]
    return []


def verify_manifest(data_dir: str | Path, manifest: dict) -> int:
    """Contrôle que chaque fichier du manifeste existe, reste dans le dossier de la release et a bien le SHA-256 annoncé.
    Une archive altérée ou tronquée est refusée avant toute lecture. Rend le nombre de fichiers contrôlés."""
    data = Path(data_dir).resolve()
    bad = []
    files = _manifest_files(manifest)
    for entry in files:
        path = (data / entry["path"]).resolve()
        if data not in path.parents:
            bad.append(f"{entry['path']} (chemin hors de la release)")
        elif not path.is_file():
            bad.append(f"{entry['path']} (absent)")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            bad.append(f"{entry['path']} (SHA-256 différent)")
    if bad:
        raise RuntimeError("release altérée ou incomplète : " + ", ".join(bad[:5]) + (f" … ({len(bad)} fichiers)" if len(bad) > 5 else ""))
    return len(files)


def _paths(data: Path, files: list[str]) -> str:
    return "[" + ", ".join("'" + (data / f).as_posix().replace("'", "''") + "'" for f in files) + "]"


def restore_database(data_dir: str | Path, db_path: str | Path, *, log: Callable[[str], None] = print) -> dict[str, int]:
    """Crée `db_path` (qui ne doit pas exister) depuis un dossier de release extrait. Rend le nombre de lignes de quelques tables."""
    data, db_path = Path(data_dir), Path(db_path)
    if db_path.exists():
        raise FileExistsError(f"{db_path} existe déjà : choisissez un autre chemin (ou déplacez l'ancienne base)")
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    log(f"{verify_manifest(data, manifest)} fichiers vérifiés (SHA-256)")
    tables = {name: info["path"] for name, info in manifest["tables"].items()}
    seasons = manifest["seasons"]
    con = connect(db_path)
    migrate(con)

    def stage(view: str, files: list[str]) -> None:
        con.execute(f"CREATE TEMP VIEW {view} AS SELECT * FROM read_parquet({_paths(data, files)}, union_by_name = true)")

    for name in ("club", "competition", "country", "season", "career", "national", "birth", "entity_wiki", "player_profile",
                 "squad_source", "known_gap", "competition_club", "stat_club", "stat_national", "stat_source", "winner", "award", "national_title", "coach", "coach_profile", "coach_career", "player_external_id", "top_scorer", "points_adjustment", "competition_brand", "club_page_stat","tournament_squad", "tournament_edition", "national_team", "national_team_record", "national_team_honour", "national_team_squad", "national_team_alias", "selection_match", "selection_goal", "selection_appearance", "selection_callup", "selection_coach", "match", "match_goal", "match_lineup", "match_card", "match_competition", "player_openfootball", "player_rating", "player_value", "transfer"):
        if name in tables:
            stage(f"x_{name}", [tables[name]])
    stage("x_squad", [s["files"]["squad"]["path"] for s in seasons.values()])
    stage("x_club_season", [s["files"]["club_season"]["path"] for s in seasons.values()])

    con.execute("BEGIN")
    try:
        log("pays, saisons, compétitions…")
        con.execute("INSERT INTO country SELECT code, name_en, name_fr FROM x_country")
        con.execute("""INSERT INTO season (id, start_year, label, status, frozen_at, content_hash)
                       SELECT row_number() OVER (ORDER BY start_year), start_year, label, status,
                              CASE WHEN status = 'frozen' THEN now() END, content_hash FROM x_season""")
        con.execute("""INSERT INTO competition (id, code, name_en, name_fr, country_code, level, wikidata_qid)
                       SELECT row_number() OVER (ORDER BY code), code, name_en, name_fr, country_code, level, wikidata_qid FROM x_competition""")
        con.execute("""INSERT INTO competition_info (code, wikipedia_title, logo_url, logo_license)
                       SELECT code, wikipedia_title, logo_url, logo_license FROM x_competition
                       WHERE wikipedia_title IS NOT NULL OR logo_url IS NOT NULL""")

        log("clubs…")
        con.execute("""INSERT INTO club (id, wikidata_qid, wikipedia_title, name_en, name_fr, name_local, nickname, category, country_code,
                           country, country_iso, city, stadium, stadium_capacity, division, league, founded, colors, colors_hex, website,
                           logo_url, logo_license, logo_commons_url, wikipedia_en_url, wikipedia_local_url, wikipedia_count, lon, lat,
                           transfermarkt_id, fbref_id, worldfootball_id)
                       SELECT row_number() OVER (ORDER BY coalesce(wikidata_qid, wikipedia_title)), wikidata_qid, wikipedia_title, name_en,
                              name_fr, name_local, nickname, category, CASE WHEN country_code IN (SELECT code FROM country) THEN country_code END,
                              country, country_iso, city, stadium, stadium_capacity, division, league, founded, colors, colors_hex, website,
                              logo_url, logo_license, logo_commons_url, wikipedia_en_url, wikipedia_local_url, wikipedia_count, lon, lat,
                              transfermarkt_id, fbref_id, worldfootball_id FROM x_club""")

        log("club-saisons, participations, sources…")
        con.execute("""INSERT INTO club_season (id, club_id, season_id, competition_id, source_lang, source_title, source_revid, retrieved_at)
                       SELECT row_number() OVER (ORDER BY s.start_year, c.id), c.id, s.id, co.id, x.source_lang, x.source_title, x.source_revid, now()
                       FROM x_club_season x JOIN season s ON s.label = x.season JOIN competition co ON co.code = x.competition
                       JOIN club c ON c.wikipedia_title = x.club""")
        con.execute("""INSERT INTO known_gap (club_season_id, reason, validated_at)
                       SELECT cs.id, k.reason, now() FROM x_known_gap k JOIN season s ON s.label = k.season
                       JOIN club c ON c.wikipedia_title = k.club JOIN club_season cs ON cs.club_id = c.id AND cs.season_id = s.id""")
        # Participation à une compétition hors du championnat du club-saison (Ligue des champions…) : ce que `competition_club` a en plus.
        con.execute("""INSERT INTO competition_entry (competition_id, season_id, club_id)
                       SELECT DISTINCT co.id, s.id, c.id FROM x_competition_club x JOIN season s ON s.label = x.season
                       JOIN competition co ON co.code = x.competition JOIN club c ON c.wikipedia_title = x.club
                       WHERE NOT EXISTS (SELECT 1 FROM club_season cs WHERE cs.club_id = c.id AND cs.season_id = s.id AND cs.competition_id = co.id)""")
        if "winner" in tables:
            con.execute("""INSERT INTO competition_winner (competition_id, season_start, winner_qid, winner_name, club_id, season_qid)
                           SELECT co.id, w.season_start, w.winner_qid, w.winner_name, c.id, w.season_qid FROM x_winner w
                           JOIN competition co ON co.code = w.competition LEFT JOIN club c ON c.wikipedia_title = w.club""")
        if "award" in tables:
            con.execute("""INSERT INTO award_ranking (award, year, rank, player_name, player_qid, club_name, club_id, points, source_title)
                           SELECT x.award, x.year, x.rank, x.player_name, x.player_qid, x.club_name, c.id, x.points, 'restauré' FROM x_award x
                           LEFT JOIN club c ON c.wikipedia_title = x.club""")
        if "tournament_squad" in tables:
            con.execute("""INSERT INTO tournament_squad (competition_code, season_label, team_name, shirt_number, position, player_name, player_qid, birth_date, caps, goals, club_name, captain)
                           SELECT competition, season, team, shirt_number, position, player_name, player_qid, birth_date, caps, goals, club_name, captain FROM x_tournament_squad""")
        if "tournament_edition" in tables:
            con.execute("""INSERT INTO tournament_edition SELECT competition, season, wikipedia_title, logo_url, logo_license FROM x_tournament_edition""")
        for name in ("competition_brand", "national_team", "national_team_record", "national_team_honour", "national_team_alias"):
            if name in tables:
                con.execute(f"INSERT INTO {name} BY NAME SELECT * FROM x_{name}")
        if "national_team_squad" in tables:
            con.execute("INSERT INTO national_team_squad BY NAME SELECT * EXCLUDE (club), club AS club_link FROM x_national_team_squad")
        for name in ("selection_match", "selection_goal", "selection_appearance", "selection_callup", "selection_coach"):
            if name in tables:
                con.execute(f"INSERT INTO {name} BY NAME SELECT * FROM x_{name}")
        if "top_scorer" in tables:
            con.execute("""INSERT INTO top_scorer (competition_code, season_label, rank, player_name, player_qid, club_name, club_id, goals, source_title)
                           SELECT x.competition, x.season, x.rank, x.player_name, x.player_qid, x.club_name, c.id, x.goals, 'restauré' FROM x_top_scorer x
                           LEFT JOIN club c ON c.wikipedia_title = x.club""")
        if "points_adjustment" in tables:
            con.execute("""INSERT INTO points_adjustment SELECT x.competition, x.season, c.id, x.points, x.source_lang, x.source_title
                           FROM x_points_adjustment x JOIN club c ON c.wikipedia_title = x.club""")
        if "national_title" in tables:
            con.execute("""INSERT INTO national_title (competition, year, team, player_name, player_qid, shirt_number, position, source_title)
                           SELECT competition, year, team, player_name, player_qid, shirt_number, position, 'restauré' FROM x_national_title""")
        if "coach" in tables:
            con.execute("""INSERT INTO club_coach BY NAME
                           SELECT c.id AS club_id, x.* EXCLUDE (club) FROM x_coach x JOIN club c ON c.wikipedia_title = x.club
                           ON CONFLICT DO NOTHING""")
        if "coach_profile" in tables:                 # les colonnes `photo_*` de la release sont les `image_*` de la base
            con.execute("""INSERT INTO coach_profile BY NAME SELECT * EXCLUDE (photo_url, photo_page, photo_license, photo_author),
                           photo_url AS image_url, photo_page AS image_page, photo_license AS image_license, photo_author AS image_author FROM x_coach_profile""")
        if "coach_career" in tables:
            con.execute("INSERT INTO coach_career BY NAME SELECT * FROM x_coach_career")
        con.execute("""INSERT INTO squad_source (club_season_id, rank, source_lang, source_title, source_revid, players_read, players_added)
                       SELECT cs.id, x.rank, x.source_lang, x.source_title, x.source_revid, x.players_read, x.players_added
                       FROM x_squad_source x JOIN season s ON s.label = x.season JOIN club c ON c.wikipedia_title = x.club
                       JOIN club_season cs ON cs.club_id = c.id AND cs.season_id = s.id""")

        log("joueurs…")
        # Un joueur = son QID, sinon son nom (même clé que le site : `coalesce(player_qid, 'name:' || player)`).
        con.execute("""CREATE TEMP TABLE _keys AS
            SELECT coalesce(player_qid, 'name:' || player) AS k, any_value(player) AS name, any_value(player_qid) AS qid,
                   any_value(link_lang) FILTER (WHERE link_title IS NOT NULL) AS link_lang, any_value(link_title) AS link_title
            FROM (SELECT player, player_qid, link_lang, link_title FROM x_squad
                  UNION ALL SELECT player, player_qid, NULL, NULL FROM x_career
                  UNION ALL SELECT player, player_qid, NULL, NULL FROM x_national
                  UNION ALL SELECT player, player_qid, NULL, NULL FROM x_player_profile
                  {stat_keys}) GROUP BY 1""".format(stat_keys="UNION ALL SELECT player, player_qid, NULL, NULL FROM x_stat_source" if "stat_source" in tables else ""))
        con.execute("""CREATE TEMP TABLE _players AS
            SELECT row_number() OVER (ORDER BY k) AS id, k, name, qid, link_lang, link_title,
                   row_number() OVER (PARTITION BY link_lang, link_title ORDER BY k) AS rk FROM _keys""")
        con.execute("""INSERT INTO player (id, name, link_lang, link_title, wikidata_qid)
                       SELECT id, name, CASE WHEN rk = 1 THEN link_lang END, CASE WHEN rk = 1 THEN link_title END, qid FROM _players""")
        con.execute("INSERT INTO player_wikidata SELECT id, qid FROM _players WHERE qid IS NOT NULL")
        con.execute("INSERT INTO player_link SELECT link_lang, link_title, id FROM _players WHERE link_title IS NOT NULL AND rk = 1")
        if "match" in tables:                  # après les joueurs : les liens `player_qid` redeviennent des `player_id`. Les identifiants de match sont conservés.
            con.execute("""INSERT INTO match SELECT x.match_id, x.competition, x.season, x.round, x.group_name, x.match_date, x.kickoff, x.home_name,
                           x.away_name, h.id, a.id, x.ft_home, x.ft_away, x.ht_home, x.ht_away, x.et_home, x.et_away, x.pen_home, x.pen_away,
                           x.ground, x.attendance, x.referee, x.source_ref FROM x_match x
                           LEFT JOIN club h ON h.wikipedia_title = x.home_club LEFT JOIN club a ON a.wikipedia_title = x.away_club""")
            if "result_source" in [r[0] for r in con.execute("DESCRIBE x_match").fetchall()]:                  # absent des releases d'avant la migration 0025
                con.execute("INSERT INTO match_result_source SELECT match_id, result_source FROM x_match WHERE result_source IS NOT NULL")
            if "match_goal" in tables:
                con.execute("""INSERT INTO match_goal (match_id, seq, side, player_name, minute, kind, player_id)
                               SELECT x.match_id, x.seq, x.side, x.player_name, x.minute, x.kind, p.id FROM x_match_goal x LEFT JOIN _players p ON p.qid = x.player_qid""")
            if "match_lineup" in tables:
                con.execute("""INSERT INTO match_lineup (match_id, side, seq, player_name, role, minute, captain, player_id)
                               SELECT x.match_id, x.side, x.seq, x.player_name, x.role, x.minute, x.captain, p.id FROM x_match_lineup x LEFT JOIN _players p ON p.qid = x.player_qid""")
                con.execute("""INSERT INTO match_card (match_id, seq, side, player_name, minute, kind, player_id)
                               SELECT x.match_id, x.seq, x.side, x.player_name, x.minute, x.kind, p.id FROM x_match_card x LEFT JOIN _players p ON p.qid = x.player_qid""")
            if "match_competition" in tables:
                con.execute("INSERT INTO match_competition SELECT code, name FROM x_match_competition")
                con.execute("""INSERT INTO competition_info (code, wikipedia_title, logo_url, logo_license)
                               SELECT code, wikipedia_title, logo_url, logo_license FROM x_match_competition WHERE wikipedia_title IS NOT NULL ON CONFLICT DO NOTHING""")

        log("effectifs…")
        con.execute("""INSERT INTO player_club_season (id, player_id, club_season_id, shirt_number, position_code, nationality_raw, stint,
                                                       confidence, source, source_section)
                       SELECT row_number() OVER (ORDER BY cs.id, p.id), p.id, cs.id, x.shirt_number, x.position, x.nationality, x.stint,
                              x.confidence, x.source, x.source_section
                       FROM (SELECT DISTINCT ON (season, club, coalesce(player_qid, 'name:' || player)) * FROM x_squad) x
                       JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)
                       JOIN season s ON s.label = x.season JOIN club c ON c.wikipedia_title = x.club
                       JOIN club_season cs ON cs.club_id = c.id AND cs.season_id = s.id""")
        con.execute("""INSERT INTO squad_row_source (club_season_id, player_id, source_lang)
                       SELECT DISTINCT cs.id, p.id, trim(l.lang) FROM
                         (SELECT season, club, coalesce(player_qid, 'name:' || player) AS k, unnest(string_split(listed_in, ',')) AS lang
                          FROM x_squad WHERE listed_in IS NOT NULL) l
                       JOIN _players p ON p.k = l.k JOIN season s ON s.label = l.season JOIN club c ON c.wikipedia_title = l.club
                       JOIN club_season cs ON cs.club_id = c.id AND cs.season_id = s.id
                       WHERE EXISTS (SELECT 1 FROM player_club_season pcs WHERE pcs.club_season_id = cs.id AND pcs.player_id = p.id)""")

        log("carrières, sélections, profils…")
        con.execute("""INSERT INTO player_career (id, player_id, seq, start_year, end_year, years_raw, club_name, club_link, loan, apps, goals,
                                                  source_lang, source_title, source_revid)
                       SELECT row_number() OVER (ORDER BY p.id, x.seq), p.id, x.seq, x.start_year, x.end_year, x.years_raw, x.club_name, x.club_link,
                              coalesce(x.loan, false), x.apps, x.goals, x.source_lang, x.source_title, x.source_revid
                       FROM x_career x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)""")
        con.execute("""INSERT INTO club_link_qid SELECT DISTINCT ON (club_link) club_link, club_qid FROM x_career
                       WHERE club_link IS NOT NULL AND club_qid IS NOT NULL""")
        con.execute("""INSERT INTO player_national (id, player_id, seq, years_raw, team_name, team_link, caps, goals)
                       SELECT row_number() OVER (ORDER BY p.id, x.seq), p.id, x.seq, x.years_raw, x.team_name, x.team_link, x.caps, x.goals
                       FROM x_national x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)""")
        con.execute("""INSERT INTO player_profile (player_id, full_name, birth_place, height_cm, death_date, image_file, image_caption, image_url,
                                                   image_page, image_license, image_author, image_free)
                       SELECT p.id, x.full_name, x.birth_place, x.height_cm, x.death_date,
                              nullif(url_decode(regexp_extract(x.photo_url, 'Special:FilePath/([^?]+)', 1)), ''), x.photo_caption, x.photo_url,
                              x.photo_page, x.photo_license, x.photo_author, CASE WHEN x.photo_license IS NOT NULL THEN true END
                       FROM x_player_profile x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)""")
        if "club_page_stat" in tables:
            con.execute("""INSERT INTO club_season_stat SELECT p.id, c.id, x.season, x.competition_group, x.apps, x.goals, x.assists, x.source_lang, x.source_title
                           FROM x_club_page_stat x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player) JOIN club c ON c.wikipedia_title = x.club
                           ON CONFLICT DO NOTHING""")
        if "stat_club" in tables:
            con.execute("""INSERT INTO player_stat_club (player_id, seq, club, club_link, season, division, competition_group, apps, goals, assists)
                           SELECT p.id, x.seq, x.club, x.club_link, x.season, x.division, x.competition_group, x.apps, x.goals, x.assists
                           FROM x_stat_club x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)""")
            con.execute("""INSERT INTO club_link_qid SELECT DISTINCT ON (club_link) club_link, club_qid FROM x_stat_club
                           WHERE club_link IS NOT NULL AND club_qid IS NOT NULL ON CONFLICT DO NOTHING""")          # clubs cités par les seules statistiques
        if "stat_national" in tables:
            con.execute("""INSERT INTO player_stat_national (player_id, seq, team, team_link, year, competition_group, apps, goals)
                           SELECT p.id, x.seq, x.team, x.team_link, x.year, x.competition_group, x.apps, x.goals
                           FROM x_stat_national x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)""")
        if "stat_source" in tables:
            lang = "x.source_lang" if "source_lang" in [r[0] for r in con.execute("DESCRIBE x_stat_source").fetchall()] else "'en'"
            con.execute(f"""INSERT INTO player_stat_source (player_id, source_title, source_revid, club_rows, national_rows, lang)
                           SELECT p.id, x.source_title, x.source_revid, x.club_rows, x.national_rows, {lang}
                           FROM x_stat_source x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)""")
        con.execute("INSERT INTO entity_wiki SELECT qid, lang, title FROM x_entity_wiki")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        con.close()
        db_path.unlink(missing_ok=True)
        raise
    if manifest.get("work"):                           # releases récentes : mouvements, joueurs prêtés, libellés, alias, corrections
        from openfootball.worksnap import apply_work
        apply_work(con, data, manifest["work"], log=log)
    # En dernier : un joueur seulement prêté ailleurs n'existe qu'après `apply_work`, il doit lui aussi retrouver naissance et identifiants.
    con.execute("""INSERT INTO player_birth (player_id, birth_date, precision)
                   SELECT w.player_id, CAST(x.birth_date AS DATE), x.precision FROM x_birth x JOIN player_wikidata w ON w.qid = x.player_qid
                   ON CONFLICT DO NOTHING""")
    for table, columns in (("player_openfootball", "x.height_cm, x.birth_place"), ("player_external_id", "x.transfermarkt_id, x.fbref_id")):
        if table in tables:
            con.execute(f"INSERT INTO {table} SELECT w.player_id, {columns} FROM x_{table} x JOIN player_wikidata w ON w.qid = x.player_qid ON CONFLICT DO NOTHING")
    # Cartes et valeurs : calculées par `ratings` et `values`, mais publiées. Sans elles, un passage qui ne les recalcule pas (le quotidien) les ferait disparaître de la release suivante.
    if "player_rating" in tables:
        con.execute("""INSERT INTO player_rating (player_id, tier, rating, position, apps, goals, assists, caps, titles, stats_pts, caps_pts, titles_pts, awards_pts)
                       SELECT p.id, x.tier, x.rating, x.position, x.apps, x.goals, x.assists, x.caps, x.titles, x.stats_pts, x.caps_pts, x.titles_pts, x.awards_pts
                       FROM x_player_rating x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)
                       ORDER BY x.rating DESC ON CONFLICT DO NOTHING""")   # deux homonymes sans identifiant partagent une clé : la meilleure note (export trié) reste
    if "player_value" in tables:
        con.execute("""INSERT INTO player_value (player_id, season, value_index, age, position, international, level_recent, apps_recent, goals_recent, club_europe, value_eur)
                       SELECT p.id, x.season, x.value_index, x.age, x.position, x.international, x.level_recent, x.apps_recent, x.goals_recent, x.club_europe, x.value_eur
                       FROM x_player_value x JOIN _players p ON p.k = coalesce(x.player_qid, 'name:' || x.player)
                       ORDER BY x.value_index DESC ON CONFLICT DO NOTHING""")
    if "transfer" in tables:
        con.execute("""INSERT INTO transfer (id, season, transfer_window, country, kind, moved_on, end_on, player_name, player_link, player_id, nationality,
                       from_club, from_link, from_club_id, to_club, to_link, to_club_id, fee_text, fee_kind, fee_amount, fee_currency, fee_eur, source_title)
                       SELECT row_number() OVER (), x.season, x.transfer_window, x.country, x.kind, CAST(x.moved_on AS DATE), CAST(x.end_on AS DATE), x.player_name, x.player_link,
                              coalesce(pq.id, pl.player_id), x.nationality, x.from_club, x.from_link, coalesce(cf.id, cf2.id), x.to_club, x.to_link, coalesce(ct.id, ct2.id),
                              x.fee_text, x.fee_kind, x.fee_amount, x.fee_currency, x.fee_eur, x.source_title
                       FROM x_transfer x LEFT JOIN _players pq ON pq.k = coalesce(x.player_qid, 'name:' || x.player)
                       LEFT JOIN player_link pl ON pl.link_lang = 'en' AND pl.link_title = x.player_link
                       LEFT JOIN club cf ON cf.wikipedia_title = x.from_club_key LEFT JOIN club ct ON ct.wikipedia_title = x.to_club_key
                       LEFT JOIN club cf2 ON cf2.wikipedia_title = x.from_link LEFT JOIN club ct2 ON ct2.wikipedia_title = x.to_link""")
    # Une note ou une valeur sans joueur correspondant (homonymes sans identifiant fusionnés, joueur absent de l'export) est ignorée : on le dit, au lieu de la perdre en silence.
    for table in ("player_rating", "player_value"):
        if table in tables:
            lost = con.execute(f"SELECT (SELECT count(*) FROM x_{table}) - (SELECT count(*) FROM {table})").fetchone()[0]
            if lost:
                log(f"{table} : {lost} ligne(s) ignorée(s) (homonymes sans identifiant fusionnés, ou joueur absent de la release)")
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ("club", "club_season", "player", "player_club_season", "player_career", "player_national", "player_profile")}
    con.close()
    return counts


def compare_with_release(db_path: str | Path, data_dir: str | Path) -> list[str]:
    """Re-exporte la base restaurée et compare le nombre de lignes de chaque fichier au manifeste d'origine. Rend les écarts (vide = identique)."""
    from openfootball.export import export_all
    original = json.loads((Path(data_dir) / "manifest.json").read_text(encoding="utf-8"))
    con = connect(db_path)
    migrate(con)
    with tempfile.TemporaryDirectory() as tmp:
        again = export_all(con, tmp)
    con.close()
    diffs: list[str] = []
    for label, s in original["seasons"].items():
        for kind in ("squad", "club_season"):
            a, b = s["files"][kind]["rows"], again["seasons"].get(label, {}).get("files", {}).get(kind, {}).get("rows")
            if a != b:
                diffs.append(f"{label} {kind} : release {a} lignes, base restaurée {b}")
    for name, info in original["tables"].items():
        a, b = info.get("rows"), again["tables"].get(name, {}).get("rows")
        if a != b:
            diffs.append(f"{name} : release {a} lignes, base restaurée {b}")
    return diffs

