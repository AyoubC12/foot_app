"""Retraits de points des championnats, lus sur les pages Wikipedia de saison (anglaise et locale).

Les scores ne disent rien d'une sanction : sans elle, le classement calculé est faux (Everton 2023/24 : 40 points et non 48). Quatre écritures :

  - en : `|adjust_points_EVE=-8` du tableau « sports table », dans la page ou dans son modèle « {saison} {championnat} table » ;
  - es : `|ajustar_puntos_19=-3` ;
  - fr : `{{Foot classement|rang|[[Club]]|pts|J|G|N|…}}`, où l'écart entre les points publiés et 3×G+N est la sanction ;
  - it : le tableau « Classifica » (colonnes Pt, V, N), même calcul.

La page anglaise fait foi ; la page locale la complète et tout désaccord est signalé. Seules les valeurs négatives sont reprises (une valeur positive est un report
de points d'une phase à l'autre, pas une sanction).
"""
from __future__ import annotations

import re
from typing import Callable

import duckdb

from openfootball.matches import _club_index, resolve_club, season_label
from openfootball.parse.squad import clean
from openfootball.parse.stats import _TABLE, _grid, _int
from openfootball.topscorers import _ABBR
from openfootball.wikiresults import _LINK, _NAME

# code -> nom de la page anglaise ; (langue, titre) de la page locale. {y} = année de début, {yy} = fin sur 2 chiffres, {Y} = fin sur 4 chiffres.
PAGES: dict[str, tuple[str, tuple[str, str] | None]] = {
    "ENG-PL": ("Premier League", None),
    "FRA-L1": ("Ligue 1", ("fr", "Championnat de France de football {y}-{Y}")),
    "ITA-SA": ("Serie A", ("it", "Serie A {y}-{Y}")),
    "ESP-LL": ("La Liga", ("es", "Primera División de España {y}-{yy}")),
    "DEU-BL": ("Bundesliga", None),                      # aucune sanction à recouper : le classement allemand est un modèle à part
    "PRT-PL": ("Primeira Liga", None),
    "NLD-ED": ("Eredivisie", None),
    "TUR-SL": ("Süper Lig", None),
}

_ADJUST = re.compile(r"\|\s*(?:adjust_points|ajustar_puntos)_([^\W_]+)\s*=\s*([-−–]\s*\d+)")
# le nom du club peut être suivi de modèles ({{Promu}}, {{Coupe de la Ligue}}) : ils sont sautés
_FR_ROW = re.compile(r"\{\{\s*Foot classement\s*\|\s*\d+\s*\|\s*(\[\[[^\]]*\]\](?:[^|{}]|\{\{[^{}]*\}\})*)\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)")
_CALCIO = re.compile(r"\{\{\s*Calcio ([^|}]+)")

Team = tuple[str, str]                                   # (titre de la page du club, nom affiché)


def parse_adjustments(wikitext: str) -> list[tuple[Team, int]]:
    """Format « sports table » (en, es) : les équipes viennent des `name_XXX`/`nombre_XXX` de la même page."""
    text = clean(wikitext)
    names: dict[str, Team] = {}
    for code, value in _NAME.findall(text):
        if code not in names and (m := _LINK.search(value)):
            names[code] = (m.group(1).strip(), (m.group(2) or m.group(1)).strip())
    return [(names[code], -int(re.sub(r"\D", "", v))) for code, v in _ADJUST.findall(text) if code in names and int(re.sub(r"\D", "", v))]


def parse_fr(wikitext: str) -> list[tuple[Team, int]]:
    """La page porte aussi des classements de mi-saison et domicile/extérieur : seules comptent les lignes qui ont le plus grand nombre de matchs joués
    (le classement général), la première pour chaque club."""
    rows = _FR_ROW.findall(clean(wikitext))
    full = max((int(r[2]) for r in rows), default=0)
    seen: set[str] = set()
    out = []
    for cell, pts, played, won, drawn in rows:
        if int(played) == full and (m := _LINK.search(cell)) and (title := m.group(1).strip()) not in seen:
            seen.add(title)
            if (adj := int(pts) - 3 * int(won) - int(drawn)) < 0:
                out.append(((title, (m.group(2) or title).strip()), adj))
    return out


def parse_it(wikitext: str) -> list[tuple[Team, int]]:
    for tbl in _TABLE.findall(clean(wikitext)):
        rows = _grid(tbl)
        for h in range(min(3, len(rows))):
            names = [(m.group(1) if (m := _ABBR.search(c.raw)) else c.text).lower().strip().rstrip(".") for c in rows[h]]
            if {"pt", "v", "n"} <= set(names):
                break
        else:
            continue
        if not {"g", "p"} <= set(names):
            continue
        pt, g, v, n, p = (names.index(k) for k in ("pt", "g", "v", "n", "p"))
        out = []
        for cells in rows[h + 1:]:
            if len(cells) <= max(pt, g, v, n, p):
                continue
            team = next((t for c in cells[:pt] if (t := _CALCIO.search(c.raw) or _LINK.search(c.raw))), None)
            pts, played, won, drawn, lost = (_int(cells[i].raw) for i in (pt, g, v, n, p))
            if team and None not in (pts, played, won, drawn, lost) and played == won + drawn + lost and (adj := pts - 3 * won - drawn) < 0:      # une ligne décalée ne tombe pas juste
                name = team.group(1).strip()
                out.append(((name, name), adj))
        return out                                       # le premier tableau avec ces colonnes est le classement final
    return []


_LOCAL = {"fr": parse_fr, "it": parse_it, "es": parse_adjustments}


def import_deductions(con: duckdb.DuckDBPyConnection, wps: dict, *, years: list[int], leagues: dict | None = None,
                      log: Callable[[str], None] = print) -> int:
    """Remplace les sanctions de chaque (championnat, saison de `years`) dont au moins une page a été lue. `wps` : {langue: WikipediaClient}. Rend le nombre de lignes."""
    total = 0
    for code, (en_name, local) in (leagues or PAGES).items():
        for year in years:
            label = season_label(year)
            if not con.execute("SELECT 1 FROM match WHERE competition_code = ? AND season_label = ? LIMIT 1", [code, label]).fetchone():
                continue
            span = f"{year}–{str(year + 1)[2:]}"
            sources = [("en", f"{span} {en_name}", parse_adjustments), ("en", f"Template:{span} {en_name} table", parse_adjustments)]
            if local and local[0] in wps:
                sources.append((local[0], local[1].format(y=year, yy=str(year + 1)[2:], Y=year + 1), _LOCAL[local[0]]))
            index = _club_index(con, code, label)
            found: dict[int, tuple[int, str, str]] = {}  # club -> (points, langue, titre) ; la première source lue gagne
            read = False
            for lang, title, parse in sources:
                (page,) = wps[lang].get_pages([title])
                if not page.exists or not page.wikitext:
                    continue
                read = True
                rows = parse(page.wikitext)
                titles = [t for (t, _), _ in rows]
                if lang == "en":
                    by_title = dict(con.execute("SELECT wikipedia_title, id FROM club WHERE wikipedia_title IN (SELECT unnest(?))", [titles]).fetchall())
                else:
                    by_title = dict(con.execute("""SELECT w.title, c.id FROM entity_wiki w JOIN club c ON c.wikidata_qid = w.qid
                                                   WHERE w.lang = ? AND w.title IN (SELECT unnest(?))""", [lang, titles]).fetchall())
                for (page_title, shown), points in rows:
                    club = by_title.get(page_title) or resolve_club(index, shown) or resolve_club(index, page_title)
                    if club is None:
                        log(f"  {code} {label} : club inconnu « {shown} » ({points} points, {lang})")
                    elif club not in found:
                        found[club] = (points, lang, title)
                        if lang != "en":
                            log(f"  {code} {label} : {shown} {points} points, présent seulement sur la page {lang}")
                    elif found[club][0] != points:
                        log(f"  {code} {label} : désaccord pour {shown} : {found[club][0]} gardé, {points} sur la page {lang}")
            if not read:
                continue
            con.execute("DELETE FROM points_adjustment WHERE competition_code = ? AND season_label = ?", [code, label])
            for club, (points, lang, title) in found.items():
                con.execute("INSERT INTO points_adjustment VALUES (?, ?, ?, ?, ?, ?)", [code, label, club, points, lang, title])
            total += len(found)
    log(f"deductions : {total} sanctions")
    return total
