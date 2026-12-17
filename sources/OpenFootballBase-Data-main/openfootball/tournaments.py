"""Histoire de la Coupe du monde et de l'Euro, lue sur les pages Wikipedia de chaque édition et de ses phases : scores, prolongations et tirs au but, buteurs,
cartons, compositions (titulaires, remplaçants, capitaine, minutes de remplacement), affluence, arbitre et stade.

OpenFootball n'a que l'Euro 2020 et 2024, et presque aucun buteur de Coupe du monde avant 2014. Un match déjà présent est complété (un détail présent n'est
jamais remplacé) ; un match absent est créé. Ces pages ne changent plus : elles sont lues dans le cache. L'import des matchs recréant ces compétitions à
chaque passage, ce complément est rejoué à sa suite.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

import duckdb

from openfootball.countries import flag_code
from openfootball.footballbox import Box, _clean, _params, _player, _templates, parse_boxes

WORLD_CUP_YEARS = (1930, 1934, 1938, 1950, 1954, 1958, 1962, 1966, 1970, 1974, 1978, 1982, 1986, 1990, 1994, 1998, 2002, 2006, 2010, 2014, 2018, 2022, 2026)
EURO_YEARS = tuple(range(1960, 2025, 4))
COMPETITIONS = (("OF:worldcup", "{y} FIFA World Cup", WORLD_CUP_YEARS), ("OF:euro", "UEFA Euro {y}", EURO_YEARS))
# Noms des équipes disparues, que le seul drapeau confondrait avec leur successeur.
_HISTORIC = {"FRG": "West Germany", "BRD": "West Germany", "GDR": "East Germany", "TCH": "Czechoslovakia", "CSK": "Czechoslovakia",
             "URS": "Soviet Union", "YUG": "Yugoslavia", "FRY": "Yugoslavia", "SCG": "Serbia and Montenegro",
             "KINGDOM OF YUGOSLAVIA": "Yugoslavia", "ZAI": "Zaire", "INH": "Dutch East Indies"}
_HEADING = re.compile(r"^(={2,4})[ \t]*(.*?)[ \t]*\1[ \t]*$", re.M)
_ROW = re.compile(r"^\|\s*(?:[A-Z]{1,3})?\s*\|\|\s*(?:'''\s*\d*\s*'''|\d*)\s*\|\|\s*(.+)$")
_ROUNDS = (("third place", "Match for third place"), ("third-place", "Match for third place"), ("quarter", "Quarter-finals"), ("semi", "Semi-finals"),
           ("round of 32", "Round of 32"), ("round of 16", "Round of 16"), ("final", "Final"))


@dataclass
class Game:
    box: Box
    home: str
    away: str
    aet: bool = False
    pens: tuple[int, int] | None = None
    ground: str | None = None
    group: str | None = None
    round: str | None = None
    section: str | None = None          # titre de niveau 2 au-dessus de l'encadré (tour d'une coupe)
    lineups: list[tuple[str, str, str, str | None, bool]] = field(default_factory=list)      # (côté, joueur, rôle, minute, capitaine)
    cards: list[tuple[str, str, str | None, str]] = field(default_factory=list)


def team_name(value: str) -> str | None:
    """« {{fb-rt|BRA}} », « {{fb|West Germany}} » ou « [[Brazil national football team|Brazil]] » -> nom anglais de la sélection."""
    code = re.search(r"\{\{\s*(?:#invoke:\s*flag\s*\|\s*)?(?:fb|fb-rt|fbw|fbu)\b[^|}]*\|\s*([^|}]+)", value, re.I)
    code = code or re.search(r"#invoke:\s*flagg\s*\|[^{}]*?avar=fb\w*\s*(?:\|[^|{}=]+=[^|{}]*)*\|\s*([^|{}=]+)", value, re.I)      # « {{#invoke:flagg|main|unpre|avar=fb|ARG}} »
    if code:
        raw = code[1].strip()
        return _HISTORIC.get(raw.upper(), raw)
    link = re.search(r"\[\[([^\]|]*?) (?:men's )?national (?:association )?football team(?:\|[^\]]*)?\]\]", value)
    return link[1].strip() if link else None


def lineup_tables(text: str) -> list[list[tuple]]:
    """Tableaux de composition qui suivent un encadré (le premier est celui de l'équipe à domicile) : (joueur, rôle, minute, capitaine, cartons)."""
    out = []
    for table in re.split(r"^\{\|", text, flags=re.M):
        rows, role = [], "start"
        for line in table.split("\n"):
            if "colspan" in line and re.search(r"substitut", line, re.I):
                role = "sub"
                continue
            if "colspan" in line and re.search(r"manager|head coach", line, re.I):
                break
            m = _ROW.match(line.strip())
            if not m:
                continue
            cells = m[1].split("||")
            name = _player(re.sub(r"\(\s*\[\[Captain[^)]*\)|\{\{[^{}]*\}\}", "", cells[0]))
            if not name:
                continue
            rest = "||".join(cells)
            sub = re.search(r"\{\{\s*sub(?:off|on)\s*\|\s*(\d+(?:\+\d+)?)", rest, re.I)
            if role == "sub" and not sub:                      # resté sur le banc : pas une apparition
                continue
            cards = [("yellow", c[1]) for c in re.finditer(r"\{\{\s*yel\s*(?:\|\s*(\d+(?:\+\d+)?))?[^{}]*\}\}", rest, re.I)]
            cards += [("red", c[1]) for c in re.finditer(r"\{\{\s*(?:sent ?off|red card|yellow-red|sentoff)\s*(?:\|[^|{}]*)*?(?:\|\s*(\d+(?:\+\d+)?))?\s*\}\}", rest, re.I)]
            captain = bool(re.search(r"Captain|\(\s*c\s*\)|\{\{\s*captain", cells[0], re.I))
            rows.append((name, role, sub[1] if sub else None, captain, cards))
        if len(rows) >= 7:                                      # un vrai tableau de composition, pas celui des officiels
            out.append(rows)
    return out


def parse_page(wikitext: str, title: str, *, team: Callable[[str], str | None] | None = None, headings: list | None = None) -> list[Game]:
    """`team` lit le nom d'une équipe (défaut : sélection) ; `headings` : (position, titre) des sections de niveau 2, pour nommer les tours."""
    team = team or team_name
    text = _clean(wikitext)
    heads = [(m.start(), len(m[1]), m[2]) for m in _HEADING.finditer(text)]
    group_of_page = re.search(r"\bGroup ([A-L]|\d+)$", title)
    starts: list[tuple[int, str]] = []
    cursor = 0
    for body in _templates(text):
        at = text.find(body, cursor)
        if at >= 0:
            starts.append((at, body))
            cursor = at + len(body)
    games = []
    for i, (at, body) in enumerate(starts):
        params = _params(body)
        parsed = parse_boxes("{{football box|" + body.split("|", 1)[-1] + "}}") if "|" in body else []
        home, away = team(params.get("team1", "")), team(params.get("team2", ""))
        if not parsed or not home or not away:
            continue
        game = Game(parsed[0], home, away)
        game.aet = params.get("aet", "").lower().startswith("y") or "a.e.t" in params.get("score", "")
        pens = re.search(r"(\d+)\s*[–—−-]\s*(\d+)", re.sub(r"\{\{[^{}]*\}\}", "", params.get("penaltyscore", "")))
        game.pens = (int(pens[1]), int(pens[2])) if pens else None
        ground = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", re.sub(r"\{\{[^{}]*\}\}|<[^>]*>", "", params.get("stadium", ""))).strip(" ,")
        game.ground = ground or None
        names = [head for pos, _, head in reversed(heads) if pos < at]
        group = next((g for g in names if re.fullmatch(r"Group (?:[A-L]|\d+)", g)), None)
        game.group = group or (f"Group {group_of_page[1]}" if group_of_page else None)
        if not game.group:
            game.round = next((name for head in names for key, name in _ROUNDS if key in head.lower()), "Final" if title.endswith(" final") else None)
        game.section = next((h for pos, h in reversed(headings or []) if pos < at), None)
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        for side, rows in zip(("home", "away"), lineup_tables(text[at + len(body):end])[:2]):
            for name, role, minute, captain, cards in rows:
                game.lineups.append((side, name, role, minute, captain))
                game.cards += [(side, name, m, kind) for kind, m in cards]
        games.append(game)
    return games


def edition_pages(wp, base: str) -> list:
    """La page de l'édition et celles de ses phases, citées ou transcluses depuis elle (qualifications, effectifs et statistiques exclus)."""
    main = wp.get_pages([base])[0]
    if not main.exists:
        return []
    bases = "|".join(re.escape(b) for b in dict.fromkeys((base, main.resolved_title or base)))      # « UEFA Euro 1960 » redirige vers « 1960 European Nations' Cup »
    part = f"(?:{bases})" + r" (?:Group (?:[A-L]|\d+)|knockout (?:stage|phase)|final tournament|round of (?:32|16)|quarter-finals|semi-finals|final|first round|second round|final round|play-offs?|third place (?:match|play-off))"
    match_page = r"[^\[\]|{}#]+ v [^\[\]|{}#]+ \(" + f"(?:{bases})" + r"[^)]*\)"
    cited = r"(?:\[\[|#lst[hx]?:|\{\{\s*[Mm]ain\s*\|)\s*(" + part + "|" + match_page + r")\s*(?=[\]|#}])"
    pages, seen = [main], {main.title, main.resolved_title}
    for page in pages:                                          # les phases citées par la page de l'édition, puis les pages de match que ces phases citent
        titles = [t for t in dict.fromkeys(m[1].strip() for m in re.finditer(cited, page.wikitext or "")) if t not in seen]
        seen.update(titles)
        pages += [p for p in wp.get_pages(titles) if p.exists] if titles else []
    return pages


def _richness(g: Game) -> int:
    return len(g.lineups) * 10 + len(g.box.goals) * 5 + len(g.cards) + bool(g.box.attendance) + bool(g.box.referee) + bool(g.ground) + bool(g.group or g.round)


def apply_edition(con: duckdb.DuckDBPyConnection, code: str, year: int, games: list[Game]) -> tuple[int, int]:
    """Complète ou crée les matchs d'une édition. Renvoie (matchs complétés, matchs créés)."""
    label = str(year)
    existing = con.execute("SELECT id, match_date, home_name, away_name FROM match WHERE competition_code = ? AND season_label = ?", [code, label]).fetchall()
    names = {flag_code(n): n for n, in con.execute("SELECT DISTINCT home_name FROM match WHERE competition_code LIKE 'OF:%' ORDER BY 1").fetchall() if flag_code(n)}

    def side_key(name: str) -> str:
        return flag_code(name) or name

    best: dict[tuple, Game] = {}
    for g in games:                                             # un match figure sur plusieurs pages : la plus riche, complétée par les autres
        day = g.box.day
        # avant 1980, les tours joués au printemps (quarts aller-retour) sont des qualifications : la phase finale se joue en juin ou juillet
        if day is None or g.box.ft is None or not 0 <= day.year - year <= 1 or (code == "OF:euro" and year < 1980 and day.month < 6):
            continue
        key = (day, frozenset((side_key(g.home), side_key(g.away))))
        old = best.get(key)
        if old is not None and _richness(g) <= _richness(old):
            g, old = old, g
        if old is not None:
            g.group, g.round, g.ground = g.group or old.group, g.round or old.round, g.ground or old.ground
        best[key] = g
    done = created = 0
    used: set[int] = set()
    next_id = con.execute("SELECT coalesce(max(id), 0) + 1 FROM match").fetchone()[0]
    for (day, teams), g in sorted(best.items(), key=lambda kv: kv[0][0]):
        found = [r for r in existing if r[0] not in used and r[1] is not None and abs((r[1] - day).days) <= 1 and frozenset((side_key(r[2]), side_key(r[3]))) == teams]
        fh, fa = g.box.ft
        if found:
            mid, _, home, _ = found[0]
            used.add(mid)
            flip = side_key(home) != side_key(g.home)
            done += 1
        else:
            mid, flip, next_id = next_id, False, next_id + 1
            shown = [t if t in _HISTORIC.values() else names.get(flag_code(t), t) for t in (g.home, g.away)]
            con.execute("""INSERT INTO match (id, competition_code, season_label, round, group_name, match_date, home_name, away_name, ft_home, ft_away, et_home, et_away,
                                              pen_home, pen_away, source_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [mid, code, label, "Matchday" if g.group else g.round, g.group, day, shown[0], shown[1], fh, fa,
                         fh if g.aet else None, fa if g.aet else None, *(g.pens or (None, None)), "wikipedia:tournament"])
            created += 1
        side = (lambda s: "away" if s == "home" else "home") if flip else (lambda s: s)
        con.execute("UPDATE match SET attendance = coalesce(attendance, ?), referee = coalesce(referee, ?), ground = coalesce(ground, ?) WHERE id = ?",
                    [g.box.attendance, g.box.referee, g.ground, mid])

        def empty(table: str) -> bool:
            return not con.execute(f"SELECT 1 FROM {table} WHERE match_id = ? LIMIT 1", [mid]).fetchone()

        goals = g.box.goals
        score = (fa, fh) if flip else (fh, fa)
        if goals and empty("match_goal") and (sum(side(x.side) == "home" for x in goals), sum(side(x.side) == "away" for x in goals)) == score:
            for seq, x in enumerate(goals, 1):
                con.execute("INSERT INTO match_goal (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, side(x.side), x.player, x.minute, x.kind])
        cards = g.cards or g.box.cards
        if cards and empty("match_card"):
            for seq, (s, player, minute, kind) in enumerate(cards, 1):
                con.execute("INSERT INTO match_card (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, side(s), player, minute, kind])
        if g.lineups and empty("match_lineup"):
            seqs: dict[str, int] = {}
            for s, player, role, minute, captain in g.lineups:
                seqs[side(s)] = seqs.get(side(s), 0) + 1
                con.execute("INSERT INTO match_lineup (match_id, side, seq, player_name, role, minute, captain) VALUES (?,?,?,?,?,?,?)",
                            [mid, side(s), seqs[side(s)], player, role, minute, captain])
    return done, created


def import_tournament_history(con: duckdb.DuckDBPyConnection, wp, *, log: Callable[[str], None] = print) -> tuple[int, int]:
    total = [0, 0]
    for code, title, years in COMPETITIONS:
        if not con.execute("SELECT 1 FROM match_competition WHERE code = ?", [code]).fetchone():
            con.execute("INSERT INTO match_competition (code, name) VALUES (?, ?)", [code, "World Cup" if code == "OF:worldcup" else "Euro"])
        for year in years:
            games = [g for p in edition_pages(wp, title.format(y=year)) for g in parse_page(p.wikitext or "", p.resolved_title or p.title)]
            if not games:
                continue
            con.execute("BEGIN")
            try:
                done, created = apply_edition(con, code, year, games)
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise
            total[0] += done
            total[1] += created
            log(f"  {code} {year} : {done} matchs complétés, {created} créés")
    return total[0], total[1]
