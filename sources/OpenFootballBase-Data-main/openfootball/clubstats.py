"""Statistiques des pages « saison du club » (en, it, fr, es, de) des cinq grands championnats, et leur consolidation avec les pages des joueurs.

Lecture (`import_club_stats`) : la page anglaise du club et ses équivalentes (liens Wikidata). Une page n'est retenue que si elle reconnaît au moins 8 joueurs de
l'effectif de la saison ; aucun joueur n'est créé ; un joueur annoncé avec plus de matchs de championnat que son club n'en a joué est écarté (total de carrière,
page recopiée). Entre deux langues, le bloc qui compte le plus de matchs sert de base, les autres ne font que combler ses buts et passes manquants.

Consolidation (`consolidate`) : `player_stat_club` (pages des joueurs) reste la source principale et n'est jamais modifiée. La table publiée en est une copie où
une valeur manquante est comblée, un bloc en retard avance (jamais un recul) et une saison absente est ajoutée.
"""
from __future__ import annotations

from typing import Callable

import duckdb

from openfootball.matches import current_start_year, norm, season_label
from openfootball.parse.clubstats import SeasonStat, parse_season_stats
from openfootball.parse.league import article_title
from openfootball.sources.wikidata import club_qids
from openfootball.stats import implausible_goals

BIG_FIVE = {"ENG-PL": "Premier League", "ESP-LL": "La Liga", "ITA-SA": "Serie A", "DEU-BL": "Bundesliga", "FRA-L1": "Ligue 1"}
LANGS = ("en", "it", "fr", "es", "de")
MIN_PLAYERS = 8                      # une page qui reconnaît moins de joueurs de l'effectif est celle d'un autre club, d'une autre équipe ou illisible
MAX_CUP_APPS = 20
MAX_SEASON_APPS = 42                 # matchs de championnat d'une saison, tous clubs confondus


def _squad(con, club_id: int, label: str) -> tuple[dict[tuple[str, str], int], dict[str, int | None]]:
    """({(langue, lien): joueur}, {nom normalisé: joueur, None si deux joueurs le portent}) de l'effectif du club cette saison."""
    members = """SELECT p.id, p.name FROM player_club_season pcs JOIN club_season cs ON cs.id = pcs.club_season_id JOIN season s ON s.id = cs.season_id
                 JOIN player p ON p.id = pcs.player_id WHERE cs.club_id = ? AND s.label = ?"""
    names: dict[str, int | None] = {}
    ids = []
    for pid, name in con.execute(members, [club_id, label]).fetchall():
        ids.append(pid)
        key = norm(name)
        names[key] = pid if names.get(key, pid) == pid else None
    links = {(lang, title): pid for lang, title, pid in
             con.execute("SELECT link_lang, link_title, player_id FROM player_link WHERE player_id IN (SELECT unnest(?))", [ids]).fetchall()}
    return links, names


def _blocks(rows: list[SeasonStat], lang: str, links, names) -> dict[int, dict[str, SeasonStat]]:
    """{joueur: {groupe: ligne}} des lignes de la page dont le joueur est dans l'effectif."""
    out: dict[int, dict[str, SeasonStat]] = {}
    for r in rows:
        pid = links.get((lang, r.link)) if r.link else None
        pid = pid or names.get(norm(r.name)) or (names.get(norm(r.link)) if r.link else None)
        if pid:
            out.setdefault(pid, {})[r.group] = r
    return out


def _apps(block: dict[str, SeasonStat]) -> int:
    return sum(r.apps or 0 for r in block.values())


def merge_blocks(blocks: list[tuple[str, str, dict[str, SeasonStat]]]) -> dict[str, tuple[int, int | None, int | None, str, str]]:
    """Blocs d'un joueur [(langue, page, {groupe: ligne})], dans l'ordre de préférence -> {groupe: (matchs, buts, passes, langue, page)}."""
    lang, title, base = max(blocks, key=lambda b: _apps(b[2]))
    out = {g: (r.apps, r.goals, r.assists, lang, title) for g, r in base.items() if r.apps}
    for _, _, other in blocks:
        for g, r in other.items():
            if g not in out:
                continue
            apps, goals, assists, src, page = out[g]
            if r.apps not in (None, apps) or (goals is not None and r.goals is not None and r.goals != goals):      # ne dit pas la même chose : rien n'en est repris
                continue
            out[g] = (apps, r.goals if goals is None else goals, r.assists if assists is None else assists, src, page)
    return out


def import_club_stats(con: duckdb.DuckDBPyConnection, wps: dict, wd, *, years: list[int], log: Callable[[str], None] = print) -> int:
    """Remplace les lignes de chaque (club, saison) dont au moins une page est retenue. `wps` : {langue: WikipediaClient} ; `wd` : WikidataClient."""
    total = 0
    en = wps["en"]
    for year in years:
        label = season_label(year)
        clubs = con.execute(f"""SELECT DISTINCT m.competition_code, c.id, c.wikipedia_title, c.wikipedia_en_url FROM match m
            JOIN club c ON c.id IN (m.home_club_id, m.away_club_id) WHERE m.season_label = ? AND c.wikipedia_title IS NOT NULL
            AND m.competition_code IN ({', '.join('?' for _ in BIG_FIVE)}) ORDER BY 1, 3""", [label, *BIG_FIVE]).fetchall()
        if not clubs:
            continue
        span = f"{year}–{str(year + 1)[2:]}"
        pages = list(en.get_pages([f"{span} {article_title(title, url)} season" for _, _, title, url in clubs]))
        again = [i for i, p in enumerate(pages) if not p.exists and clubs[i][2] != article_title(clubs[i][2], clubs[i][3])]      # ancien titre du club
        for i, p in zip(again, en.get_pages([f"{span} {clubs[i][2]} season" for i in again]) if again else []):
            pages[i] = p
        qid_of = club_qids(en, [p.resolved_title or p.title for p in pages if p.exists])
        qids = sorted({q for q in qid_of.values() if q})
        sitelinks: dict[str, dict[str, str]] = {}
        for i in range(0, len(qids), 50):
            for qid, ent in wd.entities(qids[i:i + 50], "sitelinks", sitefilter="|".join(f"{lang}wiki" for lang in LANGS[1:])).items():
                sitelinks[qid] = {site[:-4]: v["title"] for site, v in ent.get("sitelinks", {}).items()}
        local = {}                                                          # (langue, titre) -> page, lues par lots
        for lang in LANGS[1:]:
            if lang in wps and (titles := sorted({links[lang] for links in sitelinks.values() if lang in links})):
                local.update({(lang, t): p for t, p in zip(titles, wps[lang].get_pages(titles))})
        written = kept = 0
        for (code, club_id, _, _), page in zip(clubs, pages):
            if not page.exists:
                continue
            title = page.resolved_title or page.title
            found = [("en", title, page)] + [(lang, t, local[lang, t]) for lang, t in sitelinks.get(qid_of.get(title), {}).items() if (lang, t) in local]
            links, names = _squad(con, club_id, label)
            played = con.execute("""SELECT count(*) FROM match WHERE competition_code = ? AND season_label = ? AND ft_home IS NOT NULL
                                    AND ? IN (home_club_id, away_club_id)""", [code, label, club_id]).fetchone()[0]
            limit = played + (3 if year == current_start_year() else 1)      # la page peut être en avance sur nos scores
            players: dict[int, list[tuple[str, str, dict[str, SeasonStat]]]] = {}
            for lang, t, p in sorted(found, key=lambda f: LANGS.index(f[0])):
                if not p.exists or not p.wikitext:
                    continue
                blocks = _blocks(parse_season_stats(p.wikitext), lang, links, names)
                if len(blocks) < MIN_PLAYERS:
                    continue
                over = [pid for pid, b in blocks.items() if (b.get("League") and (b["League"].apps or 0) > limit)
                        or any((r.apps or 0) > MAX_CUP_APPS for g, r in b.items() if g != "League")]
                if len(over) > 3:                                            # des totaux de carrière ou une autre saison : la page entière est écartée
                    log(f"  {label} {t} ({lang}) : écartée, {len(over)} joueurs au-delà des matchs joués")
                    continue
                for pid, block in blocks.items():
                    if pid not in over:
                        players.setdefault(pid, []).append((lang, t, block))
            if not players:
                continue
            kept += 1
            con.execute("DELETE FROM club_season_stat WHERE club_id = ? AND season_label = ?", [club_id, label])
            rows = [[pid, club_id, label, group, apps, None if implausible_goals(apps, goals) else goals, assists, lang, t]
                    for pid, blocks in players.items() for group, (apps, goals, assists, lang, t) in merge_blocks(blocks).items()]
            if rows:
                con.executemany("INSERT INTO club_season_stat VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
            written += len(rows)
        log(f"clubstats {label} : {written} lignes, {kept}/{len(clubs)} clubs")
        total += written
    return total


def _canon(group: str) -> str:
    """Les tableaux des joueurs nomment les compétitions de bien des façons (« FA Cup », « Europe », « Cup »)."""
    if group in ("League", "League cup", "Continental", "Other", "State league"):
        return group
    if group in ("EFL Cup", "Carabao Cup"):
        return "League cup"
    if group in ("Europe", "Asia", "Africa", "South America"):
        return "Continental"
    if group == "Playoffs":
        return "Other"
    return "National cup" if any(w in group for w in ("Cup", "Pokal", "Coppa", "Copa", "Coupe")) else "Other"


_CUPS = {"National cup", "League cup", "Other"}


def _best(a: int | None, b: int | None) -> int | None:
    return b if a is None else a if b is None else max(a, b)


def merge_player(ours: list[dict], pages: list[dict]) -> list[dict]:
    """Lignes d'un joueur (`ours`, dans l'ordre de sa page) consolidées avec les blocs des pages de club (`pages` : saison « 2025–26 », club, lien, QID, division, groupes).

    Un club se reconnaît à son QID : la page d'un joueur le lie sous un autre titre (« RC Celta de Vigo », « Celta de Vigo »)."""
    rows = [dict(r) for r in ours]
    for block in sorted(pages, key=lambda b: b["season"]):
        season = [r for r in rows if r["season"] == block["season"]]
        same_club = lambda r: r["club_link"] == block["club_link"] or (block["qid"] is not None and r["qid"] == block["qid"])
        mine = [r for r in season if same_club(r)]
        league = block["groups"].get("League")
        elsewhere = sum(r["apps"] or 0 for r in season if not same_club(r) and _canon(r["competition_group"]) == "League")
        if league and elsewhere and elsewhere + league[0] > MAX_SEASON_APPS:   # impossible avec ce qu'il a joué ailleurs : la ligne de la page est fausse
            continue
        if not mine:
            if any(r["qid"] is None for r in season):                        # un club non identifié cette saison : peut-être le même, on n'ajoute rien
                continue
            if league and any(_canon(r["competition_group"]) == "League" and (r["apps"], r["goals"]) == league[:2] for r in season):      # le même sous un autre nom
                continue
            known = next((r for r in rows if same_club(r)), None)             # même nom et même lien que les autres saisons : le site groupe par nom
            new = [{"club": known["club"] if known else block["club"], "club_link": known["club_link"] if known else block["club_link"], "qid": block["qid"], "season": block["season"], "division": block["division"],
                    "competition_group": g, "apps": a, "goals": s, "assists": x} for g, (a, s, x) in block["groups"].items()]
            at = max((i + 1 for i, r in enumerate(rows) if r["season"] <= block["season"]), default=0)
            rows[at:at] = new
            continue
        groups: dict[str, list[dict]] = {}
        for r in mine:
            groups.setdefault(_canon(r["competition_group"]), []).append(r)
        last = max(i for i, r in enumerate(rows) if any(r is m for m in mine))
        for g, (apps, goals, assists) in block["groups"].items():
            same = groups.get(g)
            if same is None:
                if g in ("League", "Continental") or not _CUPS & groups.keys():      # une coupe déjà là sous un autre nom ne se compte pas deux fois
                    last += 1
                    rows.insert(last, {**mine[-1], "competition_group": g, "apps": apps, "goals": goals, "assists": assists})
                continue
            if len(same) != 1:
                continue
            r = same[0]
            if apps > (r["apps"] or 0) and (r["goals"] is None or (goals is not None and goals >= r["goals"])):      # le tableau du joueur est en retard
                r["apps"], r["goals"], r["assists"] = apps, goals, _best(r["assists"], assists)
            elif apps == r["apps"]:
                if r["goals"] is None:
                    r["goals"] = goals
                if r["assists"] is None and goals == r["goals"]:
                    r["assists"] = assists
    return rows


_COLUMNS = ("club", "club_link", "season", "division", "competition_group", "apps", "goals", "assists")


def consolidate(con: duckdb.DuckDBPyConnection) -> int:
    """Crée la table temporaire `stat_club_merged` (celle que l'export publie) et rend le nombre de joueurs que les pages de club ont complétés."""
    con.execute("""CREATE OR REPLACE TEMP TABLE stat_club_merged AS
                   SELECT player_id, seq, club, club_link, season, division, competition_group, apps, goals, assists FROM player_stat_club""")
    pages: dict[int, dict[tuple[int, str], dict]] = {}
    for pid, club_id, label, group, apps, goals, assists, code, title, name, qid in con.execute("""
            SELECT s.player_id, s.club_id, s.season_label, s.competition_group, s.apps, s.goals, s.assists, co.code, c.wikipedia_title,
                   coalesce(c.name_en, c.wikipedia_title), c.wikidata_qid
            FROM club_season_stat s JOIN club c ON c.id = s.club_id
            JOIN season se ON se.label = s.season_label JOIN club_season cs ON cs.club_id = s.club_id AND cs.season_id = se.id
            JOIN competition co ON co.id = cs.competition_id ORDER BY s.player_id, s.season_label, s.club_id""").fetchall():
        block = pages.setdefault(pid, {}).setdefault((club_id, label), {
            "season": f"{label[:4]}–{label[5:]}", "club": name, "club_link": title, "qid": qid, "division": BIG_FIVE.get(code), "groups": {}})
        block["groups"][group] = (apps, goals, assists)
    if not pages:
        return 0
    ours: dict[int, list[dict]] = {}
    for row in con.execute(f"""SELECT p.player_id, {', '.join('p.' + c for c in _COLUMNS)}, coalesce(cl.wikidata_qid, q.qid)
            FROM player_stat_club p LEFT JOIN club cl ON cl.wikipedia_title = p.club_link LEFT JOIN club_link_qid q ON q.link_title = p.club_link
            WHERE p.player_id IN (SELECT unnest(?)) ORDER BY p.player_id, p.seq""", [list(pages)]).fetchall():
        ours.setdefault(row[0], []).append(dict(zip((*_COLUMNS, "qid"), row[1:])))
    changed: dict[int, list[dict]] = {}
    for pid, blocks in pages.items():
        merged = merge_player(ours.get(pid, []), list(blocks.values()))
        if merged != ours.get(pid, []):
            changed[pid] = merged
    if changed:
        con.execute("DELETE FROM stat_club_merged WHERE player_id IN (SELECT unnest(?))", [list(changed)])
        con.executemany("INSERT INTO stat_club_merged VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [[pid, seq, *(r[c] for c in _COLUMNS)] for pid, rows in changed.items() for seq, r in enumerate(rows, 1)])
    return len(changed)
