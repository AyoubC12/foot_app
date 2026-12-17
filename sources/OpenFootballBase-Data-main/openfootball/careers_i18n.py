"""Carrière et sélections : l'infobox anglaise complétée par celles des pages fr, de, it, pt (es : totaux de sélection).

L'anglais reste la base (`careers.py`). Une autre langue ne retire jamais rien : elle ne remplace les matchs et les buts d'une ligne que par des
chiffres plus élevés et plausibles (une page compte toutes les compétitions, une autre le championnat seul : on garde le plus complet), et elle
comble les chiffres absents. Une ligne est reconnue d'une langue à l'autre par ses années (le nom d'un club change d'une langue à l'autre) ;
un joueur sans aucune carrière anglaise reçoit celle de la meilleure page étrangère.

La provenance est tenue ligne par ligne (`source_lang`, `source_title`, `source_revid`) : une ligne améliorée pointe vers la page qui a fourni ses chiffres.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Callable

import duckdb

from openfootball.countries import flag_code
from openfootball.parse.infobox import CareerSpell, NationalSpell, parse_years
from openfootball.enrich import _file_title, parse_imageinfo
from openfootball.parse.infobox import Profile
from openfootball.parse.infobox_i18n import LANGS, club_key, national_level, parse_player_infobox, parse_player_profile
from openfootball.sources.wikipedia import Page, WikipediaClient
from openfootball.stats import _club_links, _pages

CHUNK = 200
EVERYONE = ("fr", "es")          # les mieux renseignées après l'anglais, lues pour tous les joueurs
# Les autres langues ne sont lues que pour les joueurs du pays (drapeaux de nationalité) ou qui y ont joué (code pays du club ou du championnat).
SCOPED = {"pt": ({"pt", "br"}, "PRT"), "de": ({"de", "ch", "at"}, "DEU"), "it": ({"it"}, "ITA"), "nl": ({"nl", "sr"}, "NLD"), "tr": ({"tr"}, "TUR")}
GROWTH_SLACK = 15          # un tableau « toutes compétitions » dépasse rarement le double du championnat seul (+ une marge pour les petits nombres)
Counts = tuple[int | None, int | None]


@dataclass
class I18nReport:
    players: int = 0           # joueurs dont au moins une autre page a une infobox lisible
    improved: int = 0          # joueurs dont au moins une ligne a changé
    rows_career: int = 0       # lignes de carrière améliorées ou créées
    rows_national: int = 0     # lignes de sélection améliorées ou créées
    created: int = 0           # joueurs sans carrière qui en reçoivent une
    unmatched: int = 0         # lignes étrangères sans équivalent (jamais ajoutées à une carrière existante)
    by_lang: dict[str, int] = field(default_factory=dict)
    profiles: int = 0          # joueurs dont au moins un champ de profil (nom complet, lieu de naissance, taille, photo) était vide et est comblé
    photos: int = 0            # photos libres apportées à un joueur qui n'en avait pas


# ------------------------------------------------------------------------------------------------ règle de fusion
def better(old: Counts, new: Counts) -> Counts | None:
    """Les chiffres à garder si `new` apporte quelque chose sans rien retirer à `old`, sinon None."""
    (oa, og), (na, ng) = old, new
    if na is None or (ng is not None and ng > na):
        return None
    if oa is None:                                          # matchs absents : on comble, sans jamais baisser ni effacer des buts déjà publiés
        return None if og is not None and (ng is None or ng < og) else (na, ng)
    if na == oa and og is None and ng is not None:          # mêmes matchs, buts en plus
        return (na, ng)
    if oa < na <= 2 * oa + GROWTH_SLACK and (og is None or (ng is not None and ng >= og)):
        return (na, ng if ng is not None else og)
    return None


def _close(a: str, b: str) -> bool:
    ka, kb = club_key(a), club_key(b)
    return bool(ka and kb) and (ka in kb or kb in ka or difflib.SequenceMatcher(None, ka, kb).ratio() >= 0.7)


def _pair(base: list, other: list, key: Callable, tie: Callable) -> dict[int, object]:
    """{seq de base: ligne de other} : même clé, sans ambiguïté. `tie` départage plusieurs candidats (nom du club, année de début)."""
    pairs: dict[int, object] = {}
    taken: set[int] = set()
    for b in base:
        same = [x for x in base if key(x) == key(b)]
        cands = [o for o in other if o.seq not in taken and key(o) == key(b)]
        if len(cands) > 1 or len(same) > 1:
            cands = [o for o in cands if tie(b, o)]
            if len([x for x in same if any(tie(x, o) for o in cands)]) > 1:
                continue                                    # deux lignes de base pour les mêmes candidats : on ne devine pas
        if len(cands) == 1:
            pairs[b.seq] = cands[0]
            taken.add(cands[0].seq)
    return pairs


def _career_pairs(base: list[CareerSpell], other: list[CareerSpell]) -> dict[int, CareerSpell]:
    pairs = _pair([b for b in base if b.start_year], other, lambda s: (s.start_year, s.end_year, s.loan), lambda b, o: _close(b.club_name, o.club_name))
    left = [b for b in base if b.seq not in pairs and b.start_year]
    rest = [o for o in other if o not in pairs.values()]
    pairs |= _pair(left, rest, lambda s: (s.start_year, s.loan), lambda b, o: _close(b.club_name, o.club_name) and o.start_year == b.start_year)
    return pairs


def _start(years_raw: str) -> int | None:
    return parse_years(years_raw)[0]


def _national_pairs(base: list[NationalSpell], other: list[NationalSpell]) -> dict[int, NationalSpell]:
    return _pair(base, other, lambda s: national_level(s.team_name), lambda b, o: _start(b.years_raw) == _start(o.years_raw))


def _improve(base: dict[int, Counts], pairs: dict[int, object], lang: str, counts: Callable, out: dict[int, tuple[Counts, str]]) -> None:
    for seq, other in pairs.items():
        new = better(out[seq][0] if seq in out else base[seq], counts(other))
        if new is not None:
            out[seq] = (new, lang)


def merge_career(base: list[CareerSpell], foreign: dict[str, list[CareerSpell]]) -> tuple[dict[int, tuple[Counts, str]], int]:
    """({seq de la ligne de base: ((matchs, buts), langue)} des lignes améliorées, lignes étrangères sans équivalent)."""
    counts = {s.seq: (s.apps, s.goals) for s in base}
    out: dict[int, tuple[Counts, str]] = {}
    unmatched = 0
    for lang in LANGS:
        rows = foreign.get(lang) or []
        pairs = _career_pairs(base, rows)
        unmatched += len(rows) - len(pairs)
        _improve(counts, pairs, lang, lambda s: (s.apps, s.goals), out)
    return out, unmatched


def merge_national(base: list[NationalSpell], foreign: dict[str, list[NationalSpell]]) -> dict[int, tuple[Counts, str]]:
    counts = {s.seq: (s.caps, s.goals) for s in base}
    out: dict[int, tuple[Counts, str]] = {}
    for lang in LANGS:
        _improve(counts, _national_pairs(base, foreign.get(lang) or []), lang, lambda s: (s.caps, s.goals), out)
    return out


def best_table(foreign: dict[str, list]) -> str | None:
    """La langue dont la table a le plus de lignes chiffrées (à égalité, l'ordre de `LANGS`) ; None si aucune n'a de chiffres."""
    scored = [(sum(1 for r in rows if getattr(r, "apps", getattr(r, "caps", None)) is not None), -LANGS.index(lang), lang) for lang, rows in foreign.items() if rows]
    best = max(scored, default=None)
    return best[2] if best and best[0] else None


# ------------------------------------------------------------------------------------------------ base de données
def _db_career(con: duckdb.DuckDBPyConnection, ids: list[int]) -> dict[int, list[CareerSpell]]:
    out: dict[int, list[CareerSpell]] = {}
    for pid, *r in con.execute("SELECT player_id, seq, start_year, end_year, years_raw, club_name, club_link, loan, apps, goals FROM player_career "
                               "WHERE player_id IN (SELECT unnest(?)) ORDER BY player_id, seq", [ids]).fetchall():
        out.setdefault(pid, []).append(CareerSpell(*r))
    return out


def _db_national(con: duckdb.DuckDBPyConnection, ids: list[int]) -> dict[int, list[NationalSpell]]:
    out: dict[int, list[NationalSpell]] = {}
    for pid, *r in con.execute("SELECT player_id, seq, years_raw, team_name, team_link, caps, goals FROM player_national "
                               "WHERE player_id IN (SELECT unnest(?)) ORDER BY player_id, seq", [ids]).fetchall():
        out.setdefault(pid, []).append(NationalSpell(*r))
    return out


PROFILE_ORDER = ("fr", "es", "de", "it", "pt", "nl", "tr")          # la première langue qui donne la valeur la fournit


def fill_profile(con: duckdb.DuckDBPyConnection, pid: int, found: dict[str, Profile], free: dict[str, dict]) -> tuple[bool, bool]:
    """Comble les champs de profil VIDES de `pid` avec le premier profil étranger qui les donne (rien n'est jamais remplacé, sauf une photo non libre
    par une photo libre). `free` : {fichier: infos Wikimedia} des seuls fichiers libres. Rend (profil complété, photo apportée)."""
    ordered = [found[lang] for lang in PROFILE_ORDER if lang in found]
    def pick(attr: str):                                    # la valeur donnée par le plus de langues ; à égalité, la première dans l'ordre
        values = [v for pr in ordered if (v := getattr(pr, attr))]
        return max(values, key=lambda v: (values.count(v), -values.index(v)), default=None)
    photo = next((f for pr in ordered if (f := pr.image_file) and f in free), None)
    row = con.execute("SELECT full_name, birth_place, height_cm, image_file, image_free FROM player_profile WHERE player_id = ?", [pid]).fetchone()
    new = {"full_name": pick("full_name"), "birth_place": pick("birth_place"), "height_cm": pick("height_cm")}
    if row is None:
        if not any(new.values()) and not photo:
            return False, False
        con.execute("INSERT INTO player_profile (player_id) VALUES (?)", [pid])
        row = (None, None, None, None, None)
    sets = {k: v for (k, v), old in zip(new.items(), row[:3]) if v is not None and old is None}
    give_photo = photo is not None and (row[3] is None or row[4] is False)
    if give_photo:
        info = free[photo]
        sets |= {"image_file": photo, "image_url": info["url"], "image_page": info["page"], "image_license": info["license"],
                 "image_author": info["author"], "image_free": True, "image_caption": None}
    if sets:
        con.execute(f"UPDATE player_profile SET {', '.join(f'{k} = ?' for k in sets)} WHERE player_id = ?", [*sets.values(), pid])
    return bool(sets), give_photo


def free_images(wp: WikipediaClient, names: list[str]) -> dict[str, dict]:
    """{fichier: infos} des fichiers de `names` qui existent sur Wikipedia anglaise ou Wikimedia Commons sous licence libre (par lots de 50)."""
    out: dict[str, dict] = {}
    for i in range(0, len(names), 50):
        chunk = names[i:i + 50]
        data = wp._call({"action": "query", "titles": "|".join(_file_title(n) for n in chunk), "prop": "imageinfo", "iiurlwidth": 300,
                         "iiextmetadatafilter": "LicenseShortName|Artist|NonFree", "iiprop": "url|extmetadata", "redirects": 1})
        out |= {n: r for n, r in parse_imageinfo(data.get("query", {}), chunk).items() if r["free"]}
    return out


def import_careers_i18n(con: duckdb.DuckDBPyConnection, clients: dict[str, WikipediaClient], titles: dict[int, dict[str, str]], players: list[int], *,
                        images: WikipediaClient | None = None, log: Callable[[str], None] = print) -> I18nReport:
    """Lit les infobox des pages `titles` ({id joueur: {langue: titre}}) de `players` et complète `player_career` / `player_national`. Idempotent."""
    report = I18nReport()
    career_id = con.execute("SELECT coalesce(max(id), 0) + 1 FROM player_career").fetchone()[0]
    national_id = con.execute("SELECT coalesce(max(id), 0) + 1 FROM player_national").fetchone()[0]
    for i in range(0, len(players), CHUNK):
        chunk = players[i:i + CHUNK]
        wanted = {pid: {lang: t for lang, t in titles.get(pid, {}).items() if lang in clients} for pid in chunk}
        pages: dict[str, dict[str, Page]] = {}
        for lang, wp in clients.items():
            todo = sorted({w[lang] for w in wanted.values() if lang in w})
            if todo:
                pages[lang] = dict(zip(todo, _pages(wp, todo, log)))
        parsed: dict[int, dict[str, tuple[list[CareerSpell], list[NationalSpell]]]] = {}
        for pid, want in wanted.items():
            for lang, t in want.items():
                page = pages[lang][t]
                if page.exists and (tables := parse_player_infobox(page.wikitext or "", lang)) != ([], []):
                    parsed.setdefault(pid, {})[lang] = tables
        profiles = {pid: {lang: pr for lang, t in want.items() if pages[lang][t].exists and (pr := parse_player_profile(pages[lang][t].wikitext or "", lang))}
                    for pid, want in wanted.items()}
        photo_names = sorted({pr.image_file for found in profiles.values() for pr in found.values() if pr.image_file})
        free = free_images(images, photo_names) if images is not None and photo_names else {}
        have_career, have_national = _db_career(con, list(parsed)), _db_national(con, list(parsed))
        # joueurs sans carrière : les liens de club de la page choisie, résolus en une fois par langue
        base_lang = {pid: best_table({lang: t[0] for lang, t in tables.items()}) for pid, tables in parsed.items() if not have_career.get(pid)}
        for lang in clients:
            mine = [pid for pid, bl in base_lang.items() if bl == lang]
            flat = _club_links(con, clients[lang], lang, [r for pid in mine for r in parsed[pid][lang][0]]) if mine else []
            for pid in mine:
                n = len(parsed[pid][lang][0])
                parsed[pid][lang] = (flat[:n], parsed[pid][lang][1])
                flat = flat[n:]
        con.execute("BEGIN")
        try:
            for pid, tables in parsed.items():
                report.players += 1
                source = {lang: pages[lang][wanted[pid][lang]] for lang in tables}
                changed = False

                def provenance(lang: str) -> list:
                    page = source[lang]
                    return [lang, page.resolved_title or page.title, page.revid]
                base = have_career.get(pid) or []
                foreign_career = {lang: t[0] for lang, t in tables.items()}
                if not base and (bl := base_lang.get(pid)):
                    base = foreign_career.pop(bl)
                    report.created += 1
                    changed = True
                    done, _ = merge_career(base, foreign_career)
                    for s in base:
                        (apps, goals), lang = done.get(s.seq, ((s.apps, s.goals), bl))
                        con.execute("INSERT INTO player_career (id, player_id, seq, start_year, end_year, years_raw, club_name, club_link, loan, apps, goals,"
                                    " source_lang, source_title, source_revid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [career_id, pid, s.seq, s.start_year, s.end_year, s.years_raw, s.club_name, s.club_link, s.loan, apps, goals, *provenance(lang)])
                        career_id += 1
                        report.rows_career += 1
                else:
                    done, unmatched = merge_career(base, foreign_career)
                    report.unmatched += unmatched
                    for seq, ((apps, goals), lang) in done.items():
                        con.execute("UPDATE player_career SET apps = ?, goals = ?, source_lang = ?, source_title = ?, source_revid = ? WHERE player_id = ? AND seq = ?",
                                    [apps, goals, *provenance(lang), pid, seq])
                        report.rows_career += 1
                        report.by_lang[lang] = report.by_lang.get(lang, 0) + 1
                        changed = True
                nat = have_national.get(pid) or []
                foreign_nat = {lang: t[1] for lang, t in tables.items()}
                if not nat and (nl := best_table({l: rows for l, rows in foreign_nat.items() if l != "es"})):
                    rows = foreign_nat.pop(nl)
                    done = merge_national(rows, foreign_nat)          # la meilleure page sert de base, les autres langues la complètent comme une carrière anglaise
                    for s in rows:
                        (caps, goals), _ = done.get(s.seq, ((s.caps, s.goals), nl))
                        con.execute("INSERT INTO player_national (id, player_id, seq, years_raw, team_name, team_link, caps, goals) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                    [national_id, pid, s.seq, s.years_raw, s.team_name, s.team_link, caps, goals])
                        national_id += 1
                        report.rows_national += 1
                        changed = True
                else:
                    for seq, ((caps, goals), _) in merge_national(nat, foreign_nat).items():
                        con.execute("UPDATE player_national SET caps = ?, goals = ? WHERE player_id = ? AND seq = ?", [caps, goals, pid, seq])
                        report.rows_national += 1
                        changed = True
                report.improved += changed
            for pid, found in profiles.items():
                if found:
                    filled, photo = fill_profile(con, pid, found, free)
                    report.profiles += filled
                    report.photos += photo
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        log(f"  {min(i + CHUNK, len(players))}/{len(players)} joueurs : {report.improved} complétés, {report.created} carrières créées")
    return report


def player_langs(con: duckdb.DuckDBPyConnection, ids: list[int]) -> dict[int, set[str]]:
    """{id joueur: langues à lire} : fr et es pour tous ; pt (portugais, brésiliens, joueurs du Portugal), de (allemands, suisses, autrichiens, joueurs d'Allemagne),
    it (italiens, joueurs d'Italie) seulement pour ceux-là : ailleurs ces pages sont rares ou moins fournies."""
    langs = {pid: set(EVERYONE) for pid in ids}
    flags: dict[str, str | None] = {}
    seen: dict[int, set[str]] = {pid: set() for pid in ids}              # drapeaux de nationalité
    for pid, raw in con.execute("SELECT DISTINCT player_id, nationality_raw FROM player_club_season WHERE nationality_raw IS NOT NULL AND player_id IN (SELECT unnest(?))", [ids]).fetchall():
        if raw not in flags:
            flags[raw] = flag_code(raw)
        if flags[raw]:
            seen[pid].add(flags[raw])
    played: dict[int, set[str]] = {pid: set() for pid in ids}            # pays où le joueur a évolué
    for pid, code in con.execute("""SELECT c.player_id, k.country_code FROM player_career c JOIN club k ON k.wikipedia_title = c.club_link
                                    WHERE k.country_code IS NOT NULL AND c.player_id IN (SELECT unnest(?))
                                    UNION SELECT pcs.player_id, co.country_code FROM player_club_season pcs JOIN club_season cs ON cs.id = pcs.club_season_id
                                    JOIN competition co ON co.id = cs.competition_id WHERE co.country_code IS NOT NULL AND pcs.player_id IN (SELECT unnest(?))""", [ids, ids]).fetchall():
        played[pid].add(code)
    for lang, (nationalities, country) in SCOPED.items():
        for pid in ids:
            if seen[pid] & nationalities or country in played[pid]:
                langs[pid].add(lang)
    return langs


def scope_titles(con: duckdb.DuckDBPyConnection, titles: dict[int, dict[str, str]]) -> dict[int, dict[str, str]]:
    """`titles` réduits aux langues à lire pour chaque joueur (`player_langs`)."""
    langs = player_langs(con, list(titles))
    return {pid: {lang: t for lang, t in found.items() if lang in langs[pid]} for pid, found in titles.items()}


def select_players(con: duckdb.DuckDBPyConnection, *, active_only: bool = False, limit: int | None = None) -> list[int]:
    """Joueurs liés à Wikidata (la source des titres des autres langues) ; `active_only` : ceux qui ne sont pas retraités."""
    from openfootball.careers import _ACTIVE
    where = _ACTIVE if active_only else ""
    sql = f"SELECT p.id FROM player p WHERE p.id IN (SELECT player_id FROM player_wikidata) {where} ORDER BY p.id" + (f" LIMIT {int(limit)}" if limit else "")
    return [r[0] for r in con.execute(sql).fetchall()]
