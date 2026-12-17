"""Buteurs, cartons, affluence et arbitre des cinq grands championnats, lus dans les encadrés de match (« Football box ») des pages anglaises « saison du club ». Pour la Ligue 1 et la Serie A, où ces pages manquent souvent, les encadrés des pages
de saison françaises (« Feuille de match ») et italiennes (« Incontro di club ») comblent les matchs restés sans buteurs.

OpenFootball ne détaille que 2025/26 : les autres saisons (dont la saison en cours) n'ont ni buteurs ni cartons. Un encadré n'est repris que s'il désigne sans doute
possible un match que nous avons : mêmes clubs (domicile/extérieur), même score et, quand le match est daté, même date à un jour près (une coupe entre les mêmes clubs
est ainsi écartée). Les buteurs ne sont écrits que si leur nombre redonne le score des deux équipes. Un détail déjà présent n'est jamais remplacé. Pas de compositions :
les encadrés n'en donnent pas.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

import duckdb

from openfootball.parse.league import article_title
from openfootball.matches import Goal, _club_index, current_start_year, resolve_club, season_label

BIG_FIVE = ("ENG-PL", "ESP-LL", "ITA-SA", "DEU-BL", "FRA-L1")

# Clubs suivis hors des cinq grands (priorité du projet) : leurs pages anglaises « saison du club » sont lues aussi.
PRIORITY_CLUBS = {"PRT-PL": ("Sporting CP", "S.L. Benfica", "FC Porto"), "NLD-ED": ("AFC Ajax", "PSV Eindhoven", "Feyenoord"),
                  "BEL-PL": ("Club Brugge KV", "RSC Anderlecht"),
                  "TUR-SL": ("Galatasaray S.K. (football)", "Fenerbahçe S.K. (football)", "Beşiktaş J.K.", "Trabzonspor")}
_START = re.compile(r"\{\{\s*(?:#invoke:\s*[Ff]ootball ?box\s*\|\s*main|[Ff]ootball ?box(?: collapsible)?|[Ff]euille de match|[Ii]ncontro di club)\s*(?=[|\n<])")
_LINK = re.compile(r"\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")
_TOKEN = re.compile(r"\{\{\s*(goal|golden ?goal|silver ?goal|but|pengoal|owngoal|yel|sent ?off|yellow-red|red)\s*((?:\|[^{}]*)?)\}\}", re.I)
_MONTHS = {m: i for names in ("january february march april may june july august september october november december",
                              "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
                              "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre")
           for i, m in enumerate(names.split(), 1)}
# Pages de saison dans la langue du pays, pour les championnats où les pages anglaises manquent : (recherche, forme du titre).
LOCAL = {"FRA-L1": ('intitle:"Saison {y}-{n}" {club}', "^Saison {y}-{n} d"), "ITA-SA": ("{club} {y}-{n}", " {y}-{n}$")}


@dataclass
class Box:
    team1: tuple[str | None, str]                    # (page liée, nom affiché)
    team2: tuple[str | None, str]
    ft: tuple[int, int] | None
    day: date | None = None
    attendance: int | None = None
    referee: str | None = None
    goals: list[Goal] = field(default_factory=list)
    cards: list[tuple[str, str, str | None, str]] = field(default_factory=list)      # (côté, joueur, minute, yellow|red)


def _templates(text: str):
    """Corps de chaque encadré, accolades imbriquées comprises."""
    for m in _START.finditer(text):
        depth, i = 1, m.end()
        while depth and i < len(text):
            if text.startswith("{{", i):
                depth, i = depth + 1, i + 2
            elif text.startswith("}}", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
        if not depth:
            yield text[m.end():i - 2]


def _params(body: str) -> dict[str, str]:
    """Paramètres nommés, découpés aux seuls « | » de premier niveau (ceux des liens et des modèles imbriqués ne comptent pas)."""
    parts, depth, last = [], 0, 0
    for m in re.finditer(r"\{\{|\}\}|\[\[|\]\]|\|", body):
        if m[0] in ("{{", "[["):
            depth += 1
        elif m[0] in ("}}", "]]"):
            depth -= 1
        elif depth == 0:
            parts.append(body[last:m.start()])
            last = m.end()
    parts.append(body[last:])
    return {k.strip().lower(): v.strip() for k, v in (p.split("=", 1) for p in parts if "=" in p)}


def _clean(text: str) -> str:
    text = html.unescape(re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->", "", text, flags=re.S)).replace("\xa0", " ")      # « 0 &ndash; 3 »
    return re.sub(r"\{\{\s*(?:nowrap|nobr)\s*\|(.*?)\}\}(?!\})", r"\1", text, flags=re.I | re.S)


def _team(value: str) -> tuple[str | None, str]:
    value = re.sub(r"\{\{[^{}]*\}\}|'''?|\[\[(?:File|Image):[^\]]*\]\]", "", value).strip()
    if m := _LINK.search(value):
        return m[1].strip().replace("_", " ") or None, (m[2] or m[1]).strip()
    return None, value


def _day(value: str) -> date | None:
    if m := re.search(r"\{\{\s*(?:start date|dts)[^|{}]*\|\s*(\d{4})\s*\|\s*(\d{1,2})\s*\|\s*(\d{1,2})", value, re.I):
        parts = (int(m[1]), int(m[2]), int(m[3]))
    elif m := re.search(r"(\d{1,2})(?:er)?\s+([^\W\d]+),?\s+(\d{4})", value):
        parts = (int(m[3]), _MONTHS.get(m[2].lower(), 0), int(m[1]))
    elif m := re.search(r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", value):
        parts = (int(m[3]), _MONTHS.get(m[1].lower(), 0), int(m[2]))
    else:
        return None
    try:
        return date(*parts)
    except ValueError:
        return None


def _player(chunk: str) -> str | None:
    """Le nom qui précède les modèles : le titre de la page liée (« John McGinn » et non « McGinn »), sinon le texte."""
    if m := _LINK.search(chunk):
        title = re.sub(r"\s*\([^)]*\)$", "", m[1].split(":")[-1].replace("_", " ")).strip()
        return title[:1].upper() + title[1:] or (m[2] or "").strip() or None
    name = re.sub(r"\{\{[^{}]*\}\}|'''?|<[^>]*>|^[*:\s]+|\d+'.*$", "", chunk).strip(" ,;*")
    return name if len(name) > 1 and not name[0].isdigit() else None


def _events(value: str, side: str) -> tuple[list[Goal], list[tuple[str, str, str | None, str]]]:
    goals: list[Goal] = []
    cards: list[tuple[str, str, str | None, str]] = []
    for chunk in re.split(r"<br\s*/?>|\n\s*\*|^\s*\*|\{\{\s*(?:plainlist|ubl)\s*\|", value, flags=re.I):
        first = _TOKEN.search(chunk)
        # le nom précède les modèles ; les pages françaises et italiennes l'écrivent parfois après (« {{but|17}} [[Berkane]] »)
        if not first or not (name := _player(chunk[:first.start()]) or _player(_TOKEN.sub("", chunk))):
            continue
        for tok in _TOKEN.finditer(chunk):
            kind = tok[1].lower().replace(" ", "")
            args = [a.strip() for a in tok[2].split("|")[1:]]
            if kind in ("goal", "goldengoal", "silvergoal", "but", "pengoal", "owngoal"):
                for k in range(0, len(args), 2):                        # {{goal|minute|note|minute|note}}
                    minute, note = args[k].rstrip("'"), (args[k + 1].lower().strip("() ") if k + 1 < len(args) else "")
                    if not re.match(r"\d", minute):
                        continue
                    own = kind == "owngoal" or "o.g" in note or note.startswith(("og", "csc", "aut")) or "own" in note
                    pen = kind == "pengoal" or note.startswith(("pen", "pén", "p.", "rig")) or note == "p"
                    goals.append(Goal(side, name, minute, "own_goal" if own else "penalty" if pen else "goal"))
            else:
                minutes = [a.rstrip("'") for a in args if re.match(r"\d", a)]
                if kind == "sentoff":                                     # {{sent off|nombre de jaunes|minute}}
                    minutes = [a.rstrip("'") for a in args[1:] if re.match(r"\d", a)]
                cards.append((side, name, minutes[-1] if minutes else None, "yellow" if kind == "yel" else "red"))
    return goals, cards


def parse_boxes(wikitext: str) -> list[Box]:
    out: list[Box] = []
    for body in _templates(wikitext):
        p = _params(_clean(body))
        if "équipe 1" in p:
            p.update(team1=p["équipe 1"], team2=p.get("équipe 2", ""), goals1=p.get("buts 1", "") + "<br>" + p.get("cartons 1", ""),
                     goals2=p.get("buts 2", "") + "<br>" + p.get("cartons 2", ""))
        elif "squadra 1" in p:
            p.update(team1=p["squadra 1"], team2=p.get("squadra 2", ""), goals1=p.get("marcatori 1", ""), goals2=p.get("marcatori 2", ""),
                     score=f"{p.get('punteggio 1', '')}-{p.get('punteggio 2', '')}", date=f"{p.get('giornomese', '')} {p.get('anno', '')}",
                     attendance=re.sub(r"\{\{\s*formatnum:\s*(\d+)\s*\}\}", r"\1", p.get("spettatori", "")), referee=p.get("arbitro", ""))
        p["score"] = re.sub(r"\{\{\s*score ?link\s*\|[^|{}]*\|([^|{}]*)(?:\|[^{}]*)?\}\}", r"\1", p.get("score", ""), flags=re.I)
        score = re.search(r"(\d+)\s*[–—−-]\s*(\d+)", re.sub(r"\[https?://\S+|\{\{(?:red|gris|vert)\||\{\{[^{}]*\}\}", "", p.get("score", "")))
        box = Box(_team(p.get("team1", "")), _team(p.get("team2", "")), (int(score[1]), int(score[2])) if score else None, _day(p.get("date", "")))
        att = re.sub(r"[,.\s]", "", re.split(r"[<({\[]", p.get("attendance", ""))[0])
        box.attendance = int(att) if att.isdigit() and 0 < int(att) < 200000 else None
        box.referee = (_team(p.get("referee", ""))[1].split("(")[0].strip() or None)
        for side, key in (("home", "goals1"), ("away", "goals2")):
            goals, cards = _events(p.get(key, ""), side)
            box.goals += goals
            box.cards += cards
        out.append(box)
    return out


@dataclass
class BoxReport:
    matched: int = 0
    scorers: int = 0          # matchs qui reçoivent leurs buteurs
    cards: int = 0
    dated: int = 0
    incomplete: int = 0       # buteurs écartés : leur nombre ne fait pas le score


def apply_boxes(con: duckdb.DuckDBPyConnection, code: str, label: str, club_id: int, boxes: list[Box], report: BoxReport, *, strict: bool = False) -> None:
    """Complète les matchs de championnat du club `club_id` d'après les encadrés de sa page. `strict` (page trouvée par recherche) : le club doit y être reconnu."""
    index = _club_index(con, code, label)

    def club(team: tuple[str | None, str]) -> int | None:
        title, shown = team
        if title and (row := con.execute("SELECT id FROM club WHERE wikipedia_title = ?", [title]).fetchone()):
            return row[0]
        return resolve_club(index, shown) or (resolve_club(index, title) if title else None)

    members = set(index.values())
    for box in boxes:
        if box.ft is None:
            continue
        ids = (club(box.team1), club(box.team2))
        opp = [i for i, c in enumerate(ids) if c is not None and c != club_id and c in members]
        if len(opp) != 1 or (strict and club_id not in ids):
            continue
        home, away = (club_id, ids[1]) if opp[0] == 1 else (ids[0], club_id)
        rows = con.execute("SELECT id, match_date, ft_home, ft_away FROM match WHERE competition_code = ? AND season_label = ? AND home_club_id = ? AND away_club_id = ?",
                           [code, label, home, away]).fetchall()
        rows = [r for r in rows if (r[2], r[3]) == box.ft and (r[1] is None or (box.day is not None and abs((r[1] - box.day).days) <= 1))]
        if len(rows) != 1:
            continue
        mid, day, fh, fa = rows[0]
        report.matched += 1
        if day is None and box.day is not None and box.day.year - int(label[:4]) == (0 if box.day.month >= 7 else 1):
            con.execute("UPDATE match SET match_date = ? WHERE id = ?", [box.day, mid])
            report.dated += 1
        con.execute("UPDATE match SET attendance = coalesce(attendance, ?), referee = coalesce(referee, ?) WHERE id = ?", [box.attendance, box.referee, mid])
        if box.goals and not con.execute("SELECT 1 FROM match_goal WHERE match_id = ?", [mid]).fetchone():
            if (sum(g.side == "home" for g in box.goals), sum(g.side == "away" for g in box.goals)) == (fh, fa):
                for seq, g in enumerate(box.goals, 1):
                    con.execute("INSERT INTO match_goal (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, g.side, g.player, g.minute, g.kind])
                report.scorers += 1
            else:
                report.incomplete += 1
        if box.cards and not con.execute("SELECT 1 FROM match_card WHERE match_id = ?", [mid]).fetchone():
            for seq, (side, name, minute, kind) in enumerate(box.cards, 1):
                con.execute("INSERT INTO match_card (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, side, name, minute, kind])
            report.cards += 1


def _gap_clubs(con: duckdb.DuckDBPyConnection, code: str, label: str) -> list[tuple[int, str]]:
    """Clubs ayant au moins un match joué dont les buteurs manquent."""
    return con.execute("""SELECT DISTINCT c.id, c.wikipedia_title FROM match m JOIN club c ON c.id IN (m.home_club_id, m.away_club_id)
                          WHERE m.competition_code = ? AND m.season_label = ? AND m.ft_home + m.ft_away > 0 AND c.wikipedia_title IS NOT NULL
                            AND NOT EXISTS (SELECT 1 FROM match_goal g WHERE g.match_id = m.id) ORDER BY 2""", [code, label]).fetchall()


def import_local_boxes(con: duckdb.DuckDBPyConnection, local: dict, year: int, report: BoxReport) -> None:
    """Pages de saison françaises et italiennes (`local` : compétition -> client Wikipedia de sa langue). Bien des clubs n'en ont pas, mais leurs matchs sont dans
    celles de leurs adversaires : toutes les pages trouvées servent à tous les clubs qui ont encore des trous."""
    label = season_label(year)
    for code, wp in local.items():
        gaps = _gap_clubs(con, code, label)
        if not gaps:
            continue
        query, shape = LOCAL[code]
        clubs = con.execute("""SELECT DISTINCT c.wikipedia_title FROM match m JOIN club c ON c.id IN (m.home_club_id, m.away_club_id)
                               WHERE m.competition_code = ? AND m.season_label = ? AND c.wikipedia_title IS NOT NULL ORDER BY 1""", [code, label]).fetchall()
        titles = [h for (title,) in clubs for h in wp.search(query.format(y=year, n=year + 1, club=title))
                  if re.search(shape.format(y=year, n=year + 1), h) and "(" not in h]                  # « (féminines) » et autres équipes écartées
        boxes = [b for page in wp.get_pages(list(dict.fromkeys(titles))) if page.exists and page.wikitext for b in parse_boxes(page.wikitext)]
        for cid, _ in gaps:
            apply_boxes(con, code, label, cid, boxes, report, strict=True)


def import_club_boxes(con: duckdb.DuckDBPyConnection, wp, *, years: list[int] | None = None, local: dict | None = None, log_fn: Callable[[str], None] = print) -> dict[str, BoxReport]:
    """Pages « saison du club » des clubs des cinq grands championnats et des clubs prioritaires pour les saisons `years` (défaut : la saison en cours). À lancer APRÈS les imports de matchs."""
    out: dict[str, BoxReport] = {}
    for year in years or [current_start_year()]:
        label = season_label(year)
        clubs = con.execute(f"""SELECT DISTINCT m.competition_code, c.id, c.wikipedia_title, c.wikipedia_en_url FROM match m JOIN club c ON c.id IN (m.home_club_id, m.away_club_id)
                                WHERE m.season_label = ? AND c.wikipedia_title IS NOT NULL AND (m.competition_code IN ({', '.join('?' for _ in BIG_FIVE)})
                                      OR list_contains(?, m.competition_code || '|' || c.wikipedia_title))
                                ORDER BY 1, 3""", [label, *BIG_FIVE, [f"{code}|{t}" for code, titles in PRIORITY_CLUBS.items() for t in titles]]).fetchall()
        if not clubs:
            continue
        span = f"{year}–{str(year + 1)[2:]}"
        pages = wp.get_pages([f"{span} {article_title(title, url)} season" for _, _, title, url in clubs])
        # les anciennes saisons portent parfois encore l'ancien titre du club (« 2012–13 Celta de Vigo season ») : second essai pour les pages absentes
        again = [i for i, p in enumerate(pages) if not p.exists and clubs[i][2] != article_title(clubs[i][2], clubs[i][3])]
        pages = list(pages)
        for i, p in zip(again, wp.get_pages([f"{span} {clubs[i][2]} season" for i in again]) if again else []):
            pages[i] = p
        report = out[label] = BoxReport()
        con.execute("BEGIN")
        try:
            for (code, cid, _, _), page in zip(clubs, pages):
                if page.exists and page.wikitext:
                    apply_boxes(con, code, label, cid, parse_boxes(page.wikitext), report)
            import_local_boxes(con, local or {}, year, report)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        log_fn(f"  encadrés {label} : {report.matched} lectures de match, buteurs +{report.scorers}, cartons +{report.cards}, dates +{report.dated}, "
               f"{report.incomplete} listes de buteurs incomplètes écartées")
    return out
