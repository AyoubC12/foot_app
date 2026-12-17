"""Statistiques de carrière : choix des joueurs, lecture du tableau de leurs pages Wikipedia, écriture en base.

La page anglaise sert de base ; les pages italienne, espagnole et française la complètent, saison par saison (voir `merge_tables`).
Seule la section des statistiques est gardée en cache.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import time
import unicodedata
from typing import Callable

import duckdb

from openfootball.parse.stats import HEADINGS, ClubStat, _section, parse_club_stats, parse_national_stats
from openfootball.sources.wikidata import WikidataClient, club_qids
from openfootball.sources.wikipedia import Page, WikipediaClient

COUNTRIES = ("FRA", "ENG", "ITA", "ESP", "NLD", "PRT", "DEU")
OTHER_LANGS = ("it", "es", "fr")            # allemand et portugais : presque jamais de tableau détaillé (0 sur 94 et 2 sur 16 pages testées)
PRIORITY = ("FRA", "ENG", "ITA", "ESP", "DEU", "PRT", "NLD", "BEL", "TUR")
# titre anglais : celui de l'effectif, à défaut la page déjà lue (le lien Wikidata la complète dans `other_titles`)
_EN_TITLE = ("COALESCE(CASE WHEN p.link_lang = 'en' THEN p.link_title END, "
             "(SELECT e.source_title FROM player_stat_source e WHERE e.player_id = p.id AND e.lang = 'en'))")
_READABLE = "((p.link_lang = 'en' AND p.link_title IS NOT NULL) OR p.id IN (SELECT player_id FROM player_wikidata))"
_CLUB_TEMPLATE = re.compile(r"\{\{\s*Calcio [^{}]*\}\}")


class StatsClient(WikipediaClient):
    """Client dont les pages en cache ne contiennent que la section des statistiques (vide si la page n'en a pas)."""

    def __init__(self, *args, lang: str = "en", **kwargs) -> None:
        super().__init__(*args, lang=lang, **kwargs)
        self.lang = lang
        self._expanded: dict[str, str] = {}

    def _fetch_batch(self, titles: list[str]) -> list[Page]:
        out = []
        for p in super()._fetch_batch(titles):
            if p.exists:
                sec = _section(p.wikitext or "", self.lang)
                p = dataclasses.replace(p, wikitext=f"=={HEADINGS[self.lang][0]}==\n{sec}" if sec.strip() else "")
            out.append(p)
        return self._expand_clubs(out) if self.lang == "it" else out

    def _expand_clubs(self, pages: list[Page]) -> list[Page]:
        """Les pages italiennes nomment les clubs par modèle (`{{Calcio Genoa|N}}`) : on le remplace par le lien qu'il produit."""
        todo = sorted({m for p in pages for m in _CLUB_TEMPLATE.findall(p.wikitext or "")} - self._expanded.keys())
        for i in range(0, len(todo), 30):
            chunk = todo[i:i + 30]
            data = self._call({"action": "expandtemplates", "prop": "wikitext", "text": "\n@@@\n".join(chunk)})
            parts = data["expandtemplates"]["wikitext"].split("\n@@@\n")
            if len(parts) == len(chunk):
                self._expanded.update({t: re.sub(r"\[\[(?:File|Image):[^\]]*\]\]|<[^>]+>|&nbsp;", "", x) for t, x in zip(chunk, parts)})
        return [dataclasses.replace(p, wikitext=_CLUB_TEMPLATE.sub(lambda m: self._expanded.get(m.group(0), m.group(0)), p.wikitext)) if p.wikitext else p
                for p in pages]


_RESERVE = re.compile(r"^jong |next gen|\b(ii|b|2|u-?\d{2}|reserves?|primavera|castilla)\b", re.I)
_NOISE = re.compile(r"\(loan\)|\b(a?fc|cf|sc|ac|as|cd|ud|sv|club|calcio|futbol|football)\b|[^a-z0-9]")


def _club_key(row: ClubStat, qids: dict[str, str]) -> tuple[bool, str]:
    """(équipe réserve ?, QID du club ou nom réduit) : de quoi reconnaître le même club d'une langue à l'autre."""
    name = unicodedata.normalize("NFKD", row.club).encode("ascii", "ignore").decode().lower()
    reserve = bool(_RESERVE.search(name.replace("(loan)", "").strip()))
    return reserve, qids.get(row.club_link or "") or _NOISE.sub("", name)


def _years(season: str) -> set[int]:
    first = int(season[:4])
    return {first} if len(season) == 4 else {first, first + 1}


def _apps(rows: list[ClubStat]) -> int:
    return sum(r.apps or 0 for r in rows)


def _league(rows: list[ClubStat]) -> int:
    return sum(r.apps or 0 for r in rows if r.group == "League")


def _mark(rows: list[ClubStat]) -> tuple:
    """Matchs et buts de championnat d'un bloc : la même paire la même saison désigne les mêmes matchs."""
    return tuple((r.apps, r.goals) for r in rows if r.group == "League" and r.apps)


def _clean(rows: list[ClubStat]) -> bool:
    """Un bloc sûr : un seul club, une ligne par compétition. Sinon la page se répète, se trompe de saison, ou confond un club et sa réserve."""
    return len({r.club for r in rows}) == 1 and len({r.group for r in rows}) == len(rows)


_SAME_GROUP = {"Europe": "Continental", "Cup": "National cup"}


def _by_group(rows: list[ClubStat]) -> dict[str, tuple[int, int | None, str | None, int | None]]:
    """{compétition: (matchs, buts, division, passes décisives)} d'un bloc."""
    return {_SAME_GROUP.get(r.group, r.group): (r.apps or 0, r.goals, r.division, r.assists) for r in rows}


def _covers(theirs: list[ClubStat], ours: list[ClubStat]) -> bool:
    """Vrai si remplacer `ours` par `theirs` ne retire rien : chaque compétition y est, avec au moins autant de matchs et de buts."""
    new = _by_group(theirs)
    return all((t := new.get(g)) is not None and t[0] >= apps and (goals is None or (t[1] is not None and t[1] >= goals))
               for g, (apps, goals, _, _) in _by_group(ours).items())


def _well_formed(season: str) -> bool:
    """« 2025 » ou « 2025–26 » ; « 2021–21 » est une faute de saisie."""
    return len(season) == 4 or int(season[5:]) == (int(season[:4]) + 1) % 100


def _same_page_links(rows: list[ClubStat]) -> list[ClubStat]:
    """Comme `link_later_mentions`, avant la fusion : sans cela « Monaco (loan) » lié et « Monaco » nu passent pour deux clubs."""
    links: dict[str, set[str]] = {}
    for r in rows:
        if r.club_link:
            links.setdefault(r.club.removesuffix(" (loan)"), set()).add(r.club_link)
    return [dataclasses.replace(r, club_link=next(iter(found))) if not r.club_link and len(found := links.get(r.club.removesuffix(" (loan)"), set())) == 1 else r
            for r in rows]


def merge_tables(tables: dict[str, list[ClubStat]], career_apps: int | None, qids: dict[str, str], since: int | None = None,
                 career_goals: int | None = None, career_clubs: list[tuple[str, str | None, int | None]] | None = None) -> tuple[list[ClubStat], dict[str, int]]:
    """Fusionne les tableaux d'un joueur. Rend (lignes, {langue: lignes venues d'elle, entièrement ou pour leurs passes décisives}).

    L'unité est le bloc (saison, club), toutes compétitions : les pages ne découpent pas les coupes pareil, mêler leurs colonnes compterait des matchs
    deux fois. La page anglaise (à défaut la plus fournie) sert de base ; un bloc d'une autre langue la remplace s'il compte plus de matchs sans rien retirer (`_covers`), et s'y ajoute
    seulement pour une saison que personne ne couvrait. Les passes décisives manquantes viennent d'un tableau qui annonce les mêmes matchs et buts.
    Un bloc douteux d'une autre langue (`_clean`) ne remplace ni n'ajoute rien.
    `since` (débuts seniors selon l'infobox) : une autre langue n'apporte aucune saison antérieure absente de la page anglaise (ce sont des matchs de formation).
    `career_goals` : un tableau d'une autre langue qui annonce bien plus de buts que l'infobox est écarté (les « buts » d'un gardien y sont ceux encaissés).
    `career_clubs` (infobox : club, lien, matchs) : les autres langues ne portent pas un club au-delà de ses matchs de championnat (page décalée d'une saison,
    total écrit sur une seule saison, prêt puis transfert comptés deux fois). Elles n'apportent pas non plus de saison mal écrite.
    Un tableau (ou une fusion) annonçant bien plus de matchs de championnat que la carrière de l'infobox est écarté."""
    ceiling = career_apps * 1.25 + 15 if career_apps else None
    tables = {lang: _same_page_links(rows) for lang, rows in tables.items()}
    tables = {lang: rows if lang == "en" else list({dataclasses.astuple(r): r for r in rows}.values()) for lang, rows in tables.items()}          # lignes recopiées deux fois
    for lang, rows in tables.items():                    # une colonne de passes entièrement à zéro n'est pas remplie, pas un fait
        if lang != "en" and _apps(rows) > 30 and not any(r.assists for r in rows):
            tables[lang] = [dataclasses.replace(r, assists=None) for r in rows]
    english = {r.season for r in tables.get("en", ())}
    tables = {lang: rows if lang == "en" else [r for r in rows if _well_formed(r.season) and (not since or int(r.season[:4]) >= since or r.season in english)]
              for lang, rows in tables.items()}
    if career_goals is not None:
        tables = {lang: rows for lang, rows in tables.items() if lang == "en" or sum(r.goals or 0 for r in rows if r.group == "League") <= career_goals * 1.25 + 5}
    usable ={lang: rows for lang, rows in tables.items() if rows and (lang == "en" or ceiling is None or _league(rows) <= ceiling)}
    if not usable:
        return [], {}
    order = sorted(usable, key=lambda lang: (lang != "en", -_apps(usable[lang])))
    base = order[0]
    blocks: dict[tuple, list] = {}                       # (saison, clé du club) -> [langue, lignes]
    lent: dict[str, int] = {}                            # passes décisives prêtées par une autre langue
    for row in usable[base]:
        blocks.setdefault((row.season, _club_key(row, qids)), [base, []])[1].append(row)
    before = {k: v[1] for k, v in blocks.items()}
    for lang in order[1:]:
        theirs: dict[tuple, list[ClubStat]] = {}
        for row in usable[lang]:
            theirs.setdefault((row.season, _club_key(row, qids)), []).append(row)
        covered = {s for s, _ in blocks}                 # « 2025 » (année civile) et « 2025–26 » se recouvrent, « 2024–25 » et « 2025–26 » non
        new = {season for season, _ in theirs if not any(season == s or (len(season) != len(s) and _years(season) & _years(s)) for s in covered)}
        for (season, key), rows in theirs.items():
            same = blocks.get((season, key))
            if same is None:                             # même club sous un autre nom : mêmes matchs et buts de championnat la même saison
                same = next((v for (s, k), v in blocks.items() if s == season and _mark(rows) and _mark(rows) == _mark(v[1])), None)
            if same is not None:
                elsewhere = {_mark(v[1]) for (s, _), v in blocks.items() if s == season and v is not same} - {()}          # matchs de la réserve annoncés pour le club
                if _clean(rows) and _clean(same[1]) and _mark(rows) not in elsewhere and _apps(rows) > _apps(same[1]) and _covers(rows, same[1]):
                    club, link, ours = same[1][0].club, same[1][0].club_link, _by_group(same[1])          # plus à jour : le nom, le lien et la division de la base restent
                    same[0], same[1] = lang, [dataclasses.replace(r, club=club, club_link=link or r.club_link,
                                                                  division=(o := ours.get(_SAME_GROUP.get(r.group, r.group), (0, None, None, None)))[2] or r.division,
                                                                  assists=r.assists if r.assists is not None or r.apps != o[0] else o[3]) for r in rows]
                else:
                    known = {(_SAME_GROUP.get(r.group, r.group), r.apps, r.goals): r.assists for r in rows if r.assists is not None}
                    filled = [dataclasses.replace(r, assists=known.get((_SAME_GROUP.get(r.group, r.group), r.apps, r.goals))) if r.assists is None else r for r in same[1]]
                    if n := sum(a != b for a, b in zip(filled, same[1])):
                        same[1], lent[lang] = filled, lent.get(lang, 0) + n
                continue
            if season not in new or not _clean(rows):    # seulement une saison que personne ne couvrait : un second club pourrait être le même sous un autre nom
                continue
            blocks[(season, key)] = [lang, rows]
    caps: dict[tuple, int | None] = {}
    for name, link, apps in career_clubs or ():
        key = _club_key(ClubStat(name, link, "", None, "League", None, None, None), qids)
        caps[key] = None if apps is None or caps.get(key, 0) is None else caps.get(key, 0) + apps
    for club, cap in caps.items():
        if cap is None or sum(_league(v[1]) for (_, k), v in blocks.items() if k == club) <= cap + 3:          # 3 : une infobox en retard de quelques journées
            continue
        for block in [b for b in blocks if b[1] == club and _league(blocks[b][1]) != _league(before.get(b, []))]:
            if block in before:
                blocks[block] = [base, before[block]]
            else:
                del blocks[block]
    merged = sorted(blocks.items(), key=lambda kv: int(kv[0][0][:4]))          # tri stable : l'ordre de la page est gardé dans une même saison
    rows = [r for _, (_, block) in merged for r in block]
    if ceiling is not None and _league(rows) > ceiling:                         # la fusion double des matchs : on revient à la base
        merged, rows = [(None, (base, usable[base]))], usable[base]
    if base != "en" and career_apps and _league(rows) < career_apps * 0.7:      # sans page anglaise, un tableau périmé ou partiel tromperait
        return [], {}
    used: dict[str, int] = {}
    for _, (lang, block) in merged:
        used[lang] = used.get(lang, 0) + len(block)
    for lang, n in (lent.items() if merged[0][0] is not None else ()):          # retour à la base : rien n'a été prêté
        used[lang] = used.get(lang, 0) + n
    return rows, used


def _link_qids(con: duckdb.DuckDBPyConnection, client: WikipediaClient, links: set[str]) -> dict[str, str]:
    """{lien de club: QID} d'après la base ; les liens anglais inconnus sont demandés à Wikipedia (et retenus)."""
    known = dict(con.execute("""SELECT wikipedia_title, wikidata_qid FROM club WHERE wikidata_qid IS NOT NULL AND wikipedia_title IN (SELECT unnest(?))
                                UNION ALL SELECT link_title, qid FROM club_link_qid WHERE link_title IN (SELECT unnest(?))""",
                             [list(links), list(links)]).fetchall())
    ask = sorted(t for t in links - known.keys() if ":" not in t[:3])
    if ask:
        found = club_qids(client, ask)
        con.executemany("INSERT INTO club_link_qid VALUES (?, ?) ON CONFLICT DO NOTHING", [[t, found.get(t)] for t in ask])
        known.update(found)
    return {link: qid for link, qid in known.items() if qid}


_TITLES_TTL = 30 * 86400                      # secondes : les liens entre langues changent rarement


def other_titles(con: duckdb.DuckDBPyConnection, wd: WikidataClient, player_ids: list[int], other_langs: tuple[str, ...] = OTHER_LANGS) -> dict[int, dict[str, str]]:
    """{id joueur: {langue: titre}} de ses pages dans l'anglais et `other_langs` (liens Wikidata).
    Les titres déjà lus sont gardés 30 jours dans `<cache Wikidata>/titles_<langues>.json` (sinon 1 400 requêtes, une demi-heure, à chaque passage) ;
    `OPENFOOTBALL_FRESH=1` (`--fresh`) les relit."""
    qids = dict(con.execute("SELECT qid, player_id FROM player_wikidata WHERE player_id IN (SELECT unnest(?))", [player_ids]).fetchall())
    out: dict[int, dict[str, str]] = {}
    keys, langs = sorted(qids), ("en", *other_langs)
    path = wd.cache_dir / f"titles_{'_'.join(langs)}.json"
    cache: dict[str, list] = {} if os.environ.get("OPENFOOTBALL_FRESH") or not path.exists() else json.loads(path.read_text(encoding="utf-8"))
    now = time.time()
    todo = [q for q in keys if q not in cache or now - cache[q][0] > _TITLES_TTL]
    for n, i in enumerate(range(0, len(todo), 50), 1):
        batch = todo[i:i + 50]
        ents = wd.entities(batch, props="sitelinks", sitefilter="|".join(f"{lang}wiki" for lang in langs))
        for qid in batch:
            sitelinks = (ents.get(qid) or {}).get("sitelinks", {})
            cache[qid] = [now, {lang: t for lang in langs if (t := (sitelinks.get(f"{lang}wiki") or {}).get("title"))}]
        if n % 100 == 0:                                   # sauvegarde régulière : un passage interrompu ne perd pas tout
            path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    if todo:
        path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    for qid in keys:
        if cache[qid][1]:
            out[qids[qid]] = cache[qid][1]
    return out


def _club_links(con: duckdb.DuckDBPyConnection, client: WikipediaClient, lang: str, rows: list[ClubStat]) -> list[ClubStat]:
    """Remplace les liens d'un wiki non anglais par ceux de la base, via le QID du club ; sans QID, pas de lien."""
    titles = sorted({r.club_link for r in rows if r.club_link})
    qids = club_qids(client, titles) if titles else {}
    links = {}
    for title, qid in qids.items():
        if not qid:
            continue
        known = con.execute("SELECT wikipedia_title FROM club WHERE wikidata_qid = ? AND wikipedia_title IS NOT NULL", [qid]).fetchone()
        links[title] = known[0] if known else f"{lang}:{title}"
        if not known:
            con.execute("INSERT INTO club_link_qid VALUES (?, ?) ON CONFLICT DO NOTHING", [links[title], qid])
    return [dataclasses.replace(r, club_link=links.get(r.club_link)) for r in rows]


def select_players(con: duckdb.DuckDBPyConnection, *, since: int = 2010, countries: tuple[str, ...] = COUNTRIES) -> list[tuple[int, str]]:
    """[(id joueur, titre de sa page anglaise)] des joueurs d'un club de `countries` une saison de Ligue des champions depuis `since`."""
    marks = ",".join("?" for _ in countries)
    return con.execute(f"""
        SELECT DISTINCT p.id, p.link_title
        FROM player_club_season pcs
        JOIN club_season cs ON cs.id = pcs.club_season_id
        JOIN season s ON s.id = cs.season_id AND s.start_year >= ?
        JOIN competition_entry e ON e.club_id = cs.club_id AND e.season_id = cs.season_id
        JOIN competition co ON co.id = e.competition_id AND co.code = 'UEFA-CL'
        JOIN club cb ON cb.id = cs.club_id AND cb.country_code IN ({marks})
        JOIN player p ON p.id = pcs.player_id AND p.link_lang = 'en' AND p.link_title IS NOT NULL
        ORDER BY p.id""", [since, *countries]).fetchall()


def select_all_players(con: duckdb.DuckDBPyConnection) -> list[tuple[int, str]]:
    """[(id joueur, titre de sa page anglaise)] de tous les joueurs qui ont une page Wikipedia anglaise."""
    return con.execute("SELECT id, link_title FROM player WHERE link_lang = 'en' AND link_title IS NOT NULL ORDER BY id").fetchall()


def select_active_players(con: duckdb.DuckDBPyConnection) -> list[tuple[int, str]]:
    """[(id joueur, titre)] des joueurs encore en activité (mêmes critères que `careers --active`) : à relire chaque semaine."""
    from openfootball.careers import _ACTIVE
    return con.execute(f"SELECT p.id, {_EN_TITLE} FROM player p WHERE {_READABLE} {_ACTIVE} ORDER BY p.id").fetchall()


def select_priority_players(con: duckdb.DuckDBPyConnection) -> list[tuple[int, str | None]]:
    """[(id joueur, titre anglais ou None)] des effectifs de la saison en cours des premières divisions prioritaires."""
    marks = ",".join("?" for _ in PRIORITY)
    return con.execute(f"""SELECT DISTINCT p.id, {_EN_TITLE} FROM player p
        JOIN player_club_season pcs ON pcs.player_id = p.id JOIN club_season cs ON cs.id = pcs.club_season_id
        JOIN season s ON s.id = cs.season_id AND s.status = 'open' JOIN competition co ON co.id = cs.competition_id
        WHERE co.level = 1 AND co.country_code IN ({marks}) AND {_READABLE} ORDER BY p.id""", list(PRIORITY)).fetchall()


def select_without_stats(con: duckdb.DuckDBPyConnection) -> list[tuple[int, str | None]]:
    """[(id joueur, titre)] des joueurs sans aucune ligne de statistiques : jamais lus, ou lus sans résultat."""
    return con.execute(f"""SELECT p.id, {_EN_TITLE} FROM player p LEFT JOIN player_stat_source s ON s.player_id = p.id
                          WHERE (s.player_id IS NULL OR (s.club_rows = 0 AND s.national_rows = 0)) AND {_READABLE} ORDER BY p.id""").fetchall()


MIN_IMPLAUSIBLE_GOALS = 10      # sous ce seuil, beaucoup de buts pour peu de matches reste possible (un triplé, un quadruplé)
MAX_GOALS_PER_APP = 3


def implausible_goals(apps: int | None, goals: int | None) -> bool:
    """Plus de 3 buts de moyenne par match (et au moins 10 buts) : une faute de frappe de la source (« 11 matches, 100 buts »), pas un fait."""
    return bool(apps and apps > 0 and goals is not None and goals >= MIN_IMPLAUSIBLE_GOALS and goals > MAX_GOALS_PER_APP * apps)


def clean_implausible_goals(con: duckdb.DuckDBPyConnection) -> int:
    """Vide les buts impossibles déjà en base (un nombre inconnu vaut mieux qu'un nombre faux) ; rend le nombre de lignes corrigées."""
    return len(con.execute(f"""UPDATE player_stat_club SET goals = NULL WHERE apps > 0 AND goals >= {MIN_IMPLAUSIBLE_GOALS}
                            AND goals > {MAX_GOALS_PER_APP} * apps RETURNING 1""").fetchall())


def clean_contradicted_goals(con: duckdb.DuckDBPyConnection) -> int:
    """Vide les buts d'un joueur dont le tableau annonce plus du double (et 5 de plus) des buts de son infobox, tous connus : colonnes mal tenues à la
    source (les clean sheets d'un gardien sous « Goals »). Rend le nombre de lignes corrigées."""
    return len(con.execute("""UPDATE player_stat_club SET goals = NULL WHERE goals > 0 AND player_id IN (
            SELECT t.player_id FROM (SELECT player_id, sum(goals) AS g FROM player_stat_club WHERE competition_group = 'League' GROUP BY 1) t
            JOIN (SELECT player_id, sum(goals) AS g FROM player_career GROUP BY 1 HAVING count(*) = count(goals)) c USING (player_id)
            WHERE t.g > c.g * 2 + 5) RETURNING 1""").fetchall())


MAX_LEAGUE_APPS = 80      # plus de matches de championnat dans une saison d'une seule année : lecture erronée (même seuil que l'audit)


def clean_implausible_apps(con: duckdb.DuckDBPyConnection) -> int:
    """Vide les nombres de matches impossibles : l'année de la saison lue comme un nombre de matches (« 2010 matches »), ou plus de matches de championnat
    qu'une saison n'en compte. Les lignes sur plusieurs années (« 1998–04 ») gardent leur total. Rend le nombre de lignes corrigées."""
    return len(con.execute(f"""UPDATE player_stat_club SET apps = NULL WHERE apps IS NOT NULL AND (apps BETWEEN 1900 AND 2100
        OR (competition_group = 'League' AND apps > {MAX_LEAGUE_APPS}
            AND NOT (season LIKE '%–%' AND (try_cast(right(season, 2) AS INTEGER) - try_cast(substr(season, 3, 2) AS INTEGER) + 100) % 100 > 1))) RETURNING 1""").fetchall())


def link_later_mentions(con: duckdb.DuckDBPyConnection) -> int:
    """Wikipedia ne lie souvent un club qu'à sa première mention : les lignes suivantes du même nom (prêt ou non) chez le même joueur prennent ce lien,
    sauf si le nom y porte deux liens différents. Rend le nombre de lignes reliées."""
    name = "regexp_replace({}.club, '\\s*\\(loan\\)$', '')"
    return len(con.execute(f"""UPDATE player_stat_club SET club_link = l.link FROM (
            SELECT t.player_id, {name.format('t')} AS name, min(t.club_link) AS link FROM player_stat_club t
            WHERE t.club_link IS NOT NULL GROUP BY 1, 2 HAVING count(DISTINCT t.club_link) = 1) l
        WHERE player_stat_club.club_link IS NULL AND l.player_id = player_stat_club.player_id AND l.name = {name.format('player_stat_club')}
        RETURNING 1""").fetchall())


def import_stats(con: duckdb.DuckDBPyConnection, client: WikipediaClient, players: list[tuple[int, str | None]], *,
                 others: dict[str, WikipediaClient] | None = None, titles: dict[int, dict[str, str]] | None = None,
                 log: Callable[[str], None] = print) -> tuple[int, int, int]:
    """Lit et écrit les statistiques de `players` (page anglaise par `client`, autres langues par `others` aux titres `titles`).
    Idempotent (remplace les lignes du joueur). Rend (joueurs lus, joueurs avec tableau club, lignes écrites)."""
    clients = {"en": client, **(others or {})}
    career = {pid: values for pid, *values in con.execute("SELECT player_id, sum(apps), min(start_year), sum(goals) FROM player_career GROUP BY player_id").fetchall()}
    spells: dict[int, list[tuple[str, str | None, int | None]]] = {}
    for pid, *spell in con.execute("SELECT player_id, club_name, club_link, apps FROM player_career").fetchall():
        spells.setdefault(pid, []).append(tuple(spell))
    read = with_table = rows = 0
    for i in range(0, len(players), 200):
        chunk = players[i:i + 200]
        wanted = {pid: {k: v for k, v in (titles or {}).get(pid, {}).items() if k in clients} | ({"en": t} if t else {}) for pid, t in chunk}
        pages: dict[str, dict[str, Page]] = {}
        for lang, wp in clients.items():
            todo = [w[lang] for w in wanted.values() if lang in w]
            if todo:
                pages[lang] = dict(zip(todo, _pages(wp, todo, log)))
        found = {pid: {lang: pages[lang][t] for lang, t in want.items() if pages[lang][t].exists} for pid, want in wanted.items()}
        parsed = {pid: {lang: parse_club_stats(p.wikitext or "", lang) for lang, p in f.items()} for pid, f in found.items() if f}
        for lang in others or {}:                                # liens des clubs étrangers : une seule résolution par lot
            mine = [(pid, lang) for pid, t in parsed.items() if t.get(lang)]
            flat = _club_links(con, clients[lang], lang, [r for pid, _ in mine for r in parsed[pid][lang]])
            for pid, _ in mine:
                n = len(parsed[pid][lang])
                parsed[pid][lang], flat = flat[:n], flat[n:]
        links = {r.club_link for t in parsed.values() if len(t) > 1 for rows_ in t.values() for r in rows_ if r.club_link}
        links |= {link for pid, t in parsed.items() if len(t) > 1 for _, link, _ in spells.get(pid, ()) if link}
        qids = _link_qids(con, client, links) if links else {}
        con.execute("BEGIN")
        try:
            for pid, tables in parsed.items():
                apps, since, goals = career.get(pid, (None, None, None))
                club, used = merge_tables(tables, apps, qids, since, goals, spells.get(pid))
                english = found[pid].get("en")
                nat = parse_national_stats(english.wikitext or "") if english else []
                for t in ("player_stat_club", "player_stat_national", "player_stat_source"):
                    con.execute(f"DELETE FROM {t} WHERE player_id = ?", [pid])
                if club:
                    con.executemany("INSERT INTO player_stat_club VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [(pid, k, s.club, s.club_link, s.season, s.division, s.group, s.apps, None if implausible_goals(s.apps, s.goals) else s.goals, s.assists)
                                     for k, s in enumerate(club, 1)])
                if nat:
                    con.executemany("INSERT INTO player_stat_national VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                    [(pid, k, s.team, s.team_link, s.year, s.group, s.apps, s.goals) for k, s in enumerate(nat, 1)])
                # provenance : les pages qui apportent quelque chose ; à défaut la page lue (pour ne pas la relire)
                sources = [lang for lang in found[pid] if used.get(lang) or (lang == "en" and nat)] or [next(iter(found[pid]))]
                for lang in sources:
                    page = found[pid][lang]
                    con.execute("INSERT INTO player_stat_source (player_id, source_title, source_revid, club_rows, national_rows, lang) VALUES (?, ?, ?, ?, ?, ?)",
                                [pid, page.resolved_title or wanted[pid][lang], page.revid, used.get(lang, 0), len(nat) if lang == "en" else 0, lang])
                read += 1
                with_table += bool(club)
                rows += len(club) + len(nat)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        log(f"  {min(i + 200, len(players))}/{len(players)} joueurs : {with_table} avec tableau, {rows} lignes")
    return read, with_table, rows


def _pages(client: WikipediaClient, titles: list[str], log: Callable[[str], None]) -> list[Page]:
    try:
        return client.get_pages(titles)
    except Exception:                                    # un titre défectueux (« Rodr%C3%ADguez ») ne doit pas arrêter les autres
        out = []
        for t in titles:
            try:
                out.append(client.get_pages([t])[0])
            except Exception as e:
                log(f"  ignoré : {t} ({str(e)[:60]})")
                out.append(Page(title=t, exists=False))
        return out
