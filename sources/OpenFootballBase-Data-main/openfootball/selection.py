"""Équipe de France masculine A depuis 2000, lue sur la Wikipedia française : matchs (pages « Équipe de France de football en <année> » puis « Campagne … »),
buteurs, joueurs entrés en jeu et listes de rassemblement (versions datées du modèle « Effectif actuel »).

Rien n'est deviné :
- un match n'est retenu que si la France y figure : les A', les espoirs et les matchs non officiels contre une sélection de la FIFA sont écartés ;
- les joueurs d'un match viennent d'une feuille de match à onze titulaires, sinon de la colonne du tableau des temps de jeu (si ses titulaires ne sont pas onze, on garde qui a joué, pas qui a commencé) ;
- les buteurs français ne sont écrits que si leur nombre redonne le score ;
- une liste de rassemblement n'est gardée que si elle compte 18 à 32 joueurs et contient presque tous ceux entrés en jeu pendant ce rassemblement.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache
from importlib import resources
from typing import Callable

import duckdb

from openfootball.coaches import parse_coaches
from openfootball.countries import flag_code
from openfootball.footballbox import _clean, _day, _events, _params, _templates
from openfootball.sources.wikipedia import Page, WikipediaClient

TEAM = "FRA"
FIRST_YEAR = 2000
TEAM_QID = {"FRA": "Q47774"}      # l'équipe de France masculine sur Wikidata
SQUAD_TEMPLATE = "Modèle:Effectif actuel de l'équipe de France de football"
_LINK = re.compile(r"\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]")


@dataclass
class Player:
    title: str                    # titre de la page française (clé stable d'un joueur)
    name: str
    started: bool | None = True   # None : le tableau se trompe sur les remplaçants de ce match
    minute: str | None = None     # entrée en jeu (feuille de match) ou minutes jouées (tableau)
    captain: bool = False


@dataclass
class Match:
    day: date
    competition: str
    opponent: str
    opponent_flag: str | None
    at_home: bool                 # la France est écrite en premier
    goals_for: int
    goals_against: int
    pens_for: int | None
    pens_against: int | None
    stadium: str | None
    referee: str | None
    source: str
    goals: list[tuple[str, str, str | None, str]] = field(default_factory=list)      # (« for » | « against », joueur, minute, type)
    players: list[Player] = field(default_factory=list)
    players_source: str | None = None      # « sheet » (feuille de match) | « table » (temps de jeu)


def pages(today: date) -> list[str]:
    """Pages à lire, des plus anciennes aux plus récentes (à doublon égal, la dernière l'emporte)."""
    years = [f"Équipe de France de football en {y}" for y in range(FIRST_YEAR, 2024)]
    return years + [f"Campagne {y}-{y + 2} de l'équipe de France de football" for y in range(2022, today.year + 1, 2)]


def _title(link: str) -> str:
    t = link.replace("_", " ").strip()
    return t[:1].upper() + t[1:]


def _short(title: str) -> str:
    """Nom affiché : le titre sans sa précision entre parenthèses."""
    return re.sub(r"\s*\([^)]*\)$", "", title)


def _bare(name: str) -> str:
    """Nom comparable : sans précision entre parenthèses, accents ni ponctuation."""
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", _short(name)).encode("ascii", "ignore").decode().lower())


def _text(value: str) -> str:
    """Texte nu : liens remplacés par leur libellé, modèles et balises retirés."""
    value = _LINK.sub(lambda m: m[2] or m[1], value)
    value = re.sub(r"\{\{[^{}]*\}\}|'''?|\[https?://[^\]]*\]", "", value)
    return re.sub(r"(?:<br\s*/?>|<[^>]*>|\s)+", " ", value).strip(" ,")


def _is_france(team: str) -> bool:
    if re.search(r"espoirs|féminin|olympique|militaire|\bA'", team, re.I):
        return False
    return bool(re.search(r"\bFRA\b|[Éé]quipe de France", team))


@lru_cache(maxsize=1)
def _country_names() -> dict[str, str]:
    """{code de drapeau: nom français}."""
    return {c["flag"]: c["name_fr"] for c in json.loads(resources.files("openfootball").joinpath("data/countries.json").read_text(encoding="utf-8")) if c.get("name_fr")}


def _opponent(team: str) -> tuple[str, str | None]:
    """(nom français, code de drapeau) de l'adversaire."""
    code = re.search(r"\{\{\s*([A-Z]{3})(?:-d\b|\s*[|}]| (?:\w+ )?football\b)", team)
    link = re.search(r"\[\[[Éé]quipe (?:de la |de l'|de l’|des |du |de |d'|d’)([^\]|]+?) de football(?:\|([^\]]*))?\]\]", team)
    name = ((link[2] or link[1]) if link else _text(team)).strip()
    flag = (flag_code(code[1]) if code else None) or flag_code(name)
    return name or _country_names().get(flag, code[1] if code else ""), flag      # « {{TUR football}} » : le nom vient du code


def _score(value: str) -> tuple[int, int] | None:
    value = re.sub(r"\{\{\s*(?:vert|rouge|gris|orange|jaune|bleu|red|nowrap)\s*\||\{\{[^{}]*\}\}|\}\}|\[https?://\S+", "", value, flags=re.I)
    m = re.search(r"(\d+)\s*[–—−-]\s*(\d+)", value)
    return (int(m[1]), int(m[2])) if m else None


def lineup(value: str) -> list[Player]:
    """« [[Lloris]] {{cap}} - [[Pavard]] ([[Dubois]], {{73e}}), … » : liens hors parenthèses = titulaires, entre parenthèses = remplaçants entrés."""
    value = re.split(r"(?:Sélectionneur|Entraîneur|Remplaçants non utilisés|Non utilisés)", value)[0]
    out: list[Player] = []
    depth = 0
    for m in re.finditer(r"(\[\[[^\]]*\]\])|(\{\{[^{}]*\}\})|([()])|(?<!\d)(\d{1,3})\s*(?:'|e\b)|(\s[-–]\s)", value):
        link, template, paren, bare, line_break = m[1], m[2], m[3], m[4], m[5]
        if line_break:
            depth = 0                    # « - » sépare les lignes de l'équipe : une parenthèse oubliée ne déborde pas
        elif paren:
            depth = depth + 1 if paren == "(" else max(depth - 1, 0)
        elif link:
            lk = _LINK.match(link)
            if not lk or ":" in lk[1] or re.search(r"capitaine|carton|[Éé]quipe", lk[1], re.I):
                continue
            title = _title(lk[1])
            out.append(Player(title, _short(title), started=depth == 0))
        elif template and out:
            if re.match(r"\{\{\s*(?:cap\b|capitaine)", template, re.I):
                out[-1].captain = True
            elif (t := re.match(r"\{\{\s*(\d{1,3}(?:\+\d+)?)e\b", template)) and not out[-1].started:
                out[-1].minute = out[-1].minute or t[1]
        elif bare and out and not out[-1].started:
            out[-1].minute = out[-1].minute or bare
    return out


def parse_matches(wikitext: str, source: str) -> list[Match]:
    out: list[Match] = []
    for body in _templates(wikitext):
        p = _params(_clean(body))
        t1, t2 = p.get("équipe 1", ""), p.get("équipe 2", "")
        if _is_france(t1) == _is_france(t2) or "FIFA" in t1 + t2:      # autre match de la page, « France - France A' » ou sélection de la FIFA
            continue
        home = _is_france(t1)
        raw_day = re.sub(r"\{\{\s*date(?:-)?\s*\|\s*(\d{1,2}(?:er)?)\s*\|\s*([^\W\d]+)\s*\|\s*(\d{4})[^{}]*\}\}", r"\1 \2 \3", p.get("date", ""), flags=re.I)
        day = _day(raw_day)
        score = _score(p.get("score", ""))
        if day is None or score is None or day.year < FIRST_YEAR:
            continue
        pens = _score(p.get("score tab", ""))
        mine, theirs = ("1", "2") if home else ("2", "1")
        opponent, flag = _opponent(t2 if home else t1)
        gf, ga = score if home else score[::-1]
        pf, pa = (pens if home else pens[::-1]) if pens else (None, None)
        match = Match(day, _text(p.get("titre", "")), opponent, flag, home, gf, ga, pf, pa, _text(p.get("stade", "")) or None,
                      _text(re.sub(r"\{\{[^{}]*\}\}", "", p.get("arbitre", ""))).split("(")[0].strip() or None, source)
        # le titre de la page d'un buteur, quand il est lié : c'est la clé du joueur
        links = {_short(_title(m[1])): _title(m[1]) for m in _LINK.finditer(p.get(f"buts {mine}", ""))}
        for side, key in (("for", mine), ("against", theirs)):
            value = re.sub(r"\([^()]*\{\{\s*passe[^()]*\)", "", p.get(f"buts {key}", ""))      # les passeurs ne sont pas des buteurs
            goals, _ = _events(value, "home")
            match.goals += [(side, links.get(g.player, g.player) if side == "for" else g.player, g.minute, g.kind) for g in goals]
        if sum(1 for g in match.goals if g[0] == "for") != gf:
            match.goals = [g for g in match.goals if g[0] != "for"]
        players = lineup(p.get(f"effectif {mine}", ""))
        if sum(x.started for x in players) == 11:
            match.players, match.players_source = players, "sheet"
        out.append(match)
    return out


def _cells(row: str) -> list[str]:
    """Cellules d'une ligne de tableau (une par « | » de début de ligne ou « || »), les `colspan` répétés."""
    cells: list[str] = []
    row = re.sub(r"\{\{\s*subon\s*\}\}", " subon", row, flags=re.I)      # « 12 {{subon}} » : entré en cours de match
    row = re.sub(r"\[\[(?:Fichier|File|Image):[^\]]*\]\]", "", row, flags=re.I)      # pictogrammes (cartons, blessure)
    row = re.sub(r"\{\{[^{}]*\}\}|<span[^>]*>|</span>", "", _LINK.sub(lambda m: f"[[{m[1]}]]", row))
    for line in row.split("\n"):
        if not line.startswith("|") or line.startswith(("|}", "|+", "|-")):
            continue
        for cell in line[1:].split("||"):
            attrs, value = "", cell
            if "|" in cell and not cell.lstrip("' ").startswith("[["):
                attrs, value = cell.split("|", 1)
            span = re.search(r"colspan\s*=\s*\"?(\d+)", attrs)
            cells += [value.strip()] * (int(span[1]) if span else 1)
    return cells


def playing_time(wikitext: str, matches: int) -> list[list[Player]] | None:
    """Tableau « joueur × match » des temps de jeu : pour chaque match (dans l'ordre), les joueurs entrés. None si la page n'en a pas."""
    for head in re.finditer(r"^==+\s*(?:Les [Jj]oueurs(?: en A)?|Temps de jeu(?: des joueurs)?|Joueurs utilisés)\s*==+", wikitext, re.M):
        table = re.search(r"\{\|.*?\n\|\}", wikitext[head.end():], re.S)
        if not table:
            continue
        columns: list[list[Player]] = [[] for _ in range(matches)]
        for row in re.split(r"^\|-.*$", _clean(table[0]), flags=re.M):
            cells = _cells(row)
            if len(cells) < 2 or not (link := re.match(r"'*\s*\[\[([^\]|]+)", cells[0])) or ":" in link[1]:
                continue
            title = _title(link[1])
            for i, value in enumerate(cells[1:matches + 1]):
                m = re.fullmatch(r"\s*'*\s*(r)?\s*(\d{1,3})\s*'*\s*(subon)?\s*(?:\(\s*\)\s*)?(?:<.*)?", value, re.I)
                if m and 0 < int(m[2]) <= 125:
                    columns[i].append(Player(title, _short(title), started=not (m[1] or m[3]), minute=m[2]))
        return columns
    return None


def parse_callup(wikitext: str) -> list[dict]:
    """Joueurs d'une version du modèle « Effectif actuel » (`{{Feff sélection joueur|…}}`)."""
    out = []
    for m in re.finditer(r"\{\{\s*Feff sélection joueur\s*\|", wikitext, re.I):
        depth, i = 1, m.end()
        while depth and i < len(wikitext):
            if wikitext.startswith("{{", i):
                depth, i = depth + 1, i + 2
            elif wikitext.startswith("}}", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
        p = _params(_clean(wikitext[m.end():i - 2]))
        name = _text(f"{p.get('prénom', '')} {p.get('nom', '')}")
        if not name:
            continue
        link = _LINK.search(p.get("nom", ""))
        title = _title(link[1]) if link else _title(p["lien"]) if p.get("lien") else f"{name} ({p['dab']})" if p.get("dab") else name

        def number(key: str) -> int | None:
            found = re.match(r"\s*'*\s*(\d{1,3})", p.get(key, ""))
            return int(found[1]) if found else None

        out.append(dict(title=title, name=name, number=number("num"), position={"G": "GK", "D": "DF", "M": "MF", "A": "FW"}.get(p.get("pos", "")[:1].upper()),
                        caps=number("sél"), goals=number("but"), club=_text(p.get("club", "")) or None))
    return out


def gatherings(days: list[date]) -> list[list[date]]:
    """Matchs d'un même rassemblement : moins de dix jours entre deux."""
    out: list[list[date]] = []
    for d in sorted(days):
        if out and (d - out[-1][-1]).days < 10:
            out[-1].append(d)
        else:
            out.append([d])
    return out


def _revision(client: WikipediaClient, title: str, day: date) -> str | None:
    """Texte de la page telle qu'elle était à midi le `day`. En cache (une version passée ne change pas)."""
    key = f"revision:{day.isoformat()}:{title}"
    cached = client._cache_get(key)
    if cached is None:
        if client._offline:
            return None
        data = client._call({"action": "query", "titles": title, "prop": "revisions", "rvprop": "ids|content", "rvslots": "main",
                             "rvlimit": 1, "rvstart": f"{day.isoformat()}T12:00:00Z", "rvdir": "older"})
        revs = data["query"]["pages"][0].get("revisions") or []
        cached = Page(title=key, exists=bool(revs), revid=revs[0]["revid"] if revs else None, wikitext=revs[0]["slots"]["main"]["content"] if revs else None)
        client._cache_put(cached)
    return cached.wikitext


def _qids(client: WikipediaClient, titles: list[str]) -> dict[str, str]:
    """{titre français demandé: QID} (redirections suivies)."""
    out: dict[str, str] = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i:i + 50]
        data = client._call({"action": "query", "titles": "|".join(chunk), "prop": "pageprops", "ppprop": "wikibase_item", "redirects": 1})["query"]
        alias = {t: t for t in chunk}
        for key in ("normalized", "redirects"):
            for r in data.get(key, []):
                for asked, current in alias.items():
                    if current == r["from"]:
                        alias[asked] = r["to"]
        found = {p["title"]: p.get("pageprops", {}).get("wikibase_item") for p in data.get("pages", [])}
        out.update({asked: found[current] for asked, current in alias.items() if found.get(current)})
    return out


def collect(client: WikipediaClient, today: date, log: Callable[[str], None] = print) -> list[Match]:
    """Matchs de toutes les pages, un par date."""
    matches: dict[date, Match] = {}
    for page in client.get_pages(pages(today)):
        if not page.exists:
            continue
        title = page.resolved_title or page.title
        found = sorted((m for m in parse_matches(page.wikitext or "", title) if m.day <= today), key=lambda m: m.day)
        # tableau des temps de jeu : une colonne par match de la page, dans l'ordre
        table = playing_time(page.wikitext or "", len(found)) if found else None
        for m, players in zip(found, table or []):
            starters = sum(bool(x.started) for x in players)
            if not m.players and 11 <= len(players) <= 18 and 9 <= starters <= 13:
                if starters != 11:      # une marque « remplaçant » oubliée : on sait qui a joué, pas qui a commencé
                    players = [replace(x, started=None) for x in players]
                m.players, m.players_source = players, "table"
        for m in found:
            old = matches.get(m.day)
            if old is not None:
                if not m.players:
                    m.players, m.players_source = old.players, old.players_source
                if len(old.goals) > len(m.goals):
                    m.goals = old.goals
            matches[m.day] = m
        log(f"  {title} : {len(found)} matchs, {sum(bool(m.players) for m in found)} avec joueurs")
    return [matches[d] for d in sorted(matches)]


def import_selection(con: duckdb.DuckDBPyConnection, client: WikipediaClient, *, today: date | None = None, log: Callable[[str], None] = print) -> dict[str, int]:
    """Remplace les quatre tables `selection_*` de l'équipe de France. Ne touche à rien si bien moins de matchs sont lus qu'il n'y en avait (page vandalisée)."""
    today = today or date.today()
    matches = collect(client, today, log)
    before = con.execute("SELECT count(*) FROM selection_match WHERE team = ?", [TEAM]).fetchone()[0]
    if len(matches) < before * 0.95:
        raise RuntimeError(f"{len(matches)} matchs lus contre {before} en base : rien n'est écrit")

    callups: list[tuple[date, list[dict]]] = []
    for days in gatherings([m.day for m in matches]):
        squad = parse_callup(_revision(client, SQUAD_TEMPLATE, days[0]) or "")
        if not 18 <= len(squad) <= 32:
            continue
        played = {p.title for m in matches if m.day in days for p in m.players}
        names = {_bare(s["title"]) for s in squad} | {_bare(s["name"]) for s in squad}
        missing = [t for t in played if _bare(t) not in names]
        if len(missing) <= 3:
            callups.append((days[0], squad))
        else:
            log(f"  liste du {days[0]} écartée : {len(missing)} joueurs entrés en jeu en sont absents")

    titles = sorted({p.title for m in matches for p in m.players} | {s["title"] for _, sq in callups for s in sq}
                    | {g[1] for m in matches for g in m.goals if g[0] == "for"})
    qids = _qids(client, titles)

    con.execute("BEGIN")
    try:
        for t in ("selection_goal", "selection_appearance", "selection_callup", "selection_match"):
            con.execute(f"DELETE FROM {t} WHERE team = ?", [TEAM])
        for m in matches:
            con.execute("INSERT INTO selection_match VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [TEAM, m.day, m.competition, m.opponent, m.opponent_flag, m.at_home, m.goals_for, m.goals_against, m.pens_for, m.pens_against,
                         m.stadium, m.referee, m.players_source, m.source])
            for k, (side, name, minute, kind) in enumerate(m.goals, 1):
                qid = qids.get(name) if side == "for" and kind != "own_goal" else None
                con.execute("INSERT INTO selection_goal VALUES (?, ?, ?, ?, ?, ?, ?, ?)", [TEAM, m.day, k, side, _short(name), qid, minute, kind])
            seen: set[str] = set()
            for p in m.players:
                key = qids.get(p.title) or p.title
                if key not in seen:
                    seen.add(key)
                    con.execute("INSERT INTO selection_appearance VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                [TEAM, m.day, p.name, qids.get(p.title), p.title, p.started, p.minute, p.captain])
        for day, squad in callups:
            seen = set()
            for s in squad:
                key = qids.get(s["title"]) or s["title"]
                if key not in seen:
                    seen.add(key)
                    con.execute("INSERT INTO selection_callup VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                [TEAM, day, s["name"], qids.get(s["title"]), s["title"], s["number"], s["position"], s["caps"], s["goals"], s["club"]])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"matches": len(matches), "with_players": sum(bool(m.players) for m in matches), "callups": len(callups),
            "players": len(titles), "linked": len(qids)}


def import_selectors(con: duckdb.DuckDBPyConnection, wd, *, today: date | None = None, log: Callable[[str], None] = print) -> int:
    """Remplace `selection_coach` : les sélectionneurs (Wikidata P286, avec début et fin de mandat). Table inchangée si Wikidata ne répond rien.
    Le commentaire daté change la clé du cache des requêtes (qui n'expire jamais) : la liste est relue chaque jour."""
    today = today or date.today()
    found: dict[tuple[str, str, date], tuple[str, date | None]] = {}
    for team, qid in TEAM_QID.items():
        rows = wd.query(f"# {today.isoformat()}\nSELECT ?club ?coach ?coachLabel ?start ?end WHERE {{ VALUES ?club {{ wd:{qid} }} ?club p:P286 ?st . ?st ps:P286 ?coach . "
                        "OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end } "
                        'SERVICE wikibase:label { bd:serviceParam wikibase:language "fr,en". } }')
        found.update({(team, coach, start): v for (_, coach, start), v in parse_coaches(rows).items()})
    if not found:
        log("  sélectionneurs : aucun mandat reçu, table inchangée")
        return 0
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM selection_coach")
        con.executemany("INSERT INTO selection_coach VALUES (?, ?, ?, ?, ?)",
                        [(t, c, name, start, end) for (t, c, start), (name, end) in sorted(found.items(), key=lambda kv: (kv[0][0], kv[0][2]))])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return len(found)
