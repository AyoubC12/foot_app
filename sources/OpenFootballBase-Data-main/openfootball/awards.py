"""Ballon d'Or : le classement de chaque édition, lu dans le tableau de la page Wikipedia « <année> Ballon d'Or » (rien d'autre).

Le tableau varie d'une édition à l'autre (rang | joueur | nationalité | poste | club(s) | points, ou avec le détail des votes) : les colonnes sont
repérées par leur titre. Une cellule illisible reste vide ; un joueur sans page garde son nom sans lien.
"""
from __future__ import annotations

import re
from typing import Callable

import duckdb

from openfootball.parse.squad import _name_and_link, clean
from openfootball.parse.stats import _TABLE, _grid, _headers, _int, _link, _text
from openfootball.sources.wikidata import club_qids

AWARD = "BALLON_DOR"
_RANK = re.compile(r"^\s*(\d{1,2})(?:st|nd|rd|th)?\b", re.I)


def parse_ranking(wikitext: str) -> list[dict]:
    """Lignes (rang, joueur, lien, club, lien du club, points) du premier tableau « Rank | Player… » de la page."""
    for tbl in _TABLE.findall(clean(wikitext)):
        rows = _grid(tbl)
        labels, start = _headers(rows)
        names = [b.lower() for _, b in labels]
        col = "player" if "player" in names else "name" if "name" in names else None      # les éditions d'avant 2000 titrent « Name »
        if not start or col is None:
            continue
        ri = next((i for i, n in enumerate(names) if n.startswith("rank") or n in ("#", "pos", "place")), 0)
        pi = names.index(col)
        ci = next((i for i, n in enumerate(names) if n.startswith("club")), None)
        gi = next((i for i, n in enumerate(names) if n in ("points", "total", "pts")), None)
        out = []
        for cells in rows[start:]:
            if len(cells) <= max(ri, pi):
                continue
            m = _RANK.match(cells[ri].text)
            if not m:
                continue
            name, link = _name_and_link(cells[pi].raw, full=True)
            if not name:
                continue
            club = cells[ci] if ci is not None and ci < len(cells) else None
            out.append({"rank": int(m.group(1)), "player": name, "player_link": link,
                        "club": _text(club.raw.split("<br")[0]) if club else None, "club_link": _link(club.raw) if club else None,
                        "points": _int(cells[gi].raw) if gi is not None and gi < len(cells) else None})
        if out:
            return out
    return []


_YEAR_COLS = ("year", "season", "edition")
_PLAYER_COLS = ("player", "winner", "name", "player(s)")


def _header_row(rows) -> tuple[list[str], int]:
    """(libellés en minuscules, première ligne de données) : la ligne d'en-tête est l'une des trois premières (un titre de tableau peut la précéder)."""
    for i, cells in enumerate(rows[:3]):
        names = [c.text.lower() for c in cells]
        if any(n in _YEAR_COLS for n in names) and any(n in _PLAYER_COLS for n in names):
            return names, i + 1
    return [], 0


def _end_year(text: str) -> int | None:
    """« 1991 » -> 1991 ; « 2010–11 » -> 2011 ; « 1999–2000 » -> 2000 : l'année où la saison se termine."""
    t = re.sub(r"\[\d+\]", "", text)
    t = t.strip()
    m = re.match(r"(\d{4})\s*[–—-]\s*(\d{2,4})", t)
    if m:
        a, b = m.group(1), m.group(2)
        return int(a[:2] + b) if len(b) == 2 and int(b) > int(a[2:]) else (int(a[:2]) + 1) * 100 + int(b) if len(b) == 2 else int(b)
    m = re.match(r"(1[89]\d\d|20\d\d)\b", t)
    return int(m.group(1)) if m else None


def award_tables(wikitext: str) -> list[list[dict]]:
    """Un élément par tableau « Année | [Rang] | Joueur | Club » de la page, dans l'ordre : lignes (année, rang, joueur, lien, club, lien du club, points).
    Sans colonne de rang (lauréats seuls), chaque ligne est un rang 1 ; une cellule d'année fusionnée est répétée sur ses lignes."""
    out: list[list[dict]] = []
    wikitext = re.sub(r"\{\{sort\|\{\{flagicon\|[^{}]*\}\}(?!\})", "", wikitext)     # « {{sort|{{flagicon|ALG}} » jamais refermé (page PFA) : il avale le reste de la ligne
    for tbl in _TABLE.findall(clean(wikitext)):
        rows = _grid(tbl)
        names, start = _header_row(rows)
        yi = next((i for i, n in enumerate(names) if n in _YEAR_COLS), None)
        pi = next((i for i, n in enumerate(names) if n in _PLAYER_COLS), None)
        if not start or yi is None or pi is None:
            continue
        ri = next((i for i, n in enumerate(names) if n.startswith("rank")), None)
        ci = next((i for i, n in enumerate(names) if n.startswith(("club", "team"))), None)
        gi = next((i for i, n in enumerate(names) if n in ("points", "votes", "total", "pts")), None)
        got = []
        for cells in rows[start:]:
            if len(cells) <= max(yi, pi):
                continue
            year = _end_year(cells[yi].text)
            name, link = _name_and_link(re.sub(r"\s*\(\d+\)\s*$", "", cells[pi].raw), full=True)     # « Robert Lewandowski (2) » : 2e titre
            if year is None or not name:
                continue
            rank = 1
            if ri is not None and ri < len(cells):
                m = _RANK.match(cells[ri].text)
                if not m:
                    continue
                rank = int(m.group(1))
            club = cells[ci] if ci is not None and ci < len(cells) else None
            got.append({"year": year, "rank": rank, "player": name, "player_link": link,
                        "club": _text(club.raw.split("<br")[0]) if club else None, "club_link": _link(club.raw) if club else None,
                        "points": _int(cells[gi].raw) if gi is not None and gi < len(cells) else None})
        if got:
            out.append(got)
    return out


def parse_awards(wikitext: str, *, pick: tuple[int, ...] | None = None) -> list[dict]:
    """Les lignes des tableaux de `award_tables` retenus (`pick` : leurs numéros ; tous par défaut)."""
    tables = award_tables(wikitext)
    return [r for i, t in enumerate(tables) if pick is None or i in pick for r in t]


def import_ballon_dor(con: duckdb.DuckDBPyConnection, wp, *, since: int = 1956, until: int = 2026, log: Callable[[str], None] = print) -> int:
    """Classement de chaque édition de `since` à `until` (l'édition 2020 n'a pas eu lieu : pas de tableau, rien d'écrit)."""
    titles = {y: f"{y} Ballon d'Or" for y in range(since, until + 1)}
    rows: list[tuple] = []
    for y, page in zip(titles, wp.get_pages(list(titles.values()))):
        got = parse_ranking(page.wikitext) if page.exists and page.wikitext else []
        if not got:
            log(f"  {y} : pas de classement lu")
            continue
        for r in got:
            rows.append((y, r, page.resolved_title or page.title))
    links = sorted({r["player_link"] for _, r, _ in rows if r["player_link"]} | {r["club_link"] for _, r, _ in rows if r["club_link"]})
    qids = club_qids(wp, links) if links else {}
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM award_ranking WHERE award = ? AND year BETWEEN ? AND ?", [AWARD, since, until])
        for y, r, src in rows:
            pq = qids.get(r["player_link"]) if r["player_link"] else None
            cq = qids.get(r["club_link"]) if r["club_link"] else None
            club = con.execute("SELECT id FROM club WHERE wikidata_qid = ? OR wikipedia_title = ?", [cq, r["club_link"]]).fetchone() if (cq or r["club_link"]) else None
            con.execute("INSERT INTO award_ranking VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                        [AWARD, y, r["rank"], r["player"], r["player_link"], pq, r["club"], r["club_link"], club[0] if club else None, r["points"], src])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    log(f"  Ballon d'Or : {len(rows)} lignes, {len({y for y, _, _ in rows})} éditions")
    return len(rows)


# code -> (page Wikipedia, numéros des tableaux retenus, (année, joueur) attendus en tête du premier tableau retenu).
# Un tableau dont la tête ne correspond pas (page remaniée) n'est pas écrit : mieux vaut un prix absent qu'un prix faux.
AWARDS: dict[str, tuple[str, tuple[int, ...], tuple[int, str]]] = {
    "FIFA_WORLD_PLAYER": ("FIFA World Player of the Year", (0,), (1991, "Lothar Matthäus")),
    "FIFA_BEST": ("The Best FIFA Men's Player", (0,), (2016, "Cristiano Ronaldo")),
    "UEFA_BEST_PLAYER": ("UEFA Men's Player of the Year Award", (0,), (2011, "Lionel Messi")),
    "GOLDEN_SHOE": ("European Golden Shoe", (0,), (1968, "Eusébio")),
    "AFRICAN_FOOTBALLER_FF": ("African Footballer of the Year", (0,), (1970, "Salif Keïta")),
    "AFRICAN_FOOTBALLER_CAF": ("African Footballer of the Year", (2,), (1992, "Abedi Pele")),
    "SOUTH_AMERICAN_EL_MUNDO": ("South American Footballer of the Year", (0,), (1971, "Tostão")),
    "SOUTH_AMERICAN_EL_PAIS": ("South American Footballer of the Year", (3,), (1986, "Antonio Alzamendi")),
    "GOLDEN_BOY": ("Golden Boy (award)", (0,), (2003, "Rafael van der Vaart")),
    "KOPA": ("Kopa Trophy", (0,), (2018, "Kylian Mbappé")),
    "YASHIN": ("Yashin Trophy", (0,), (2019, "Alisson")),
    "GERD_MULLER": ("Gerd Müller Trophy", (0,), (2021, "Robert Lewandowski")),
    "PFA_PLAYERS": ("PFA Players' Player of the Year", (0,), (1974, "Norman Hunter")),
    "FWA": ("FWA Footballer of the Year", (0,), (1948, "Stanley Matthews")),
    "UCL_PLAYER": ("UEFA Club Football Awards", (0,), (2022, "Karim Benzema")),
    "UCL_YOUNG_PLAYER": ("UEFA Club Football Awards", (1,), (2022, "Vinícius Júnior")),
    "UCL_GOALKEEPER": ("UEFA Club Football Awards", (4,), (1998, "Peter Schmeichel")),
    "UCL_DEFENDER": ("UEFA Club Football Awards", (6,), (1998, "Fernando Hierro")),
    "UCL_MIDFIELDER": ("UEFA Club Football Awards", (8,), (1998, "Zinedine Zidane")),
    "UCL_FORWARD": ("UEFA Club Football Awards", (10,), (1998, "Ronaldo")),
}
TEAMS = {"UEFA_TEAM_OF_THE_YEAR": "UEFA Team of the Year", "FIFPRO_WORLD_XI": "FIFPRO World 11"}


def parse_team_sections(wikitext: str) -> list[dict]:
    """« Team of the Year 2001 » : une section par année, un tableau « Player | Team(s) | Appearance » de onze lignes."""
    out: list[dict] = []
    parts = re.split(r"^==\s*Team of the Year (\d{4})\s*==\s*$", wikitext, flags=re.M)
    for year, body in zip(parts[1::2], parts[2::2]):
        for tbl in _TABLE.findall(clean(body)):
            rows = _grid(tbl)
            names = [c.text.lower() for c in rows[0]] if rows else []
            if "player" not in names:
                continue
            pi = names.index("player")
            ci = next((i for i, n in enumerate(names) if n.startswith(("team", "club"))), None)
            n = 0
            for cells in rows[1:]:
                name, link = _name_and_link(cells[pi].raw, full=True) if len(cells) > pi else (None, None)
                if not name:
                    continue
                n += 1
                club = cells[ci] if ci is not None and ci < len(cells) else None
                out.append({"year": int(year), "rank": n, "player": name, "player_link": link,
                            "club": _text(club.raw.split("<br")[0]) if club else None, "club_link": _link(club.raw) if club else None, "points": None})
            break
    return out


def parse_world_xi(wikitext: str) -> list[dict]:
    """« FIFPRO Men's World 11 » : un tableau « Year | Goalkeeper | Defenders | Midfielders | Forwards », les joueurs d'une case séparés par des retours à la ligne
    (« [[Joueur]] ''([[Club]])'' »). Seule la section des hommes est lue ; le rang suit l'ordre de lecture sur l'année."""
    men = re.split(r"^==\s*FIFPRO Women's World 11\s*==", wikitext, flags=re.M)[0]
    out: list[dict] = []
    for tbl in _TABLE.findall(clean(men)):
        rows = _grid(tbl)
        names = [c.text.lower() for c in rows[0]] if rows else []
        if not names or names[0] != "year" or not any(n.startswith("goalkeeper") for n in names):
            continue
        for cells in rows[1:]:
            year = _end_year(cells[0].text)
            if year is None:
                continue
            n = 0
            for cell in cells[1:]:
                for entry in re.split(r"<br\s*/?>", cell.raw):
                    m = re.search(r"\(\s*(\[\[[^\]]+\]\][^)]*)\)\s*'*\s*$", entry.strip())      # « ''([[AC Milan|Milan]])'' » : le club, en italique
                    head = entry.strip()[:m.start()] if m else entry
                    name, link = _name_and_link(head, full=True)
                    if not name:
                        continue
                    n += 1
                    out.append({"year": year, "rank": n, "player": name, "player_link": link,
                                "club": _text(m.group(1)) if m else None, "club_link": _link(m.group(1)) if m else None, "points": None})
        if out:
            break
    return out


def _store(con: duckdb.DuckDBPyConnection, wp, batches: dict[str, tuple[str, list[dict]]]) -> int:
    """Remplace, par distinction, les lignes de `award_ranking` : {code: (page lue, lignes)}. Une distinction sans ligne n'efface rien."""
    links = sorted({r[k] for _, rows in batches.values() for r in rows for k in ("player_link", "club_link") if r[k]})
    qids = club_qids(wp, links) if links else {}
    written = 0
    con.execute("BEGIN")
    try:
        for code, (src, rows) in batches.items():
            if not rows:
                continue
            con.execute("DELETE FROM award_ranking WHERE award = ?", [code])
            for r in rows:
                pq = qids.get(r["player_link"]) if r["player_link"] else None
                cq = qids.get(r["club_link"]) if r["club_link"] else None
                club = con.execute("SELECT id FROM club WHERE wikidata_qid = ? OR wikipedia_title = ?", [cq, r["club_link"]]).fetchone() if (cq or r["club_link"]) else None
                con.execute("INSERT INTO award_ranking VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                            [code, r["year"], r["rank"], r["player"], r["player_link"], pq, r["club"], r["club_link"], club[0] if club else None, r["points"], src])
                written += 1
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return written


def import_awards(con: duckdb.DuckDBPyConnection, wp, *, log: Callable[[str], None] = print) -> int:
    """Les prix de `AWARDS` et les « onze » de `TEAMS`. Un tableau dont la première ligne n'est pas celle attendue est ignoré (et dit)."""
    pages = {p.title: p for p in wp.get_pages(sorted({v[0] for v in AWARDS.values()} | set(TEAMS.values())))}
    batches: dict[str, tuple[str, list[dict]]] = {}
    for code, (title, pick, (year0, player0)) in AWARDS.items():
        page = pages.get(title)
        tables = award_tables(page.wikitext) if page and page.exists and page.wikitext else []
        chosen = [tables[i] for i in pick if i < len(tables)]
        first = chosen[0][0] if chosen else None
        if not first or (first["year"], first["player"]) != (year0, player0):
            log(f"  {code} : tableau non reconnu (attendu {year0} {player0}), ignoré")
            continue
        rows = [r for t in chosen for r in t]
        batches[code] = (page.resolved_title or page.title, rows)
        log(f"  {code} : {len(rows)} lignes, {rows[0]['year']}-{rows[-1]['year']}")
    for code, title in TEAMS.items():
        page = pages.get(title)
        rows = []
        if page and page.exists and page.wikitext:
            rows = parse_world_xi(page.wikitext) if code == "FIFPRO_WORLD_XI" else parse_team_sections(page.wikitext)
        sizes = {sum(1 for r in rows if r["year"] == y) for y in {r["year"] for r in rows}}
        if not rows or sizes - {11}:
            log(f"  {code} : onze incomplets ({sorted(sizes)}), ignoré")
            continue
        batches[code] = (page.resolved_title or page.title, rows)
        log(f"  {code} : {len({r['year'] for r in rows})} années de onze joueurs")
    return _store(con, wp, batches)


# code -> (page Wikipedia, numéros des tableaux retenus, (année, joueur) attendus en tête du premier tableau retenu).
# Un tableau dont la tête ne correspond pas (page remaniée) n'est pas écrit : mieux vaut un prix absent qu'un prix faux.
AWARDS: dict[str, tuple[str, tuple[int, ...], tuple[int, str]]] = {
    "FIFA_WORLD_PLAYER": ("FIFA World Player of the Year", (0,), (1991, "Lothar Matthäus")),
    "FIFA_BEST": ("The Best FIFA Men's Player", (0,), (2016, "Cristiano Ronaldo")),
    "UEFA_BEST_PLAYER": ("UEFA Men's Player of the Year Award", (0,), (2011, "Lionel Messi")),
    "GOLDEN_SHOE": ("European Golden Shoe", (0,), (1968, "Eusébio")),
    "AFRICAN_FOOTBALLER_FF": ("African Footballer of the Year", (0,), (1970, "Salif Keïta")),
    "AFRICAN_FOOTBALLER_CAF": ("African Footballer of the Year", (2,), (1992, "Abedi Pele")),
    "SOUTH_AMERICAN_EL_MUNDO": ("South American Footballer of the Year", (0,), (1971, "Tostão")),
    "SOUTH_AMERICAN_EL_PAIS": ("South American Footballer of the Year", (3,), (1986, "Antonio Alzamendi")),
    "GOLDEN_BOY": ("Golden Boy (award)", (0,), (2003, "Rafael van der Vaart")),
    "KOPA": ("Kopa Trophy", (0,), (2018, "Kylian Mbappé")),
    "YASHIN": ("Yashin Trophy", (0,), (2019, "Alisson")),
    "GERD_MULLER": ("Gerd Müller Trophy", (0,), (2021, "Robert Lewandowski")),
    "PFA_PLAYERS": ("PFA Players' Player of the Year", (0,), (1974, "Norman Hunter")),
    "FWA": ("FWA Footballer of the Year", (0,), (1948, "Stanley Matthews")),
    "UCL_PLAYER": ("UEFA Club Football Awards", (0,), (2022, "Karim Benzema")),
    "UCL_YOUNG_PLAYER": ("UEFA Club Football Awards", (1,), (2022, "Vinícius Júnior")),
    "UCL_GOALKEEPER": ("UEFA Club Football Awards", (4,), (1998, "Peter Schmeichel")),
    "UCL_DEFENDER": ("UEFA Club Football Awards", (6,), (1998, "Fernando Hierro")),
    "UCL_MIDFIELDER": ("UEFA Club Football Awards", (8,), (1998, "Zinedine Zidane")),
    "UCL_FORWARD": ("UEFA Club Football Awards", (10,), (1998, "Ronaldo")),
}
TEAMS = {"UEFA_TEAM_OF_THE_YEAR": "UEFA Team of the Year", "FIFPRO_WORLD_XI": "FIFPRO World 11"}


def parse_team_sections(wikitext: str) -> list[dict]:
    """« Team of the Year 2001 » : une section par année, un tableau « Player | Team(s) | Appearance » de onze lignes."""
    out: list[dict] = []
    parts = re.split(r"^==\s*Team of the Year (\d{4})\s*==\s*$", wikitext, flags=re.M)
    for year, body in zip(parts[1::2], parts[2::2]):
        for tbl in _TABLE.findall(clean(body)):
            rows = _grid(tbl)
            names = [c.text.lower() for c in rows[0]] if rows else []
            if "player" not in names:
                continue
            pi = names.index("player")
            ci = next((i for i, n in enumerate(names) if n.startswith(("team", "club"))), None)
            n = 0
            for cells in rows[1:]:
                name, link = _name_and_link(cells[pi].raw, full=True) if len(cells) > pi else (None, None)
                if not name:
                    continue
                n += 1
                club = cells[ci] if ci is not None and ci < len(cells) else None
                out.append({"year": int(year), "rank": n, "player": name, "player_link": link,
                            "club": _text(club.raw.split("<br")[0]) if club else None, "club_link": _link(club.raw) if club else None, "points": None})
            break
    return out


def parse_world_xi(wikitext: str) -> list[dict]:
    """« FIFPRO Men's World 11 » : un tableau « Year | Goalkeeper | Defenders | Midfielders | Forwards », les joueurs d'une case séparés par des retours à la ligne
    (« [[Joueur]] ''([[Club]])'' »). Seule la section des hommes est lue ; le rang suit l'ordre de lecture sur l'année."""
    men = re.split(r"^==\s*FIFPRO Women's World 11\s*==", wikitext, flags=re.M)[0]
    out: list[dict] = []
    for tbl in _TABLE.findall(clean(men)):
        rows = _grid(tbl)
        names = [c.text.lower() for c in rows[0]] if rows else []
        if not names or names[0] != "year" or not any(n.startswith("goalkeeper") for n in names):
            continue
        for cells in rows[1:]:
            year = _end_year(cells[0].text)
            if year is None:
                continue
            n = 0
            for cell in cells[1:]:
                for entry in re.split(r"<br\s*/?>", cell.raw):
                    m = re.search(r"\(\s*(\[\[[^\]]+\]\][^)]*)\)\s*'*\s*$", entry.strip())      # « ''([[AC Milan|Milan]])'' » : le club, en italique
                    head = entry.strip()[:m.start()] if m else entry
                    name, link = _name_and_link(head, full=True)
                    if not name:
                        continue
                    n += 1
                    out.append({"year": year, "rank": n, "player": name, "player_link": link,
                                "club": _text(m.group(1)) if m else None, "club_link": _link(m.group(1)) if m else None, "points": None})
        if out:
            break
    return out


def _store(con: duckdb.DuckDBPyConnection, wp, batches: dict[str, tuple[str, list[dict]]]) -> int:
    """Remplace, par distinction, les lignes de `award_ranking` : {code: (page lue, lignes)}. Une distinction sans ligne n'efface rien."""
    links = sorted({r[k] for _, rows in batches.values() for r in rows for k in ("player_link", "club_link") if r[k]})
    qids = club_qids(wp, links) if links else {}
    written = 0
    con.execute("BEGIN")
    try:
        for code, (src, rows) in batches.items():
            if not rows:
                continue
            con.execute("DELETE FROM award_ranking WHERE award = ?", [code])
            for r in rows:
                pq = qids.get(r["player_link"]) if r["player_link"] else None
                cq = qids.get(r["club_link"]) if r["club_link"] else None
                club = con.execute("SELECT id FROM club WHERE wikidata_qid = ? OR wikipedia_title = ?", [cq, r["club_link"]]).fetchone() if (cq or r["club_link"]) else None
                con.execute("INSERT INTO award_ranking VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                            [code, r["year"], r["rank"], r["player"], r["player_link"], pq, r["club"], r["club_link"], club[0] if club else None, r["points"], src])
                written += 1
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return written


def import_awards(con: duckdb.DuckDBPyConnection, wp, *, log: Callable[[str], None] = print) -> int:
    """Les prix de `AWARDS` et les « onze » de `TEAMS`. Un tableau dont la première ligne n'est pas celle attendue est ignoré (et dit)."""
    pages = {p.title: p for p in wp.get_pages(sorted({v[0] for v in AWARDS.values()} | set(TEAMS.values())))}
    batches: dict[str, tuple[str, list[dict]]] = {}
    for code, (title, pick, (year0, player0)) in AWARDS.items():
        page = pages.get(title)
        tables = award_tables(page.wikitext) if page and page.exists and page.wikitext else []
        chosen = [tables[i] for i in pick if i < len(tables)]
        first = chosen[0][0] if chosen else None
        if not first or (first["year"], first["player"]) != (year0, player0):
            log(f"  {code} : tableau non reconnu (attendu {year0} {player0}), ignoré")
            continue
        rows = [r for t in chosen for r in t]
        batches[code] = (page.resolved_title or page.title, rows)
        log(f"  {code} : {len(rows)} lignes, {rows[0]['year']}-{rows[-1]['year']}")
    for code, title in TEAMS.items():
        page = pages.get(title)
        rows = []
        if page and page.exists and page.wikitext:
            rows = parse_world_xi(page.wikitext) if code == "FIFPRO_WORLD_XI" else parse_team_sections(page.wikitext)
        sizes = {sum(1 for r in rows if r["year"] == y) for y in {r["year"] for r in rows}}
        if not rows or sizes - {11}:
            log(f"  {code} : onze incomplets ({sorted(sizes)}), ignoré")
            continue
        batches[code] = (page.resolved_title or page.title, rows)
        log(f"  {code} : {len({r['year'] for r in rows})} années de onze joueurs")
    return _store(con, wp, batches)
