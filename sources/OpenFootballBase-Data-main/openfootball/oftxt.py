"""Lecteur unique des fichiers Football.TXT d'OpenFootball (CC0) : championnats et coupes par pays, coupes d'Europe, openligadb.

Deux écritures d'un match, parfois dans le même dépôt :
  « 20:00  Arsenal FC  v Coventry City FC   3-0 (2-0)  @ Stade »     (équipes autour de « v »)
  « 15:00  Aston Villa   0-2 (0-1)  Wigan Athletic »                 (score au milieu)
et deux écritures des buteurs, entre parenthèses sous le match :
  « (Sarr 37', 40'(p); Hudson-Odoi 57') »                            (à gauche de « ; » l'équipe qui reçoit)
  « (0-1  Granit Xhaka 12' / 0-2  F. Wirtz 38' … ) »                 (score après chaque but : openligadb)
Une ligne non reconnue est ignorée ; `unread_lines` les compte, pour voir ce qui échappe au lecteur.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Callable

import duckdb

from openfootball.matches import (RAW, _MIN, Goal, Match, OpenFootballClient, WriteReport, _club_index, _kind, _tree, current_start_year, norm,
                                  resolve_teams, set_competition_name, write_matches)

_MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_DATE = re.compile(r"^\s*\[?(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*[ ,]+)?(?P<mon>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*[ /](?P<day>\d{1,2})(?:[ ,]+(?P<year>\d{4}))?\]?\s*$")
_TIME = re.compile(r"^(?P<t>\d{1,2}[:.]\d{2}|--:--)(?:\s+UTC[+-]?\d+(?::\d+)?)?\s+(?P<rest>\S.*)$")
_STATUS = re.compile(r"\s*\[(?P<s>[^\]]*)\]\s*$")
_VOID = re.compile(r"cancel|abandon|annull|void|postpon|suspend", re.I)      # le match n'a pas ce résultat : pas de score
_N = r"\d{1,2}-\d{1,2}"
_AET = r"(?:a\.e\.t\.?|aet)"
_SCORE = (rf"(?:{_N}\s*pen\.?(?:\s+{_N}(?:\s*{_AET})?)?|{_N}(?:\s*{_AET})?)(?:\s*\([^)]*\))?(?:,?\s*{_N}\s*pen\.?)?")
_VERSUS = re.compile(rf"^(?P<h>\S.*?)\s+(?:v|vs)\s+(?P<a>\S.*?)(?:\s{{2,}}(?P<s>{_SCORE}))?$")
_MIDDLE = re.compile(rf"^(?P<h>\S.*?)(?<![,:])\s+(?P<s>{_SCORE})\s+(?P<a>\S.*?)(?<!,)$")
_UNPLAYED = re.compile(r"^(?P<h>\S.*?)\s{2,}-\s{2,}(?P<a>\S.*)$")
_PAIRS = re.compile(r"(\d{1,2})-(\d{1,2})")
_STEP = re.compile(r"^(?P<score>\d{1,2}-\d{1,2})\s+(?P<name>.+?)(?:\s+(?P<min>\d+(?:\+\d+)?)')?(?:\s*\((?P<flag>og|p|pen)\))?$")


def _strip_country(name: str) -> str:
    return re.sub(r"\s+\([A-Z]{2,4}\)$", "", name.strip())


_INTL_GOAL = re.compile(rf"(?P<name>[^\d;()]+?)\s+(?P<mins>{_MIN}'(?:\((?:og|p|pen)\))?(?:,\s*{_MIN}'(?:\((?:og|p|pen)\))?)*)")


def _intl_goals(text: str, ft) -> list[Goal]:
    text = text.strip()
    parts = [p.strip() for p in (text[1:-1] if text.startswith("(") and text.endswith(")") else text).split(";")]
    sides = ["home", "away"] if len(parts) == 2 else ["away" if ft and ft[0] == 0 else "home"]
    out = []
    for side, part in zip(sides, parts):
        for g in _INTL_GOAL.finditer(part):
            for mm in re.finditer(rf"({_MIN})'(?:\((og|p|pen)\))?", g["mins"]):
                out.append(Goal(side, g["name"].strip(), mm.group(1), _kind(mm.group(2))))
    return out


def _result(raw: str | None) -> tuple:
    """(temps réglementaire, mi-temps, après prolongation, tirs au but) ; une mi-temps plus haute que le score final est abandonnée."""
    if not raw:
        return None, None, None, None
    pairs = lambda t: [(int(a), int(b)) for a, b in _PAIRS.findall(t)]
    s, pen = raw, None
    if m := re.search(rf"({_N})\s*pen\.?", s):
        pen = pairs(m[1])[0]
        s = (s[:m.start()] + " " + s[m.end():]).strip().strip(",")
    main, _, paren = s.partition("(")
    mp, pp = pairs(main), pairs(paren)
    et = None
    if re.search(_AET, main):
        et, ft, ht = (mp[0] if mp else None), (pp[0] if pp else None), (pp[1] if len(pp) > 1 else None)
    elif not mp and len(pp) > 2:                                    # « 3-2 pen (1-1, 1-1, 0-1) » : prolongation, temps réglementaire, mi-temps
        et, ft, ht = pp[0], pp[1], pp[2]
    elif not mp and pp:                                             # « 2-4 pen. (1-1, 0-1) » : temps réglementaire, mi-temps
        ft, ht = pp[0], pp[1] if len(pp) > 1 else None
    else:
        ft, ht = (mp[0] if mp else None), (pp[0] if pp else None)
    if ft and ht and (ht[0] > ft[0] or ht[1] > ft[1]):
        ht = None
    return ft, ht, et, pen


def parse_match_line(line: str) -> tuple[str | None, str, str, str | None, str | None] | None:
    """(heure, domicile, extérieur, score, stade) d'une ligne, ou None si ce n'est pas un match."""
    body = line.split(" #")[0].strip()
    if not body or body[0] in "#=▪(|<[":
        return None
    kick = None
    if m := _TIME.match(body):
        kick, body = None if m["t"] == "--:--" else m["t"].replace(".", ":").zfill(5), m["rest"]
    ground = None
    if " @ " in body:
        body, ground = body.split(" @ ", 1)
        ground = ground.strip() or None
    status = None
    while m := _STATUS.search(body):
        status, body = f"{status or ''} {m['s']}", body[:m.start()]
    body = body.rstrip()
    for pattern in (_VERSUS, _MIDDLE, _UNPLAYED):
        if m := pattern.match(body):
            score = m.groupdict().get("s")
            if status and _VOID.search(status) and not re.search("award|stood", status, re.I):      # « [awarded; abandoned at 1-0] » : le score attribué compte
                score = None
            return kick, _strip_country(m["h"]), _strip_country(m["a"]), score, ground
    return None


def _stepped_goals(items: list[str]) -> list[Goal]:
    """Buteurs écrits avec le score après chaque but : le côté est celui dont le total monte. « N.N. » fait avancer le score sans être enregistré."""
    out, last = [], (0, 0)
    for item in items:
        m = _STEP.match(item.strip())
        if not m:
            return []
        now = tuple(int(x) for x in m["score"].split("-"))
        side = "home" if now[0] > last[0] else "away" if now[1] > last[1] else None
        last = now
        if side and m["name"].strip() not in ("N.N.", "NN", "?"):
            out.append(Goal(side, m["name"].strip(), m["min"], _kind(m["flag"])))
    return out


def _goal_block(lines: list[str], start: int) -> tuple[list[str], int]:
    """Les lignes d'un bloc de buteurs ouvert par « ( » à `start` ; rend (morceaux, index de la dernière ligne)."""
    parts, depth, i = [], 0, start
    while i < len(lines):
        text = lines[i].strip()
        parts.append(text)
        depth += text.count("(") - text.count(")")
        if depth <= 0:
            break
        i += 1
    return parts, i


_ROUNDS = {"achtelfinale": "Round of 16", "sechzehntelfinale": "Round of 32", "viertelfinale": "Quarter-finals", "halbfinale": "Semi-finals", "finale": "Final"}


def _round_name(raw: str) -> str | None:
    """Les tours tels que la base les écrit : « Regular Season - 3 » et « 3. Spieltag » -> « Matchday 3 », « Apertura - 3 » -> « Apertura, Matchday 3 »."""
    name = re.sub(r"\s*\([^)]*\)\s*$", "", raw.strip())                  # « (datum TBC) »
    if m := re.fullmatch(r"(?:Regular Season - |Regular, Matchday )(\d+)|(\d+)\. Spieltag", name):
        return f"Matchday {m[1] or m[2]}"
    if m := re.fullmatch(r"(Group [A-Z0-9]+) - \d+|Gruppe ([A-Z0-9]+)", name):
        return m[1] or f"Group {m[2]}"
    if m := re.fullmatch(r"Group Stage - (\d+)", name):
        return f"Group, Matchday {m[1]}"
    if m := re.fullmatch(r"(.+?) - (\d+)", name):
        return f"{m[1]}, Matchday {m[2]}"
    if m := re.fullmatch(r"(\d+)(?:st|nd|rd|th) Round", name) or re.fullmatch(r"(\d+)\. Runde", name):
        return f"Round {m[1]}"
    if m := re.fullmatch(r"(\d+)\. Vorrunde", name):
        return f"Preliminary round {m[1]}"
    return _ROUNDS.get(name.lower(), name) or None


def parse_txt(text: str, start_year: int, ref: str, *, split: bool = False) -> list[Match]:
    """Les matchs d'un fichier ; une ligne sans heure reprend celle de la précédente. `split` : saison à cheval (« 2009-10 » : juillet-décembre = 2009), sinon année civile."""
    out: list[Match] = []
    rnd = group = day = kick = None
    year, month = start_year, 0
    dated = False                                        # une date du fichier porte son année
    match_line = -2                                      # un bloc de buteurs n'appartient qu'au match de la ligne précédente
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("▪") or re.match(r"^(Matchday|Round|Group|Playoffs?|Final|Semi|Quarter)\b", line):
            rnd = _round_name(stripped.lstrip("▪ "))
            group = rnd if rnd and rnd.lower().startswith("group") else None
        elif m := _DATE.match(line):
            mon = _MONTHS[m["mon"]]
            if m["year"]:
                year, dated = int(m["year"]), True
            elif split and not dated:                    # fichier qui écrit l'année quand elle change : elle vaut jusqu'à la suivante (juillet 2020 d'une saison prolongée)
                if not (mon in (7, 8) and month in (6, 7, 8) and year > start_year):      # juin puis juillet : la même fin de saison
                    year = start_year if mon >= 7 else start_year + 1
            elif year == start_year and (month >= 11 and mon <= 2 or split and month >= 7 and mon <= 5):      # le passage au nouvel an
                year += 1
            month = mon
            try:
                day = date(year, mon, int(m["day"]))
            except ValueError:
                day = None
        elif stripped.startswith("("):
            start = i
            parts, i = _goal_block(lines, i)
            inner = " ".join(parts)[1:-1].strip()
            if not out or start != match_line + 1:
                pass
            elif re.match(r"^\d{1,2}-\d{1,2}\s", inner):
                parts[0] = parts[0][1:]
                parts[-1] = parts[-1][:-1]
                out[-1].goals = _stepped_goals([p for p in parts if p])
            elif "'" in inner:
                out[-1].goals = _intl_goals(f"({inner})", out[-1].ft)
        elif line[:1] == " " or " v " in line:
            if found := parse_match_line(line):
                t, home, away, score, ground = found
                kick = t or kick
                ft, ht, et, pen = _result(score)
                out.append(Match(home, away, round=rnd, group=group, day=day, kickoff=kick, ft=ft, ht=ht, et=et, pen=pen, ground=ground, source_ref=ref))
                match_line = i
        i += 1
    return out


def unread_lines(text: str) -> list[str]:
    """Les lignes qui ressemblent à un match (score ou « v ») mais que `parse_match_line` ne lit pas : sert à l'audit."""
    out, depth = [], 0
    for line in text.splitlines():
        s = line.split("#")[0].strip()
        if depth > 0 or s.startswith("("):
            depth += s.count("(") - s.count(")")
            continue
        if re.search(rf"\s{_N}(?:\s|$)|\sv\s", f" {s} ") and not s.startswith(("=", "▪")) and not parse_match_line(line):
            out.append(line)
    return out


# --------------------------------------------------------------------------------------------------
# Quel fichier est quelle compétition. Clé commune (« de.1 », « fr.cup »…) -> notre code ; sans compétition chez nous : « OF:<clé> ».
# Laissés de côté : ligues régionales et provinciales (amateurs), pages rsssf (leurs propres droits), `attic`, effectifs et fiches par club, `-full` (lu par `import_full`),
# matchs de sélections (le dépôt `internationals` les a déjà).

CODES: dict[str, str] = {
    "en.1": "ENG-PL", "en.2": "ENG-CH", "en.fac": "ENG-FAC", "en.eflcup": "ENG-EFL",
    "de.1": "DEU-BL", "de.2": "DEU-B2", "de.cup": "DEU-DFB", "es.1": "ESP-LL", "es.2": "ESP-SD", "es.cup": "ESP-CDR",
    "it.1": "ITA-SA", "it.2": "ITA-SB", "it.cup": "ITA-CI", "fr.1": "FRA-L1", "fr.2": "FRA-L2", "fr.cup": "FRA-CDF",
    "nl.1": "NLD-ED", "nl.cup": "NLD-KNVB", "pt.1": "PRT-PL", "pt.cup": "PRT-TP", "tr.1": "TUR-SL", "tr.cup": "TUR-TC",
    "at.1": "AUT-L1", "be.1": "BEL-PL", "al.1": "ALB-L1", "ad.1": "AND-L1", "am.1": "ARM-L1", "az.1": "AZE-L1", "by.1": "BLR-L1",
    "ba.1": "BIH-L1", "bg.1": "BGR-L1", "hr.1": "HRV-L1", "cy.1": "CYP-L1", "cz.1": "CZE-L1", "dk.1": "DNK-L1", "ee.1": "EST-L1",
    "fi.1": "FIN-L1", "ge.1": "GEO-L1", "gi.1": "GIB-L1", "gr.1": "GRC-L1", "hu.1": "HUN-L1", "is.1": "ISL-L1", "ie.1": "IRL-L1",
    "kos.1": "XKS-L1", "lv.1": "LVA-L1", "lt.1": "LTU-L1", "lu.1": "LUX-L1", "mt.1": "MLT-L1", "md.1": "MDA-L1", "mk.1": "MKD-L1",
    "nir.1": "NIR-L1", "no.1": "NOR-L1", "pl.1": "POL-L1", "ro.1": "ROU-L1", "sco.1": "SCO-L1", "rs.1": "SRB-L1", "sk.1": "SVK-L1",
    "si.1": "SVN-L1", "se.1": "SWE-L1", "ch.1": "CHE-L1", "ru.1": "RUS-L1", "ua.1": "UKR-L1", "wal.1": "WAL-L1",
    "ar.1": "ARG-PD", "ar.cup": "ARG-CA", "br.1": "BRA-SA", "br.cup": "BRA-CB", "co.1": "COL-L1", "ec.1": "ECU-L1", "py.1": "PRY-L1",
    "cn.1": "CHN-L1", "jp.1": "JPN-L1", "mls": "USA-MLS", "mx.1": "MEX-L1", "za.1": "ZAF-L1", "eg.1": "EGY-L1", "au.1": "AUS-L1",
    "uefa.cl": "UEFA-CL", "uefa.el": "UEFA-EL", "uefa.conf": "UEFA-ECL", "copa.l": "CONMEBOL-CL", "copa.s": "OF:copa-sudamericana",
}
# Nom des fichiers des dépôts d'un seul pays -> clé commune
_NAMED: dict[str, dict[str, str]] = {
    "england": {"1-premierleague": "en.1", "2-championship": "en.2", "3-league1": "en.3", "4-league2": "en.4", "5-nationalleague": "en.5",
                "1-division1": "en.1", "2-division1": "en.2", "2-division2": "en.2", "3-division2": "en.3", "4-division3": "en.4",
                "1-footballleague": "en.2", "facup": "en.fac", "eflcup": "en.eflcup"},
    "deutschland": {"1-bundesliga": "de.1", "2-bundesliga2": "de.2", "3-liga3": "de.3", "cup": "de.cup"},
    "espana": {"1-liga": "es.1", "2-liga2": "es.2", "cup": "es.cup"},
    "italy": {"1-seriea": "it.1", "2-serieb": "it.2", "cup": "it.cup", "3-seriec_a": "it.3a", "3-seriec_b": "it.3b", "3-seriec_c": "it.3c"},
    "austria": {"1-bundesliga": "at.1", "2-liga1": "at.2", "2-liga2": "at.2", "cup": "at.cup"},
    "belgium": {"be1": "be.1", "becup": "be.cup"},
    "champions-league": {"cl": "uefa.cl", "el": "uefa.el", "conf": "uefa.conf", "clq": "uefa.cl.q", "elq": "uefa.el.q", "confq": "uefa.conf.q"},
}
REPOS = ("england", "deutschland", "espana", "italy", "austria", "belgium", "europe", "south-america", "champions-league", "world.more")
_EUROPE = re.compile(r"[a-z-]+/(?P<season>\d{4}(?:-\d{2})?)_(?P<cc>[a-z]+?)(?P<what>\d|cup)\.txt")


def target(repo: str, path: str) -> tuple[str, str, int, int] | None:
    """Fichier -> (clé, saison « 2009/10 » ou « 2021 », année de départ, rang de la source : le plus petit fait foi), ou None si on ne le lit pas."""
    rank = 0
    if repo == "europe" or (repo == "south-america" and not path.startswith("copa-")):
        if not (m := _EUROPE.fullmatch(path)):
            return None
        season, key = m["season"], f"{m['cc']}.{m['what']}"
    elif repo == "deutschland" and path.startswith("openliga/"):
        if not (m := re.fullmatch(r"openliga/(\d{4}-\d{2})_(de\.(?:\d|cup))\.txt", path)):
            return None
        season, key, rank = m[1], m[2], 1
    else:
        if not (m := re.fullmatch(r"(\d{4}(?:-\d{2})?)/([\w.-]+)\.txt", path)):
            return None
        season, stem = m[1], m[2]
        if repo == "world.more":
            key, rank = {"eng.1": "en.1", "eng.2": "en.2", "eng.3": "en.3", "eng.4": "en.4", "eng.fa.cup": "en.fac"}.get(stem, stem), 2
            if key in ("friendlies", "southamerica", "world", "uefa.nl"):
                return None
        elif not (key := _NAMED.get(repo, {}).get(stem)):
            return None
    return key, season.replace("-", "/"), int(season[:4]), rank


def code_of(key: str) -> str:
    base = key.removesuffix(".q")
    return CODES.get(base, f"OF:{base}")


# --------------------------------------------------------------------------------------------------
# Dépôts `champions-league` (C1), `club-worldcup`, `south-america` (coupes), `world` et `internationals` : le fichier fait foi, la saison est remplacée.

# Championnats du dépôt `world` qui existent chez nous : clé de fichier -> notre code. Les autres restent « OF:<clé> ».
WORLD_TO_OURS: dict[str, str] = {
    "au1": "AUS-L1", "cafcl": "CAF-CL", "cn1": "CHN-L1", "dz1": "DZA-L1", "eg1": "EGY-L1", "gh1": "GHA-L1", "il1": "ISR-L1", "jp1": "JPN-L1",
    "kz1": "KAZ-L1", "ma1": "MAR-L1", "mls": "USA-MLS", "mx1": "MEX-L1", "sa1": "SAU-PL", "sn1": "SEN-L1", "za1": "ZAF-L1", "ng1": "NGA-L1",
    "zw1": "ZWE-L1", "tz1": "TZA-L1", "ug1": "UGA-L1", "zm1": "ZMB-L1",
}


def _txt_target(repo: str, path: str) -> tuple[str, str, int] | None:
    """Fichier -> (code, saison, année de départ, lecteur) ; None si le fichier n'est pas un résultat à importer."""
    name = path.rsplit("/", 1)[-1]
    if repo == "club-worldcup" and (m := re.fullmatch(r"(\d{4})/clubworldcup\.txt", path)):
        return "FIFA-CWC", m[1], int(m[1])
    if repo == "champions-league" and (m := re.fullmatch(r"(\d{4})-(\d{2})/cl\.txt", path)) and int(m[1]) >= 2010:         # les saisons que football.json n'a pas (2020/21 à 2023/24, 2025/26)
        return "UEFA-CL", f"{m[1]}/{m[2]}", int(m[1])
    if repo == "south-america" and (m := re.fullmatch(r"copa-libertadores/(\d{4})_(copal|copas)\.txt", path)):
        return ("CONMEBOL-CL" if m[2] == "copal" else "OF:copa-sudamericana"), m[1], int(m[1])
    if repo == "world" and (m := re.fullmatch(r"(\d{4})(?:-(\d{2}))?_([\w.-]+)\.txt", name)) and path.count("/") >= 1 and "attic" not in path:
        return WORLD_TO_OURS.get(m[3], f"OF:{m[3]}"), (f"{m[1]}/{m[2]}" if m[2] else m[1]), int(m[1])
    if repo == "internationals" and (m := re.fullmatch(r"([a-z_]+)/(\d{4})(?:-(\d{2}))?_[\w.-]+\.txt", path)) and m[1] not in ("fifa_world_cup", "uefa_euro", "more"):
        return f"OF:{m[1]}", (f"{m[2]}/{m[3]}" if m[3] else m[2]), int(m[2])
    return None


def import_txt_repos(con: duckdb.DuckDBPyConnection, client: OpenFootballClient, *, repos: list[str] | None = None, fresh_from: int | None = None,
                     since: int = 0, already: set[str] = frozenset(), log_fn: Callable[[str], None] = print) -> dict[str, WriteReport]:
    """Coupe du monde des clubs, Copa Libertadores et Sudamericana, championnats de `world`, matchs de sélections de `internationals`. `since` : première saison lue (année de début)."""
    fresh_from = fresh_from if fresh_from is not None else date.today().year - 1
    done: dict[str, WriteReport] = {}
    for repo in repos or ["champions-league", "club-worldcup", "south-america", "world", "internationals"]:
        n = 0
        for path in _tree(client, repo):
            found = _txt_target(repo, path)
            if not found:
                continue
            code, label, year = found
            if year < since:
                continue
            if f"{code} {label}" in already:               # déjà lu dans une source plus complète pour cette saison (football.json) : on ne l'écrase pas
                if code == "UEFA-CL":                      # mais on y prend les scores qu'elle n'a pas (la finale 2024/25 n'y a pas le sien)
                    text = client.get(f"{RAW}/{repo}/master/{path}", fresh=year >= fresh_from)
                    filled = fill_matches(con, code, label, parse_txt(text, year, f"{repo}/{path}", split="/" in label))["score"] if text else 0
                    if filled:
                        log_fn(f"  {code} {label} : {filled} score(s) complété(s) depuis {repo}")
                continue
            text = client.get(f"{RAW}/{repo}/master/{path}", fresh=year >= fresh_from)
            matches = parse_txt(text, year, f"{repo}/{path}", split="/" in label) if text else []
            if matches:
                done[f"{code} {label}"] = write_matches(con, code, label, matches)
                set_competition_name(con, code, next((l for l in text.splitlines() if l.startswith("=")), None))
                n += len(matches)
        log_fn(f"  {repo} : {n} matchs")
    return done


# --------------------------------------------------------------------------------------------------
# Championnats et coupes par pays, coupes d'Europe : AJOUTER et COMPLÉTER, jamais écraser.
#   - une compétition-saison sans match (ou venue de ce même fichier) est écrite ;
#   - sinon, on ne fait que remplir ce qui manque (heure, stade, mi-temps, score, buteurs) sur le match reconnu sans ambiguïté ;
#   - une saison passée dont la source n'a pas les résultats n'est pas importée (un classement à moitié serait faux).

STALE_DAYS = 14                 # un match sans score plus vieux que cela n'a pas été mis à jour par la source
MAX_STALE = 0.05                # au-delà, la saison entière est écartée (championnats)
MIN_BALANCE = 0.6               # championnat terminé : l'équipe qui a le moins joué a au moins 60 % des matchs de celle qui a le plus joué
_QUALIFYING = {"Round 1": "First qualifying round", "Round 2": "Second qualifying round", "Round 3": "Third qualifying round", "Play-offs": "Qualifying play-offs"}
_CHILDREN = ("match_goal", "match_lineup", "match_card", "match_result_source")


def _is_cup(key: str) -> bool:
    return key.startswith("uefa.") or key.startswith("copa.") or "cup" in key or key == "en.fac"


def _over(label: str, today: date) -> bool:
    return int(label[:4]) < (current_start_year(today) if "/" in label else today.year)


def usable(matches: list[Match], text: str, key: str, label: str, today: date) -> list[Match] | None:
    """Les matchs à garder d'un fichier, ou None si la saison est trop incomplète. Les matchs périmés (passés, sans score) sont retirés."""
    limit = today - timedelta(days=STALE_DAYS)
    over = _over(label, today)
    stale = [m for m in matches if m.ft is None and m.pen is None and (over or (m.day is not None and m.day < limit))]
    kept = [m for m in matches if m not in stale]
    if not kept:
        return None
    title = next((l for l in text.splitlines() if l.startswith("=")), "")
    season = re.search(r"\b(\d{4})[/-]\d{2}", title)
    if "/" in label and season and season[1] != label[:4]:      # le fichier d'une autre saison rangé dans ce dossier (« 2021-22/be1 » = 2020/21)
        return None
    if not _is_cup(key):
        void = len(re.findall(r"\[(?:cancel|abandon|annull|void)", text, re.I))
        if len(stale) - void > MAX_STALE * len(matches):
            return None
        games: dict[str, int] = {}
        for m in kept:
            for team in (m.home, m.away):
                games[team] = games.get(team, 0) + 1
        if over and not void and min(games.values()) < MIN_BALANCE * max(games.values()):
            return None
    return kept


def _is_copy(con: duckdb.DuckDBPyConnection, code: str, label: str, matches: list[Match]) -> bool:
    """La majorité des matchs sont déjà (mêmes noms, même jour) ceux d'une autre compétition-saison : la source a recopié un fichier sous un autre nom."""
    others = set(con.execute("SELECT home_name, away_name, match_date FROM match WHERE match_date IN (SELECT unnest(?)) AND NOT (competition_code = ? AND season_label = ?)",
                             [list({m.day for m in matches if m.day}), code, label]).fetchall())
    return 2 * sum((m.home, m.away, m.day) in others for m in matches) > len(matches)


def _country_names(con: duckdb.DuckDBPyConnection, country: str | None) -> dict[str, int]:
    """Nom normalisé -> club, parmi les clubs à effectifs du pays (tous pays pour une compétition continentale) ; les noms portés par deux clubs sont écartés."""
    world = country in (None, "EUR", "SAM", "AFR", "ASI", "WLD")
    rows = con.execute(
        "SELECT DISTINCT cl.id, cl.name_en, cl.wikipedia_title, cl.name_local, cl.name_fr FROM club cl JOIN club_season cs ON cs.club_id = cl.id"
        " JOIN competition co ON co.id = cs.competition_id" + ("" if world else " WHERE co.country_code = ?"), [] if world else [country]).fetchall()
    seen: dict[str, set[int]] = {}
    for cid, *names in rows:
        for n in names:
            if n and norm(n):
                seen.setdefault(norm(n), set()).add(cid)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def _country_of(con: duckdb.DuckDBPyConnection, code: str, key: str) -> str | None:
    row = con.execute("SELECT country_code FROM competition WHERE code = ?", [code]).fetchone()
    if row:
        return row[0]
    prefix = key.split(".")[0]                      # « OF:en.3 » : le pays de « en.1 »
    row = con.execute("SELECT country_code FROM competition WHERE code = ?", [CODES.get(f"{prefix}.1")]).fetchone()
    return row[0] if row else "?"                   # pays inconnu : aucun club ne répondra


def link_exact(con: duckdb.DuckDBPyConnection, code: str, label: str, key: str) -> int:
    """Rattache les équipes restées sans club quand un seul club du pays porte exactement ce nom (jamais deux fois le même club dans la saison)."""
    names = _country_names(con, _country_of(con, code, key))
    where = "competition_code = ? AND season_label = ?"
    taken = {r[0] for r in con.execute(f"SELECT home_club_id FROM match WHERE {where} UNION SELECT away_club_id FROM match WHERE {where}", [code, label] * 2).fetchall()}
    free = [r[0] for r in con.execute(f"SELECT home_name FROM match WHERE {where} AND home_club_id IS NULL"
                                      f" UNION SELECT away_name FROM match WHERE {where} AND away_club_id IS NULL", [code, label] * 2).fetchall()]
    found = {t: names[norm(t)] for t in free if norm(t) in names}
    done = 0
    for team, cid in found.items():
        if cid in taken or list(found.values()).count(cid) > 1:
            continue
        for side in ("home", "away"):
            con.execute(f"UPDATE match SET {side}_club_id = ? WHERE {where} AND {side}_name = ? AND {side}_club_id IS NULL", [cid, code, label, team])
        done += 1
    return done


def fill_matches(con: duckdb.DuckDBPyConnection, code: str, label: str, matches: list[Match]) -> dict[str, int]:
    """Complète les matchs déjà là avec ceux d'une autre source. Un match est reconnu par ses deux équipes (club, sinon nom) et sa date à 3 jours près ; un seul candidat,
    sinon rien. Un désaccord sur le score : rien du tout n'est pris. Rien d'existant n'est modifié."""
    index = _club_index(con, code, label)
    resolved = resolve_teams(index, {t for m in matches for t in (m.home, m.away)}) if index else {}
    rows = con.execute(
        "SELECT m.id, home_club_id, away_club_id, home_name, away_name, match_date, ft_home, ft_away, et_home, et_away, ht_home, kickoff, ground,"
        " (SELECT count(*) FROM match_goal g WHERE g.match_id = m.id) FROM match m WHERE competition_code = ? AND season_label = ?", [code, label]).fetchall()
    by: dict[tuple, list[tuple]] = {}
    for r in rows:
        for key in {(r[1] or norm(r[3]), r[2] or norm(r[4])), (norm(r[3]), norm(r[4]))}:
            by.setdefault(key, []).append(r)
    done = {"score": 0, "ht": 0, "kickoff": 0, "ground": 0, "goals": 0, "conflict": 0}
    used: set[int] = set()
    for m in matches:
        found = by.get((resolved.get(m.home) or norm(m.home), resolved.get(m.away) or norm(m.away))) or by.get((norm(m.home), norm(m.away))) or []
        found = [r for r in found if m.day is None or r[5] is None or abs((r[5] - m.day).days) <= 3]
        if len(found) != 1 or found[0][0] in used:
            continue
        mid, _, _, _, _, day, fh, fa, eh, ea, ht, kickoff, ground, goals = found[0]
        used.add(mid)
        if m.ft and fh is not None and (fh, fa) != m.ft and (fh, fa) != m.et:
            done["conflict"] += 1
            continue
        sets: dict[str, object] = {}
        if m.ft and fh is None and (day is None or m.day is None or day == m.day):
            sets |= {"ft_home": m.ft[0], "ft_away": m.ft[1]}
            if m.et:
                sets |= {"et_home": m.et[0], "et_away": m.et[1]}
            if m.pen:
                sets |= {"pen_home": m.pen[0], "pen_away": m.pen[1]}
            fh, fa = m.ft
            done["score"] += 1
        if m.ht and ht is None and fh is not None and m.ht[0] <= fh and m.ht[1] <= fa:
            sets |= {"ht_home": m.ht[0], "ht_away": m.ht[1]}
            done["ht"] += 1
        if m.kickoff and not kickoff and day == m.day:
            sets["kickoff"] = m.kickoff
            done["kickoff"] += 1
        if m.ground and not ground:
            sets["ground"] = m.ground
            done["ground"] += 1
        if sets:
            con.execute(f"UPDATE match SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?", [*sets.values(), mid])
        total = (eh, ea) if eh is not None else m.et or (fh, fa)
        if m.goals and not goals and (sum(g.side == "home" for g in m.goals), sum(g.side == "away" for g in m.goals)) == total:     # liste complète seulement
            for seq, g in enumerate(m.goals, 1):
                con.execute("INSERT INTO match_goal (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, g.side, g.player, g.minute, g.kind])
            done["goals"] += 1
    return done


def _plan(client: OpenFootballClient, repos: tuple[str, ...]) -> dict[tuple[str, str], list[tuple]]:
    """(code, saison) -> fichiers, le plus sûr d'abord."""
    plan: dict[tuple[str, str], list[tuple]] = {}
    for repo in repos:
        for path in _tree(client, repo):
            if not (found := target(repo, path)):
                continue
            key, label, year, rank = found
            if repo == "champions-league" and key == "uefa.cl":      # déjà lu par `import_txt_repos`
                continue
            if repo == "world.more" and key == "mx.2":               # même championnat que `OF:mx2*` du dépôt `world`, sous un autre nom
                continue
            plan.setdefault((code_of(key), label), []).append((rank, repo, path, key, year))
    return {k: sorted(v) for k, v in plan.items()}


def import_domestic(con: duckdb.DuckDBPyConnection, client: OpenFootballClient, *, repos: tuple[str, ...] = REPOS, fresh_from: int | None = None,
                    since: int = 0, today: date | None = None, log_fn: Callable[[str], None] = print) -> dict[str, WriteReport]:
    """Championnats et coupes par pays, coupes d'Europe. Rend une entrée par compétition-saison vue (même seulement complétée) : `purge_unseen` s'en sert."""
    today = today or date.today()
    fresh_from = fresh_from if fresh_from is not None else current_start_year(today) - 1
    seen: dict[str, WriteReport] = {}
    totals = {"written": 0, "skipped": 0, "score": 0, "ht": 0, "kickoff": 0, "ground": 0, "goals": 0, "conflict": 0, "linked": 0}
    for (code, label), files in sorted(_plan(client, repos).items(), key=lambda kv: (kv[0][0].startswith("OF:"), kv[0])):      # nos compétitions d'abord : l'original avant sa copie
        read = []
        for rank, repo, path, key, year in files:
            if year < since:
                continue
            text = client.get(f"{RAW}/{repo}/master/{path}", fresh=year >= fresh_from)
            if not text:
                continue
            matches = parse_txt(text, year, f"{repo}/{path}", split="/" in label)
            for m in matches:
                if _is_cup(key) and m.round and (found := re.fullmatch(r"(\d+)\. Round", m.round)):
                    m.round = f"Round {found[1]}"
                if key.endswith(".q"):
                    m.round = _QUALIFYING.get(m.round or "", m.round)
            kept = usable(matches, text, key, label, today)
            if kept is None or _is_copy(con, code, label, kept):
                totals["skipped"] += 1
                continue
            read.append((key, f"{repo}/{path}", text, kept))
        main = [r for r in read if not r[0].endswith(".q")]
        quali = [r for r in read if r[0].endswith(".q")]
        if not read:
            if con.execute("SELECT 1 FROM match WHERE competition_code = ? AND season_label = ? LIMIT 1", [code, label]).fetchone():
                seen[f"{code} {label}"] = WriteReport()
            continue
        report = WriteReport()
        for i, (key, ref, text, matches) in enumerate(main):
            old = con.execute("SELECT count(*), count(ft_home), count(*) FILTER (WHERE source_ref <> ?) FROM match WHERE competition_code = ? AND season_label = ?"
                              " AND source_ref NOT LIKE 'champions-league/%q.txt'", [ref, code, label]).fetchone()
            if i == 0 and old[2] == 0 and len(matches) >= old[0] and sum(m.ft is not None for m in matches) >= old[1]:
                report = write_matches(con, code, label, matches)
                set_competition_name(con, code, next((l for l in text.splitlines() if l.startswith("=")), None))
                totals["written"] += report.matches
            else:
                for k, v in fill_matches(con, code, label, matches).items():
                    totals[k] += v
        for key, ref, text, matches in quali:
            ids = [r[0] for r in con.execute("SELECT id FROM match WHERE source_ref = ?", [ref]).fetchall()]
            for child in _CHILDREN:
                con.execute(f"DELETE FROM {child} WHERE match_id IN (SELECT unnest(?))", [ids])
            con.execute("DELETE FROM match WHERE id IN (SELECT unnest(?))", [ids])
            added = write_matches(con, code, label, matches, replace=False)
            totals["written"] += added.matches
            report.matches += added.matches
            report.played += added.played
        totals["linked"] += link_exact(con, code, label, read[0][0])
        seen[f"{code} {label}"] = report
    log_fn(f"  championnats et coupes OpenFootball : {totals['written']} matchs écrits ; complétés : {totals['score']} scores, {totals['ht']} mi-temps, "
           f"{totals['kickoff']} heures, {totals['ground']} stades, {totals['goals']} listes de buteurs ; {totals['linked']} équipes rattachées ; "
           f"{totals['conflict']} désaccords de score laissés tels quels ; {totals['skipped']} fichiers écartés (incomplets, mal rangés ou recopiés)")
    return seen
