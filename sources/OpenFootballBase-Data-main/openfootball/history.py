"""Histoire des coupes, lue sur les pages Wikipedia de chaque saison : coupes nationales des cinq grands pays, Coupe des clubs champions / Ligue des champions
et Coupe de l'UEFA / Ligue Europa avant les saisons qu'OpenFootball fournit, et effectifs des Coupes du monde et des Euros.

Ces pages ne changent plus : la commande `history` se lance une fois (les données restent dans les releases). Seule la saison en cours des coupes nationales
est relue par `matches`. Une compétition-saison fournie par une autre source n'est jamais remplacée.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Callable

import duckdb

from openfootball.footballbox import _clean, _params, _player, _team
from openfootball.sources.wikidata import club_qids
from openfootball.tournaments import EURO_YEARS, WORLD_CUP_YEARS, Game, parse_page

CUPS = {"FRA-CDF": "Coupe de France", "ENG-FAC": "FA Cup", "ITA-CI": "Coppa Italia", "ESP-CDR": "Copa del Rey", "DEU-DFB": "DFB-Pokal"}
SOURCE = "wikipedia:cup"


def season_title(code: str, year: int) -> str:
    """Titre de la page de la saison : « 1999–2000 FA Cup », « 1970–71 European Cup », « 2015–16 UEFA Europa League »."""
    span = f"{year}–{year + 1}" if (year + 1) % 100 == 0 else f"{year}–{(year + 1) % 100:02d}"
    if code == "UEFA-CL":
        return f"{span} {'European Cup' if year <= 1991 else 'UEFA Champions League'}"
    if code == "UEFA-EL":
        return f"{span} {'UEFA Cup' if year <= 2008 else 'UEFA Europa League'}"
    return f"{span} {CUPS[code]}"


def season_pages(wp, title: str) -> list:
    """La page de la saison et celles de ses phases finales et de groupes (qualifications exclues), citées depuis elle."""
    main = wp.get_pages([title])[0]
    if not main.exists:
        return []
    bases = "|".join(re.escape(b) for b in dict.fromkeys((title, main.resolved_title or title)))
    part = rf"(?:{bases}) (?:(?:first |second )?group stage|league phase|knockout (?:stage|phase)(?: play-offs)?|final phase|final)"
    final = rf"\d{{4}} (?:{re.escape(title.split(' ', 1)[1])}) [Ff]inal"
    cited = rf"(?:\[\[|#lst[hx]?:|\{{\{{\s*[Mm]ain\s*\|)\s*({part}|{final})\s*(?=[\]|#}}])"
    pages, seen = [main], {main.title, main.resolved_title}
    for page in pages:
        titles = [t for t in dict.fromkeys(m[1].strip() for m in re.finditer(cited, page.wikitext or "")) if t not in seen]
        seen.update(titles)
        pages += [p for p in wp.get_pages(titles) if p.exists] if titles else []
    return pages


def _club_team(value: str) -> str | None:
    """« [[FK Austria Wien|Austria Wien]] {{flagicon|AUT}} » -> « lien|nom affiché » (place pas encore attribuée : None)."""
    link, shown = _team(value)
    shown = re.sub(r"\[\[|\]\]|'''?|<[^>]*>|\(\d+\)|\|", "", shown).strip()
    return f"{link or ''}|{shown}" if shown and not re.search(r"winner|loser|\btbd\b|\bbye\b|to be", shown, re.I) else None


def games_of(pages: list, year: int) -> list[Game]:
    """Matchs joués dans la saison, un par date et par affiche : la page la plus détaillée l'emporte."""
    # une saison va de juillet à juin ; 2019/20, interrompue, a fini en août. Une fenêtre plus large comptait des matchs dans deux saisons.
    first, last = date(year, 9, 1) if year == 2020 else date(year, 7, 1), date(year + 1, 8, 31) if year == 2019 else date(year + 1, 6, 30)
    best: dict[tuple, Game] = {}
    for page in pages:
        heads = [(m.start(), m[1]) for m in re.finditer(r"^==[ \t]*([^=\n][^\n]*?)[ \t]*==[ \t]*$", _clean(page.wikitext or ""), re.M)]
        for g in parse_page(page.wikitext or "", page.resolved_title or page.title, team=_club_team, headings=heads):
            day = g.box.day
            if day is None or g.box.ft is None or not first <= day <= last:
                continue
            key = (day, *(t.split("|")[0] or t.split("|")[1] for t in (g.home, g.away)))          # la page liée, sinon le nom affiché
            old = best.get(key)
            if old is None or len(g.lineups) * 10 + len(g.box.goals) > len(old.lineups) * 10 + len(old.box.goals):
                if old is not None:
                    g.group, g.section = g.group or old.group, g.section or old.section
                best[key] = g
            else:
                old.group = old.group or g.group
    return sorted(best.values(), key=lambda g: g.box.day)


def _round_name(g: Game) -> str | None:
    if g.group:
        return "Matchday"
    head = (g.section or "").strip()
    low = head.lower()
    for key, name in (("round of 64", "Round of 64"), ("round of 32", "Round of 32"), ("round of 16", "Round of 16"), ("quarter", "Quarter-finals"),
                      ("semi", "Semi-finals"), ("third place", "Match for third place")):
        if key in low:
            return name
    if low in ("final", "finals") or g.round == "Final":
        return "Final"
    return head or g.round


def write_season(con: duckdb.DuckDBPyConnection, code: str, label: str, games: list[Game], clubs: dict[str, int]) -> int:
    """Remplace d'un bloc les matchs de la compétition-saison, si elle est vide ou vient déjà d'ici et que la page n'en donne pas moins. Renvoie le nombre écrit."""
    other, had = con.execute("SELECT count(*) FILTER (source_ref IS DISTINCT FROM ?), count(*) FROM match WHERE competition_code = ? AND season_label = ?",
                             [SOURCE, code, label]).fetchone()
    if other or not games or len(games) < had:
        return 0
    for table in ("match_goal", "match_card", "match_lineup"):
        con.execute(f"DELETE FROM {table} WHERE match_id IN (SELECT id FROM match WHERE competition_code = ? AND season_label = ?)", [code, label])
    con.execute("DELETE FROM match WHERE competition_code = ? AND season_label = ?", [code, label])
    first = con.execute("SELECT coalesce(max(id), 0) + 1 FROM match").fetchone()[0]
    # un club écrit de deux façons dans la saison (« Hamburg », « Hamburger SV ») porte son nom le plus fréquent
    written: dict[int, dict[str, int]] = {}
    for g in games:
        for team in (g.home, g.away):
            link, name = team.split("|")
            if link in clubs:
                written.setdefault(clubs[link], {}).setdefault(name, 0)
                written[clubs[link]][name] += 1
    shown = {cid: max(names, key=names.get) for cid, names in written.items()}
    matches, goals, cards, lineups = [], [], [], []
    for mid, g in enumerate(games, first):
        (hl, hn), (al, an) = g.home.split("|"), g.away.split("|")
        fh, fa = g.box.ft
        matches.append([mid, code, label, _round_name(g), g.group, g.box.day, shown.get(clubs.get(hl), hn), shown.get(clubs.get(al), an), clubs.get(hl), clubs.get(al), fh, fa, fh if g.aet else None, fa if g.aet else None,
                        *(g.pens or (None, None)), g.ground, g.box.attendance, g.box.referee, SOURCE])
        if g.box.goals and (sum(x.side == "home" for x in g.box.goals), sum(x.side == "away" for x in g.box.goals)) == (fh, fa):
            goals += [[mid, seq, x.side, x.player, x.minute, x.kind] for seq, x in enumerate(g.box.goals, 1)]
        cards += [[mid, seq, *c] for seq, c in enumerate(g.cards or g.box.cards, 1)]
        seqs: dict[str, int] = {}
        for side, player, role, minute, captain in g.lineups:
            seqs[side] = seqs.get(side, 0) + 1
            lineups.append([mid, side, seqs[side], player, role, minute, captain])
    con.executemany("""INSERT INTO match (id, competition_code, season_label, round, group_name, match_date, home_name, away_name, home_club_id, away_club_id, ft_home, ft_away,
                                          et_home, et_away, pen_home, pen_away, ground, attendance, referee, source_ref) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", matches)
    for sql, rows in (("INSERT INTO match_goal (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", goals),
                      ("INSERT INTO match_card (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", cards),
                      ("INSERT INTO match_lineup (match_id, side, seq, player_name, role, minute, captain) VALUES (?,?,?,?,?,?,?)", lineups)):
        if rows:
            con.executemany(sql, rows)
    return len(matches)


def import_cup_seasons(con: duckdb.DuckDBPyConnection, wp, code: str, years: list[int], *, qids: Callable = club_qids,
                       log: Callable[[str], None] = print) -> int:
    """Saisons `years` d'une coupe. Les clubs sont reconnus par l'identifiant Wikidata de la page liée ; les autres gardent leur nom seul."""
    ours = {q: cid for cid, q in con.execute("SELECT id, wikidata_qid FROM club WHERE wikidata_qid IS NOT NULL").fetchall()}
    total = 0
    for year in years:
        games = games_of(season_pages(wp, season_title(code, year)), year)
        if not games:
            continue
        links = sorted({t.split("|")[0] for g in games for t in (g.home, g.away)} - {""})
        found = qids(wp, links) if links else {}
        clubs = {link: ours[found[link]] for link in links if found.get(link) in ours}
        label = f"{year}/{(year + 1) % 100:02d}"
        con.execute("BEGIN")
        try:
            n = write_season(con, code, label, games, clubs)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        total += n
        if n:
            log(f"  {code} {label} : {n} matchs ({sum(bool(g.lineups) for g in games)} avec composition)")
    return total


# --------------------------------------------------------------------------------------------------
# Effectifs des tournois

_PLAYER = re.compile(r"\{\{\s*[Nn]at(?:ional)? fs (?:g )?player\s*(?=\|)")


def parse_squads(wikitext: str) -> list[dict]:
    """Lignes {{nat fs player}} d'une page « squads » ; la sélection est le titre de section qui précède."""
    text = _clean(wikitext)
    heads = [(m.start(), m[2].strip()) for m in re.finditer(r"^(={2,4})[ \t]*(.*?)[ \t]*\1[ \t]*$", text, re.M)]
    out = []
    for m in _PLAYER.finditer(text):
        depth, i = 1, m.end()
        while depth and i < len(text):
            if text.startswith("{{", i):
                depth, i = depth + 1, i + 2
            elif text.startswith("}}", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
        p = _params(text[m.end():i - 2])
        team = next((h for pos, h in reversed(heads) if pos < m.start() and not re.fullmatch(r"Group .+", h)), None)
        name = _player(p.get("name", ""))
        if not team or not name:
            continue
        link = re.search(r"\[\[([^\]|#]+)", p.get("name", ""))
        club = re.search(r"\[\[([^\]|#]+)(?:\|([^\]]*))?\]\]", p.get("club", ""))
        numbers = [int(x) for x in re.findall(r"\|\s*(\d+)", p.get("age", ""))]          # {{birth date and age2|df=y|référence a|m|j|naissance a|m|j}}
        try:
            born = date(*numbers[3:6]) if len(numbers) >= 6 else date(*numbers) if len(numbers) == 3 else None      # {{birth date and age|a|m|j}}
        except ValueError:
            born = None
        number, caps, goals = (re.match(r"\d+", p.get(k, "")) for k in ("no", "caps", "goals"))
        out.append({"team": re.sub(r"\{\{[^{}]*\}\}|\[\[|\]\]", "", team).strip(), "number": int(number[0]) if number else None,
                    "position": p.get("pos", "").strip().upper() or None, "name": name, "link": link[1].strip() if link else None, "born": born,
                    "caps": int(caps[0]) if caps else None, "goals": int(goals[0]) if goals else None,
                    "club": (club[2] or club[1]).strip() if club else (p.get("club", "").strip() or None), "club_link": club[1].strip() if club else None,
                    "captain": "captain" in f"{p.get('other', '')} {p.get('name', '')}".lower()})
    return out


def import_tournament_squads(con: duckdb.DuckDBPyConnection, wp, *, qids: Callable = club_qids, log: Callable[[str], None] = print) -> int:
    """Effectifs de toutes les éditions ; chaque édition lue remplace la précédente. Les joueurs reçoivent leur identifiant Wikidata."""
    total = 0
    for code, title, years in (("OF:worldcup", "{y} FIFA World Cup squads", WORLD_CUP_YEARS), ("OF:euro", "UEFA Euro {y} squads", EURO_YEARS)):
        for year in years:
            page = wp.get_pages([title.format(y=year)])[0]
            rows = parse_squads(page.wikitext or "") if page.exists else []
            if not rows:
                continue
            links = sorted({r["link"] for r in rows if r["link"]})
            found = qids(wp, links) if links else {}
            con.execute("BEGIN")
            con.execute("DELETE FROM tournament_squad WHERE competition_code = ? AND season_label = ?", [code, str(year)])
            con.executemany("INSERT INTO tournament_squad VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                            [[code, str(year), r["team"], r["number"], r["position"], r["name"], r["link"], found.get(r["link"]), r["born"], r["caps"], r["goals"],
                              r["club"], r["club_link"], r["captain"]] for r in rows])
            con.execute("COMMIT")
            total += len(rows)
            log(f"  effectifs {code} {year} : {len(rows)} joueurs, {len({r['team'] for r in rows})} sélections")
    return total
