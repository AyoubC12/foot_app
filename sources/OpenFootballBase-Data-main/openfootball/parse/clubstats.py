"""Matchs, buts et passes de chaque joueur dans le tableau de statistiques d'une page « saison du club », par type de compétition.

Trois écritures :
  - it : `{{Statistiche dei giocatori|Competizione1=…| {{Sortname|…}} {{Sommastat|matchs|buts|jaunes|rouges …}}}}` ;
  - en : `{{Efs start|compétition|…}}` puis `{{Efs player|…|name=[[Joueur]]|matchs|buts|…}}` ;
  - toutes : un tableau à deux niveaux d'en-têtes (la compétition au-dessus de « Apps | Goals | Assists », « PJ | G | A », « Matchs | Buts »…) ;
  - en, fr : un tableau par mesure (« Appearances », « Goalscorers », « Passeurs »…), la compétition en titre de colonne.

Rien n'est deviné : une compétition non reconnue, une ligne dont les colonnes ne retombent pas sur le total ou une valeur illisible sont laissées de côté.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

from openfootball.parse.squad import _name_and_link, clean, split_top_level
from openfootball.parse.stats import _TABLE, _grid, _text


@dataclass(frozen=True)
class SeasonStat:
    name: str
    link: str | None
    group: str                     # League, National cup, League cup, Continental, Other
    apps: int | None               # None : le tableau ne donne que des buts ou des passes
    goals: int | None
    assists: int | None = None


def _key(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


# Dans l'ordre : le plus précis d'abord (« supercopa » avant « copa », « champions league » avant « league »).
_GROUPS = (
    ("Total", r"^totale?s?$|^overall$|^season total$"),
    ("Other", r"super ?cup|super ?copa|supercoppa|supercoupe|supertaca|community shield|trophee des champions|^tdc$|club world|intercontinental|mundial de clubes|coupe du monde|mondiale|klub ?wm|play ?off|barrage"),
    ("Continental", r"champions|europa|conference|^uefa|^ucl$|^uel$|^uecl$|^ldc$|^c[134]$|libertadores|europe"),
    ("League cup", r"efl cup|league cup|carabao|coupe de la ligue|^cdl$|coppa di lega|copa de la liga"),
    ("National cup", r"fa cup|copa del rey|^copa$|^copa de|coppa italia|^coppa$|coupe de france|^cdf$|^coupe$|dfb|pokal|knvb|taca|^cup$|domestic cup|national cup"),
    ("League", r"premier league|la ?liga|^liga$|primera|serie a|bundesliga|ligue 1|^l1$|championnat|^league$|campeonato|campionato|primeira|eredivisie|super lig|pro league"),
)


def competition_group(label: str) -> str | None:
    k = _key(label)
    return next((group for group, pattern in _GROUPS if re.search(pattern, k)), None)


def _apps(value: str) -> int | None:
    """« 14 », « 14+3 », « 14 (3) » (titulaire + entrées en jeu) ; un tiret ou une cellule vide : aucune valeur."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*(?:\(\s*\+?\s*(\d{1,2})\s*\)|\+\s*(\d{1,2}))?\s*", value)
    return int(m[1]) + int(m[2] or m[3] or 0) if m else None


def _number(value: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,3})\s*", value)
    return int(m[1]) if m else None


def _templates(text: str, name: str):
    """(position, corps après le nom) de chaque modèle `name`, accolades imbriquées comprises."""
    for m in re.finditer(r"\{\{\s*" + name + r"\s*(?=[|}\n])", text, re.I):
        depth, i = 1, m.end()
        while depth and i < len(text):
            if text.startswith("{{", i):
                depth, i = depth + 1, i + 2
            elif text.startswith("}}", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
        if not depth:
            yield m.start(), text[m.end():i - 2]


def _args(body: str) -> tuple[list[str], dict[str, str]]:
    positional, named = [], {}
    for part in split_top_level(body)[1:]:
        key, eq, value = part.partition("=")
        if eq and re.fullmatch(r"\s*[\w ]+\s*", key):
            named[key.strip().lower()] = value.strip()
        else:
            positional.append(part.strip())
    return positional, named


def _person(raw: str) -> tuple[str | None, str | None]:
    """(nom, lien) : `{{Sortname|Prénom|Nom|page}}` ou le lien de la cellule."""
    for _, body in _templates(raw, "sortname"):
        pos, named = _args(body)
        if len(pos) < 2:
            break
        name = f"{pos[0]} {pos[1]}".strip()
        link = None if "nolink" in named else named.get("link") or (pos[2] if len(pos) > 2 and pos[2] else name)
        if re.match(r"\w\.\s", name) and (full := (pos[3] if len(pos) > 3 else link)):      # « V. Adžić » : le titre de la page donne le prénom
            name = re.sub(r"\s*\(.*\)$", "", full)
        return name, link
    return _name_and_link(raw, full=True)


def _italian(text: str) -> list[SeasonStat]:
    out: list[SeasonStat] = []
    for _, body in _templates(text, "Statistiche dei giocatori"):
        positional, named = _args(body)
        comps = []
        while (label := named.get(f"competizione{len(comps) + 1}")) is not None:
            comps.append(competition_group(_text(label)))
        for row in positional:
            stats = next((_args(b)[0] for _, b in _templates(row, "Sommastat")), None)
            name, link = _person(row)
            if not name or not stats or not comps or len(stats) != 4 * len(comps):
                continue
            for i, group in enumerate(comps):
                apps, goals = _number(stats[4 * i]), stats[4 * i + 1].strip()
                if group and group != "Total" and apps is not None:
                    out.append(SeasonStat(name, link, group, apps, None if goals.startswith(("-", "−")) else _number(goals)))      # négatif : buts encaissés par un gardien
    return out


def _efs(text: str) -> list[SeasonStat]:
    heads = [(at, [competition_group(_text(c)) for c in _args(body)[0] if c]) for at, body in _templates(text, "Efs start")]
    out: list[SeasonStat] = []
    for at, body in _templates(text, "Efs player"):
        comps = next((c for start, c in reversed(heads) if start < at), None)
        positional, named = _args(body)
        name, link = _person(named.get("name", ""))
        if not name or not comps or len(positional) != 2 * len(comps):
            continue
        for i, group in enumerate(comps):
            apps = _apps(positional[2 * i])
            if group and group != "Total" and apps is not None:
                out.append(SeasonStat(name, link, group, apps, _number(positional[2 * i + 1])))
    return out


_ABBR = re.compile(r"\{\{\s*(?:abbr|abreviaci[oó]n)\s*\|([^|}]*)", re.I)
_FILE = re.compile(r"\[\[\s*(?:File|Image|Archivo|Fichier):[^\]]*\]\]", re.I)
_COLUMNS = (
    ("apps", r"^(apps?|appearances|pld|mp|pj|partidos( jugados)?|matchs?( joues)?|mj|games|spiele|einsatze|presenze)$"),
    ("goals", r"^(goals?|gls?|g|goles|buts?|tore|reti)$"),
    ("assists", r"^(assists?|ast?|a|asistencias|passes( decisives| d)?|pd|vorlagen)$"),
)


def _label(raw: str) -> str:
    return m[1] if (m := _ABBR.search(raw)) else _text(_FILE.sub("", raw))


def _column(raw: str) -> str | None:
    return next((col for col, pattern in _COLUMNS if re.match(pattern, _key(_label(raw)))), None)


def _wikitables(text: str) -> list[SeasonStat]:
    out: list[SeasonStat] = []
    for tbl in _TABLE.findall(text):
        rows = _grid(tbl)
        for h in range(1, min(6, len(rows))):
            kinds = [_column(c.raw) for c in rows[h]]
            if "apps" in kinds and "goals" in kinds:
                break
        else:
            continue
        columns: dict[str, dict[str, list[int]]] = {}                   # groupe -> mesure -> colonnes (deux coupes d'un même groupe s'ajoutent)
        for i, kind in enumerate(kinds):
            if kind is None:
                continue
            group = next((g for r in range(h - 1, -1, -1) if i < len(rows[r]) and (g := competition_group(_label(rows[r][i].raw)))), None)
            if group:
                columns.setdefault(group, {}).setdefault(kind, []).append(i)
        total = columns.pop("Total", {}).get("apps")
        if not any("apps" in c for c in columns.values()):
            continue
        used = [i for c in columns.values() for cols in c.values() for i in cols]
        for cells in rows[h + 1:]:
            if len(cells) <= max(used):
                continue
            person = next(((n, link) for c in cells[:min(used)] for n, link in [_person(c.raw)] if link), None)
            if not person:
                continue
            read: dict[str, tuple[int, int | None, int | None]] = {}
            for group, col in columns.items():
                values = [_apps(_text(cells[i].raw)) for i in col.get("apps", [])]
                if all(v is None for v in values):
                    continue
                goals, assists = (sum(v or 0 for v in vs) if any(v is not None for v in vs) else None
                                  for vs in ([_number(_text(cells[i].raw)) for i in col.get(m, [])] for m in ("goals", "assists")))
                read[group] = (sum(v or 0 for v in values), goals, assists)
            if total and total[0] < len(cells) and (expected := _apps(_text(cells[total[0]].raw))) is not None:
                if sum(a for a, _, _ in read.values()) > expected:        # colonnes décalées : la somme dépasse le total de la ligne
                    continue
            out += [SeasonStat(person[0], person[1], group, a, g, s) for group, (a, g, s) in read.items()]
    return out


# Mesure d'un tableau à compétitions en colonnes, d'après son titre (légende ou titre de section).
_MEASURES = (("assists", r"assist|passeur|passes decisives|asistente|asistencia"), ("goals", r"goal ?scor|^goals|buteurs|goleador"),
             ("apps", r"^appearances?$|apariciones|^temps de jeu|matchs joues"))
_HEADING = re.compile(r"^(={2,})\s*(.*?)\s*\1\s*$", re.M)


def _by_measure(text: str) -> list[SeasonStat]:
    headings = [(m.start(), m[2]) for m in _HEADING.finditer(text)]
    found: dict[str, dict[tuple[str, str], tuple[str, str | None, int]]] = {}      # mesure -> (clé joueur, groupe) -> (nom, lien, valeur)
    for table in _TABLE.finditer(text):
        caption = re.search(r"^\|\+(.*)$", table[0], re.M)
        titles = [_text(caption[1])] if caption else []
        titles += [_text(next((t for at, t in reversed(headings) if at < table.start()), ""))]
        measure = next((m for title in titles for m, pattern in _MEASURES if re.search(pattern, _key(title))), None)
        if not measure:
            continue
        rows = _grid(table[0])
        for h in range(min(3, len(rows))):
            groups = [competition_group(_label(c.raw)) for c in rows[h]]
            if sum(g not in (None, "Total") for g in groups) >= 1 and "Total" in groups and not any(_column(c.raw) == "apps" for r in rows[h:h + 2] for c in r):
                break
        else:
            continue
        columns = [(i, g) for i, g in enumerate(groups) if g]
        first, total = min(i for i, _ in columns), next(i for i, g in columns if g == "Total")
        read = _apps if measure == "apps" else _number
        for cells in rows[h + 1:]:
            if len(cells) <= max(i for i, _ in columns):
                continue
            person = next(((n, link) for c in cells[:first] for n, link in [_person(c.raw)] if link), None)
            if not person:
                continue
            values: dict[str, int] = {}
            for i, group in columns:
                if group != "Total" and (v := read(_text(cells[i].raw))) is not None:
                    values[group] = values.get(group, 0) + v
            if (expected := read(_text(cells[total].raw))) is not None and sum(values.values()) > expected:
                continue
            for group in {g for _, g in columns if g != "Total"}:
                if group in values:
                    found.setdefault(measure, {})[(_key(person[1]), group)] = (*person, values[group])
    out = []
    for key in {k for rows in found.values() for k in rows}:
        name, link, _ = next(rows[key] for rows in found.values() if key in rows)
        apps, goals, assists = (found.get(m, {}).get(key, (None, None, None))[2] for m in ("apps", "goals", "assists"))
        # absent d'un tableau de buteurs qui couvre cette compétition : la page dit qu'il n'a pas marqué
        if goals is None and apps and any(g == key[1] for _, g in found.get("goals", {})):
            goals = 0
        out.append(SeasonStat(name, link, key[1], apps, goals, assists))
    return out


def parse_season_stats(wikitext: str) -> list[SeasonStat]:
    """Une ligne par (joueur, groupe de compétition) ; quand plusieurs tableaux la donnent, la plus complète (le plus de matchs) gagne, les passes s'ajoutent."""
    text = clean(wikitext)
    best: dict[tuple[str, str], SeasonStat] = {}
    for s in _italian(text) + _efs(text) + _wikitables(text) + _by_measure(text):
        key = (_key(s.link or s.name), s.group)
        old = best.get(key)
        if old is None:
            best[key] = s
        elif (s.apps or 0) > (old.apps or 0):
            best[key] = replace(s, goals=old.goals if s.goals is None else s.goals, assists=old.assists if s.assists is None else s.assists)
        elif s.apps in (None, old.apps):
            best[key] = replace(old, goals=s.goals if old.goals is None else old.goals, assists=s.assists if old.assists is None else old.assists)
    return [s for s in best.values() if s.apps != 0]
