"""Transferts des listes de Wikipédia (vingt et un pays), rattachés aux joueurs et aux clubs de la base, avec leur prix quand la page en donne un.

Une liste par fenêtre (`List of English football transfers summer 2025`) : les catégories de chaque pays les rassemblent. La table `transfer` est
reconstruite pour les pays lus à chaque passage (les pages relues, le cache fait le reste). Les prix existent surtout pour l'Angleterre, l'Espagne et l'Italie ;
la France et l'Allemagne donnent seulement qui a bougé, entre quels clubs, en prêt ou non, sans date.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from typing import Callable

import duckdb

from dataclasses import dataclass, replace

from openfootball.parse.transfer_lists import Listed, _same_club, _tokens, parse_title, parse_transfer_list

CATEGORIES = {
    "FRA": "Category:Lists of French football transfers",
    "ENG": "Category:English football transfer lists",
    "ESP": "Category:Lists of Spanish football transfers",
    "DEU": "Category:Lists of German football transfers",
    "ITA": "Category:Lists of Italian football transfers",
    "BEL": "Category:Lists of Belgian football transfers",
    "NLD": "Category:Lists of Dutch football transfers",
    "PRT": "Category:Lists of Portuguese football transfers",
    "CHE": "Category:Lists of Swiss football transfers",
    "AUT": "Category:Lists of Austrian football transfers",
    "SCO": "Category:Lists of Scottish football transfers",
    "GRC": "Category:Lists of Greek football transfers",
    "TUR": "Category:Lists of Turkish football transfers",
    "RUS": "Category:Lists of Russian football transfers",
    "UKR": "Category:Lists of Ukrainian football transfers",
    "POL": "Category:Lists of Polish football transfers",
    "QAT": "Category:Lists of Qatari football transfers",
    "CHN": "Category:Lists of Chinese football transfers",
    "BRA": "Category:Lists of Brazilian football transfers",
    "ARG": "Category:Argentine Primera División transfers by season",
    "MEX": "Category:Lists of Mexican football transfers",
}

# Euros pour une livre ou un dollar, moyenne de l'année du transfert. APPROXIMATIF (arrondi à 0,01 : de quoi comparer des ordres de grandeur,
# pas de quoi établir un prix exact) ; `fee_amount` et `fee_currency` gardent le montant publié.
EUR_PER_GBP = {2000: 1.64, 2001: 1.61, 2002: 1.59, 2003: 1.45, 2004: 1.47, 2005: 1.46, 2006: 1.47, 2007: 1.46, 2008: 1.26, 2009: 1.12, 2010: 1.17,
               2011: 1.15, 2012: 1.23, 2013: 1.18, 2014: 1.24, 2015: 1.38, 2016: 1.22, 2017: 1.14, 2018: 1.13, 2019: 1.14, 2020: 1.12, 2021: 1.16,
               2022: 1.17, 2023: 1.15, 2024: 1.18, 2025: 1.17, 2026: 1.15}
EUR_PER_USD = {2000: 1.09, 2001: 1.12, 2002: 1.06, 2003: 0.88, 2004: 0.80, 2005: 0.80, 2006: 0.80, 2007: 0.73, 2008: 0.68, 2009: 0.72, 2010: 0.75,
               2011: 0.72, 2012: 0.78, 2013: 0.75, 2014: 0.75, 2015: 0.90, 2016: 0.90, 2017: 0.89, 2018: 0.85, 2019: 0.89, 2020: 0.88, 2021: 0.85,
               2022: 0.95, 2023: 0.92, 2024: 0.92, 2025: 0.90, 2026: 0.88}


def to_eur(amount: float | None, currency: str | None, year: int) -> float | None:
    if amount is None:
        return None
    if currency == "EUR":
        return amount
    table = {"GBP": EUR_PER_GBP, "USD": EUR_PER_USD}.get(currency or "")
    if table is None:
        return None
    return round(amount * table.get(year, table[min(table, key=lambda y: abs(y - year))]))


def window_of(listed: Listed, page_window: str | None) -> str:
    """La fenêtre de la page ; pour une page de saison entière, celle de la date du mouvement (juin à septembre : l'été), l'été à défaut de date."""
    if page_window:
        return page_window
    return "winter" if listed.moved_on and not 6 <= listed.moved_on.month <= 9 else "summer"


def season_of(listed: Listed, page_season: str) -> str:
    """La saison est celle de la fenêtre de la page : « summer 2023 » est la saison 2023/24 même pour un transfert daté de juin (annoncé avant le 1er juillet,
    il est dans l'effectif 2023/24, pas dans celui de 2022/23). La date ne sert qu'à dater, jamais à classer."""
    return page_season


@dataclass
class Row:
    listed: Listed
    season: str
    window: str
    country: str
    source: str


def _merge(a: Row, b: Row) -> Row:
    """Le même mouvement lu deux fois (sortie du club A, entrée au club B ; liste anglaise et liste espagnole) : on garde le plus complet."""
    x, y = a.listed, b.listed
    fee = x.fee if (x.fee.amount is not None or (y.fee.amount is None and x.fee.kind)) else y.fee
    merged = replace(x, moved_on=x.moved_on or y.moved_on, end_on=x.end_on or y.end_on, player_link=x.player_link or y.player_link,
                     nationality=x.nationality or y.nationality, from_link=x.from_link or y.from_link, to_link=x.to_link or y.to_link,
                     from_club=x.from_club or y.from_club, to_club=x.to_club or y.to_club, fee=fee)
    return replace(a, listed=merged, source=a.source if a.listed.moved_on or not b.listed.moved_on else b.source)


def consolidate(rows: list[Row]) -> list[Row]:
    """Fusionne les lignes du même joueur, de la même saison et de la même nature dont les clubs de départ et d'arrivée se recoupent."""
    buckets: dict[tuple, list[Row]] = {}
    for r in rows:
        t = r.listed
        key = (t.player_link or " ".join(sorted(_tokens(t.player))), t.kind, r.season)
        group = buckets.setdefault(key, [])
        for i, other in enumerate(group):
            o = other.listed
            if _same_club(t.from_club, o.from_club) and _same_club(t.to_club, o.to_club):
                group[i] = _merge(other, r)
                break
        else:
            group.append(r)
    return [r for g in buckets.values() for r in g]


def _norm(s: str) -> str:
    """Titre de page comparable : Unicode composé, tirets bas et espaces multiples, casse."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s).replace("_", " ")).strip().casefold()


def _fold(s: str) -> str:
    """Nom comparable : sans accents ni ponctuation."""
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()).strip()


class Linker:
    """Rattache un joueur ou un club d'une liste à ceux de la base. Du plus sûr au moins sûr :

      1. le titre de page de la liste est celui de la base (à la casse, l'Unicode et aux tirets bas près) ;
      2. sinon le titre canonique : la liste écrit `[[A.S. Roma]]`, redirection vers « AS Roma » (la base garde le titre final, `client.resolve_titles`) ;
      3. un club sans lien : son nom, s'il n'est celui que d'un seul club ;
      4. un joueur sans correspondance : son nom, s'il n'est celui que d'un seul joueur de la base qui a déjà joué dans l'un des deux clubs du mouvement
         (et dont la page, s'il en a une, n'est pas une autre que celle de la liste).
    Rien n'est rapproché au hasard : deux candidats, ou aucune preuve, laissent le champ vide."""

    def __init__(self, con, client):
        self.client = client
        self.stats: Counter = Counter()
        self.players: dict[str, set[int]] = defaultdict(set)
        self.player_link: dict[int, str | None] = {}
        for pid, t in con.execute("SELECT player_id, link_title FROM player_link WHERE link_lang = 'en'").fetchall():
            self.players[_norm(t)].add(pid)
        names: dict[int, str] = {}
        for pid, name, t in con.execute("SELECT id, name, link_title FROM player").fetchall():
            names[pid] = name
            self.player_link[pid] = t
            if t:
                self.players[_norm(t)].add(pid)
        self.by_name: dict[str, set[int]] = defaultdict(set)
        for pid, name in names.items():
            self.by_name[_fold(name)].add(pid)
        self.played_for: dict[int, set[int]] = defaultdict(set)
        for pid, cid in con.execute("SELECT DISTINCT pcs.player_id, cs.club_id FROM player_club_season pcs JOIN club_season cs ON cs.id = pcs.club_season_id").fetchall():
            self.played_for[pid].add(cid)
        self.clubs: dict[str, set[int]] = defaultdict(set)
        self.club_names: dict[str, set[int]] = defaultdict(set)
        self.with_title: set[int] = set()
        self.in_scope: dict[int, frozenset[str]] = {}                    # clubs qui ont des effectifs chez nous : leurs mots, pour le rapprochement par le nom
        seasons = dict(con.execute("SELECT club_id, count(*) FROM club_season GROUP BY 1").fetchall())
        scoped = set(seasons)
        self.seasons = seasons
        self.countries: dict[int, set[str]] = defaultdict(set)           # pays des championnats où le club a joué chez nous : départage « Guadalajara », « América »
        for cid, cc in con.execute("SELECT DISTINCT cs.club_id, comp.country_code FROM club_season cs JOIN competition comp ON comp.id = cs.competition_id").fetchall():
            self.countries[cid].add(cc)
        scoped_titles: dict[str, int] = {}
        for cid, title, *others in con.execute("SELECT id, wikipedia_title, name_en, name_fr, name_local FROM club").fetchall():
            if title:
                self.clubs[_norm(title)].add(cid)
                self.with_title.add(cid)
                if cid in scoped:
                    scoped_titles[title] = cid
            for n in (title, *others):
                if n:
                    self.club_names[_norm(n)].add(cid)
            if cid in scoped:
                self.in_scope[cid] = frozenset(_tokens(" ".join(n for n in (title, *others) if n)))
        # Le titre gardé par la base peut être l'ancien nom d'une page renommée (« Parma FC » -> « Parma Calcio 1913 ») : on indexe aussi son titre actuel.
        if scoped_titles:
            for title, now in client.resolve_titles(sorted(scoped_titles)).items():
                if now != title:
                    self.clubs[_norm(now)].add(scoped_titles[title])

    def canonical(self, links: set[str], index: dict[str, set[int]]) -> dict[str, str]:
        """Titre canonique des liens qui ne sont pas déjà un titre de la base ; les autres restent tels quels."""
        unknown = sorted(l for l in links if _norm(l) not in index)
        resolved = self.client.resolve_titles(unknown) if unknown else {}
        return {l: resolved.get(l, l) for l in links}

    def _of_country(self, ids, country: str | None):
        """Parmi des candidats ambigus, ceux qui jouent dans le pays de la liste (s'il y en a au moins un) ; sinon tous."""
        local = [i for i in ids if country and country in self.countries.get(i, ())]
        return local or ids

    def club(self, name: str | None, link: str | None, country: str | None = None) -> int | None:
        for key in (link,):
            ids = self.clubs.get(_norm(key)) if key else None
            if ids and len(ids) == 1:
                self.stats["club_by_link"] += 1
                return next(iter(ids))
        if not name or name == "Unattached":
            return None
        ids = self.club_names.get(_norm(name), set())
        if len(ids) > 1:                                                # doublons sans page à côté du club à page : on garde le club à page
            ids = {i for i in ids if i in self.with_title} or ids
        if len(ids) > 1:
            ids = set(self._of_country(ids, country))
        if len(ids) == 1:
            self.stats["club_by_name"] += 1
            return next(iter(ids))
        words = _tokens(name)                                           # « Alavés » ~ « Deportivo Alavés » : seulement parmi les clubs à effectifs, un seul candidat
        near = sorted(((self.seasons[cid], cid) for cid, ws in self.in_scope.items() if words and ws and (words <= ws or ws <= words)), reverse=True)
        if len(near) > 1:                                               # « Guadalajara » : les clubs du pays de la liste d'abord
            local = [n for n in near if country and country in self.countries.get(n[1], ())]
            near = local or near
        # Plusieurs clubs portent ce mot (« Sevilla », « Sevilla Atlético ») : l'équipe première est celle qui a au moins deux fois plus de saisons chez nous.
        if near and (len(near) == 1 or near[0][0] >= 2 * near[1][0]):
            self.stats["club_by_words"] += 1
            return near[0][1]
        return None

    def learn_current_titles(self, wanted: list[tuple[str, str | None]]) -> None:
        """Pour les joueurs (nom, lien) sans correspondance : le titre ACTUEL des pages des joueurs de la base qui portent ce nom (une page renommée depuis
        a deux titres, l'ancien dans la base et le nouveau dans la liste). Indexé, il rend la correspondance au lien exact."""
        titles = {self.player_link[pid]: pid for name, link in wanted if link and not self.players.get(_norm(link))
                  for pid in self.by_name.get(_fold(name), ()) if self.player_link.get(pid)}
        if not titles:
            return
        for title, now in self.client.resolve_titles(sorted(titles)).items():
            if now != title:
                self.players[_norm(now)].add(titles[title])

    def player(self, name: str, link: str | None, club_ids: set[int]) -> int | None:
        ids = self.players.get(_norm(link)) if link else None
        if ids and len(ids) == 1:
            self.stats["player_by_link"] += 1
            return next(iter(ids))
        candidates = [pid for pid in self.by_name.get(_fold(name), ()) if not link or not self.player_link.get(pid) or _norm(self.player_link[pid]) == _norm(link)]
        proven = [pid for pid in candidates if self.played_for[pid] & club_ids]
        if len(proven) == 1:
            self.stats["player_by_name_and_club"] += 1
            return proven[0]
        return None


def list_pages(client, countries: list[str]) -> list[tuple[str, str]]:
    """(titre, pays) des listes à lire, dans l'ordre des catégories."""
    out: list[tuple[str, str]] = []
    for country in countries:
        for title in client.category_members(CATEGORIES[country]):
            w = parse_title(title)
            if w and w.country == country:
                out.append((title, country))
    return out


def import_transfer_lists(con: duckdb.DuckDBPyConnection, client, countries: list[str] | None = None, *,
                          recent_client=None, recent_from: int = 0, log: Callable[[str], None] = print) -> Counter:
    """Relit les listes des pays donnés (par défaut les vingt et un) et remplace leurs lignes de `transfer`. Rend des compteurs.

    `recent_client` (relit les pages au lieu du cache) sert aux fenêtres dont la saison commence en `recent_from` ou après : le mercato en cours bouge,
    les anciennes listes non."""
    countries = countries or list(CATEGORIES)
    pages = list_pages(client, countries)
    linker = Linker(con, client)
    stats: Counter = Counter()
    found: list[Row] = []
    recent = [(t, c) for t, c in pages if recent_client and int(parse_title(t).season[:4]) >= recent_from]
    old = [p for p in pages if p not in recent]
    batches = [(client, old[i:i + 10]) for i in range(0, len(old), 10)] + [(recent_client, recent[i:i + 10]) for i in range(0, len(recent), 10)]
    for source, chunk in batches:
        for (title, country), page in zip(chunk, source.get_pages([t for t, _ in chunk])):
            if not page.exists or not page.wikitext:
                stats["pages_missing"] += 1
                log(f"  {title} : page introuvable")
                continue
            w = parse_title(title)
            listed = parse_transfer_list(page.wikitext)
            stats["pages"] += 1
            found += [Row(t, season_of(t, w.season), window_of(t, w.window), country, title) for t in listed]
            log(f"  {title} : {len(listed)} mouvements")
    stats["read"] = len(found)
    # Titres canoniques d'abord : deux écritures du même joueur (redirections) doivent fusionner à la consolidation.
    pcanon = linker.canonical({r.listed.player_link for r in found if r.listed.player_link}, linker.players)
    ccanon = linker.canonical({l for r in found for l in (r.listed.from_link, r.listed.to_link) if l}, linker.clubs)
    for r in found:
        t = r.listed
        r.listed = replace(t, player_link=pcanon.get(t.player_link, t.player_link), from_link=ccanon.get(t.from_link, t.from_link), to_link=ccanon.get(t.to_link, t.to_link))
    merged = consolidate(found)
    linker.learn_current_titles([(r.listed.player, r.listed.player_link) for r in merged])
    rows: list[tuple] = []
    for r in merged:
        t, f = r.listed, r.listed.fee
        year = t.moved_on.year if t.moved_on else int(r.season[:4])
        from_id, to_id = linker.club(t.from_club, t.from_link, r.country), linker.club(t.to_club, t.to_link, r.country)
        player_id = linker.player(t.player, t.player_link, {c for c in (from_id, to_id) if c is not None})
        rows.append((r.season, r.window, r.country, t.kind, t.moved_on, t.end_on, t.player, t.player_link, player_id, t.nationality,
                     t.from_club, t.from_link, from_id, t.to_club, t.to_link, to_id,
                     f.text, f.kind, f.amount, f.currency, to_eur(f.amount, f.currency, year), r.source))
    stats.update(linker.stats)
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM transfer WHERE country IN (" + ",".join("?" * len(countries)) + ")", countries)
        next_id = con.execute("SELECT coalesce(max(id), 0) + 1 FROM transfer").fetchone()[0]
        con.executemany("""INSERT INTO transfer (id, season, transfer_window, country, kind, moved_on, end_on, player_name, player_link, player_id, nationality,
                           from_club, from_link, from_club_id, to_club, to_link, to_club_id, fee_text, fee_kind, fee_amount, fee_currency, fee_eur, source_title)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [(next_id + n, *r) for n, r in enumerate(rows)])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    stats["rows"] = len(rows)
    stats["player_matched"] = sum(r[8] is not None for r in rows)
    stats["with_fee"] = sum(r[18] is not None for r in rows)
    stats["club_matched"] = sum(r[12] is not None and r[15] is not None for r in rows)
    return stats


def consolidate_movements(con: duckdb.DuckDBPyConnection) -> Counter:
    """Recoupe `squad_movement` (lu sur la page du club) avec les listes : même joueur, même saison, même côté du club, même nature, autre club concordant.

    Seule action : donner une date aux mouvements qui n'en ont pas, quand UNE seule ligne datée de la liste leur correspond et que la date ne change pas
    leur statut de milieu de saison. Tout le reste (désaccord de nature, dates éloignées) est compté, jamais modifié.
    """
    from openfootball.transfers import is_mid_season
    from openfootball.parse.transfers import Transfer

    stats: Counter = Counter()
    rows = con.execute("""SELECT sm.club_season_id, sm.player_id, sm.direction, sm.kind, sm.moved_on, sm.other_club, sm.mid_season, sm.transfer_window,
                                 s.label, cs.club_id
                          FROM squad_movement sm JOIN club_season cs ON cs.id = sm.club_season_id JOIN season s ON s.id = cs.season_id""").fetchall()
    by_player: dict[tuple[int, str], list[tuple]] = {}
    for t in con.execute("SELECT player_id, season, kind, moved_on, from_club, from_club_id, to_club, to_club_id FROM transfer WHERE player_id IS NOT NULL").fetchall():
        by_player.setdefault((t[0], t[1]), []).append(t)
    for csid, pid, direction, kind, moved_on, other, mid, window, label, club_id in rows:
        cands = []
        for _, _, tkind, tdate, f_name, f_id, t_name, t_id in by_player.get((pid, label), []):
            side_id, other_name = (t_id, f_name) if direction == "in" else (f_id, t_name)           # notre club est l'arrivée d'une entrée, le départ d'une sortie
            if side_id != club_id or not _same_club(other, other_name):
                continue
            cands.append((tkind, tdate))
        if not cands:
            stats["no_list_match"] += 1
            continue
        stats["matched"] += 1
        same = [c for c in cands if c[0] == kind]
        if not same:
            stats["kind_differs"] += 1
            continue
        dated = [c for c in same if c[1]]
        if moved_on is None:
            if len(dated) == 1:
                d = dated[0][1]
                start = int(label[:4])
                if is_mid_season(Transfer(direction, kind, d, "", None, None, None, None, other, None, "", window), start) == bool(mid):
                    con.execute("UPDATE squad_movement SET moved_on = ? WHERE club_season_id = ? AND player_id = ? AND direction = ?", [d, csid, pid, direction])
                    stats["dated"] += 1
                else:
                    stats["date_would_change_status"] += 1
            elif dated:
                stats["date_ambiguous"] += 1
        elif dated and all(abs((d[1] - moved_on).days) > 31 for d in dated):
            stats["dates_far_apart"] += 1
    return stats
