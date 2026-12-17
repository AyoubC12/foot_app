"""Fiches des sélections masculines A, lues sur la Wikipedia anglaise.

- l'infobox RENDUE : écusson, surnom, fédération, confédération, sélectionneur, classement FIFA (actuel, plus haut, plus bas), records,
  participations et meilleur résultat par compétition (le classement actuel vient d'un modèle : le wikitexte ne le dit pas) ;
- la section « Honours » du wikitexte : le palmarès (tournois amicaux exclus) ;
- la section « Current squad » : le dernier effectif connu.

Les sélections lues sont celles que citent les carrières des joueurs (`player_national`) et les effectifs de tournoi. Rien n'est deviné : un champ
absent de la page reste vide. Un écusson déjà enregistré n'est jamais remplacé (comme les logos de clubs).
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Callable
from urllib.parse import unquote

import duckdb

from openfootball.footballbox import _clean
from openfootball.history import parse_squads
from openfootball.parse.squad_html import _Collector, _txt
from openfootball.sources.wikidata import club_qids

_SENIOR = re.compile(r"^(.+?) (?:men's )?national (?:association )?(?:football|soccer) team$")
_HEADING = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$", re.M)
_NOT_HONOURS = re.compile(r"friendly|summary|chronology|award|minor|invitation|unofficial|other|youth|individual|record", re.I)
_PLACES = ((1, re.compile(r"champions?\b|winners?\b|gold", re.I)), (2, re.compile(r"runners?[- ]up|silver|second place", re.I)),
           (3, re.compile(r"third|bronze|3rd", re.I)))
_AS_OF = re.compile(r"(?:as of|correct as of|updated)[:\s]+(\d{1,2} [A-Z][a-z]+ \d{4}|[A-Z][a-z]+ \d{1,2}, \d{4})", re.I)
_SEP = " | "                                      # frontière posée à la place des <br> et des listes


def team_name(title: str) -> str | None:
    """« Chile national football team » -> « Chile » ; une autre équipe (espoirs, féminines, B) -> None."""
    m = _SENIOR.match(title or "")
    return m[1] if m and not re.search(r"women|under-|\bU\d\d|\bB$|\bA'$|\blocal\b|amateur|olympic|youth|futsal|beach", m[1], re.I) else None


def _list(text: str) -> str:
    return ", ".join(p for p in (p.strip(" ,;") for p in text.split("|")) if p).replace(", (", " (")


def _games(text: str) -> str:
    """« A 3–1 B | (ville ; date) » -> une ligne par match."""
    return "\n".join(p.strip() for p in re.sub(r"\s*\|\s*(?=\()", " ", text).split("|") if p.strip())


def parse_infobox(html: str, badge: str | None) -> dict:
    """Champs de l'infobox rendue + `records` : [(compétition, participations, meilleur résultat)]."""
    at = html.find('class="infobox')
    if at < 0:
        return {}
    html = html[html.rfind("<table", 0, at):]
    html = re.sub(r"<(sup|style)\b.*?</\1>", "", html, flags=re.S)
    html = re.sub(r"<br\s*/?>|</li>|</p>|</div>", _SEP, html)
    col = _Collector()
    col.feed(html)
    if not col.tables:
        return {}
    out: dict = {"records": []}
    if badge:
        wanted = badge.replace(" ", "_").casefold()
        for src in re.findall(r'<img[^>]*\ssrc="([^"]+)"', html[:20000]):
            if wanted in unquote(src).casefold():
                out["logo_url"] = "https:" + src.split("?")[0] if src.startswith("//") else src.split("?")[0]
                break
    simple = {"nickname": "nickname", "nickname(s)": "nickname", "association": "association", "confederation": "confederation", "head coach": "coach",
              "captain": "captain", "most caps": "most_caps", "top scorer": "top_scorer", "home stadium": "home_stadium", "fifa code": "fifa_code"}
    ranks = {"current": "rank", "highest": "rank_high", "lowest": "rank_low"}
    blocks = {"first international": "first_game", "biggest win": "biggest_win", "biggest defeat": "biggest_loss"}
    head, ranking = "", False
    for row in col.tables[0][1]:
        cells = [re.sub(r"(\s*\|\s*)+", _SEP, _txt(c)).strip(" |") for c in row]
        cells = [c for c in cells if c]
        if not cells:
            continue
        if len(cells) == 1:
            if head.lower() in blocks and not row[0].header:
                out.setdefault(blocks[head.lower()], _games(cells[0]))
            else:
                head = _list(cells[0])
                ranking = head.lower() == "fifa ranking"
            continue
        key, value = _list(cells[0]).lower(), cells[1]
        if key in simple:
            out.setdefault(simple[key], _list(value))
        elif ranking and key in ranks:                       # le bloc « Elo » a les mêmes libellés : on ne lit que sous « FIFA ranking »
            m = re.match(r"\D{0,3}(\d+)", value)
            if m:
                when = re.search(r"\(([^()]*\d{4})", value)
                out[ranks[key]] = int(m[1])
                out[ranks[key] + "_date"] = _list(when[1]) if when else None
        elif key == "appearances" and head:
            out["records"].append([head, _list(value), None])
        elif key == "best result" and out["records"] and out["records"][-1][0] == head:
            out["records"][-1][2] = _list(value)
    return out


def _plain(wikitext: str) -> str:
    text = re.sub(r"\[\[(?:File|Image):[^\[\]]*\]\]", "", wikitext, flags=re.I)
    text = re.sub(r"<sup\b.*?</sup>|<[^>]*>", "", text, flags=re.S)
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    previous = None
    while previous != text:
        previous, text = text, re.sub(r"\{\{[^{}]*\}\}", "", text)
    return text.replace("'''", "").replace("''", "").replace("&nbsp;", " ")


def parse_honours(wikitext: str) -> list[dict]:
    """« * compétition » puis « ** Champions : 1998, 2018 » -> [{competition, place, years}]. Tournois amicaux et récompenses exclus."""
    text = _clean(wikitext)
    heads = [(m.start(), m.end(), len(m[1]), m[2]) for m in _HEADING.finditer(text)]
    start = next((i for i, h in enumerate(heads) if h[2] == 2 and re.fullmatch(r"(?:Team )?Honou?rs", h[3].strip(), re.I)), None)
    if start is None:
        return []
    stop = next((h[0] for h in heads[start + 1:] if h[2] <= 2), len(text))
    out: dict[tuple[str, int], list[str]] = {}
    competition, skip = None, False
    for line in text[heads[start][1]:stop].split("\n"):
        line = line.strip()
        heading = _HEADING.match(line)
        if heading:
            competition, skip = None, bool(_NOT_HONOURS.search(heading[2]))
        elif skip:
            continue
        elif line.startswith("**"):
            label, sep, rest = _plain(line.lstrip("* ")).partition(":")
            place = next((n for n, rx in _PLACES if rx.search(label)), None)
            years = re.findall(r"\b(?:19|20)\d\d(?:[–-]\d{2,4})?\b", rest)
            if competition and sep and place and years:
                kept = out.setdefault((competition, place), [])
                kept += [y for y in years if y not in kept]
        elif line.startswith("*"):
            competition = _plain(line.lstrip("* ")).split(":")[0].strip(" -–") or None
    return [{"competition": c, "place": p, "years": ", ".join(y)} for (c, p), y in out.items()]


_SORTNAME = re.compile(r"\{\{\s*sortname\s*\|([^{}]*)\}\}", re.I)


def _sortname(m: re.Match) -> str:
    """« {{sortname|Matt|Freese|dab=soccer}} » -> lien « [[Matt Freese (soccer)|Matt Freese]] »."""
    parts = [p.strip() for p in m[1].split("|")]
    named = dict(p.split("=", 1) for p in parts if "=" in p)
    plain = [p for p in parts if "=" not in p]
    name = " ".join(plain[:2]).strip()
    if named.get("nolink"):
        return name
    link = (plain[2] if len(plain) > 2 and plain[2] else name) + (f" ({named['dab']})" if named.get("dab") else "")
    return f"[[{link}|{name}]]"


def parse_current_squad(wikitext: str) -> tuple[date | None, list[dict]]:
    """Section « Current squad » : (date des sélections affichées, joueurs)."""
    wikitext = re.sub(r"<!--.*?-->", "", wikitext, flags=re.S)       # « ===Current squad===<!-- … --> » : le commentaire cachait le titre
    heads = [(m.start(), len(m[1]), m[2]) for m in _HEADING.finditer(wikitext)]
    at = next((i for i, h in enumerate(heads) if re.fullmatch(r"(?:(?:Current|Latest) )?(?:squad|roster)", h[2].strip(), re.I)), None)
    if at is None:
        return None, []
    start, level, _ = heads[at]
    section = wikitext[start:next((h[0] for h in heads[at + 1:] if h[1] <= level), len(wikitext))]
    as_of, found = None, _AS_OF.search(_plain(section))
    if found:
        for pattern in ("%d %B %Y", "%B %d, %Y"):
            try:
                as_of = datetime.strptime(found[1], pattern).date()
                break
            except ValueError:
                pass
    return as_of, parse_squads(_SORTNAME.sub(_sortname, section))


def candidates(con: duckdb.DuckDBPyConnection) -> list[str]:
    titles = [r[0] for r in con.execute("SELECT DISTINCT team_link FROM player_national WHERE team_link IS NOT NULL").fetchall()]
    titles += [f"{r[0]} national football team" for r in con.execute("SELECT DISTINCT team_name FROM tournament_squad").fetchall()]
    return sorted({t for t in titles if team_name(t)})


_COLUMNS = ("title", "name", "fifa_code", "logo_url", "nickname", "association", "confederation", "coach", "captain", "most_caps", "top_scorer", "home_stadium",
            "rank", "rank_date", "rank_high", "rank_high_date", "rank_low", "rank_low_date", "first_game", "biggest_win", "biggest_loss", "squad_date", "revid")


def import_national_teams(con: duckdb.DuckDBPyConnection, wp, *, only: list[str] | None = None, qids: Callable = club_qids,
                          log: Callable[[str], None] = print) -> int:
    """Lit (ou relit) les fiches. Chaque sélection lue remplace sa fiche précédente ; une page illisible laisse la fiche en place."""
    wanted = only or candidates(con)
    pages, aliases = {}, []
    for i in range(0, len(wanted), 40):
        for p in wp.get_pages(wanted[i:i + 40]):
            title = p.resolved_title or p.title
            if p.exists and p.wikitext and team_name(title) and re.search(r"\{\{\s*Infobox national (?:association )?football team", p.wikitext, re.I):
                pages[title] = p
                aliases.append((p.title, title))
    done = 0
    for title, page in sorted(pages.items()):
        badge = re.search(r"\|\s*Badge\s*=\s*(?:\[\[)?(?:File:|Image:)?([^|\n\]<{}]+\.(?:svg|png|jpe?g|gif))", page.wikitext, re.I)
        box = parse_infobox(wp.render(title).wikitext or "", badge[1].strip() if badge else None)
        if not box:
            log(f"  {title} : infobox illisible")
            continue
        squad_date, squad = parse_current_squad(page.wikitext)
        found = qids(wp, sorted({p["link"] for p in squad if p["link"]})) if squad else {}
        old = con.execute("SELECT logo_url FROM national_team WHERE title = ?", [title]).fetchone()
        row = {**box, "title": title, "name": team_name(title), "logo_url": (old and old[0]) or box.get("logo_url"), "squad_date": squad_date, "revid": page.revid}
        con.execute("BEGIN")
        try:
            for table in ("national_team", "national_team_record", "national_team_honour", "national_team_squad", "national_team_alias"):
                con.execute(f"DELETE FROM {table} WHERE title = ?", [title])
            con.execute(f"INSERT INTO national_team ({', '.join(_COLUMNS)}, retrieved_at) VALUES ({', '.join('?' * len(_COLUMNS))}, now())",
                        [row.get(c) for c in _COLUMNS])
            for seq, (competition, appearances, best) in enumerate(box["records"], 1):
                con.execute("INSERT INTO national_team_record VALUES (?, ?, ?, ?, ?)", [title, seq, competition, appearances, best])
            for seq, h in enumerate(parse_honours(page.wikitext), 1):
                con.execute("INSERT INTO national_team_honour VALUES (?, ?, ?, ?, ?)", [title, seq, h["competition"], h["place"], h["years"]])
            for seq, p in enumerate(squad, 1):
                con.execute("INSERT INTO national_team_squad VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            [title, seq, p["number"], p["position"], p["name"], p["link"], found.get(p["link"]), p["born"], p["caps"], p["goals"],
                             p["club"], p["club_link"], p["captain"]])
            for alias, target in set(aliases):
                if target == title:
                    con.execute("INSERT INTO national_team_alias VALUES (?, ?) ON CONFLICT DO NOTHING", [alias, title])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        done += 1
        if done % 25 == 0:
            log(f"  {done}/{len(pages)} sélections")
    log(f"sélections : {done} fiches lues sur {len(wanted)} titres demandés")
    return done
