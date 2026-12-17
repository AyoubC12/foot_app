"""Choix de la meilleure photo d'un joueur parmi celles des infobox de toutes les langues lues.

Critères, sans regarder l'image : sa DÉFINITION (nombre de pixels du fichier d'origine) et son CADRAGE (rapport hauteur/largeur). Une photo étroite et haute
montre le joueur en pied (visage minuscule), une photo très large une équipe ou une action ; un portrait proche du carré ou légèrement haut montre le visage.
Une photo n'est remplacée que si l'autre est nettement meilleure (mal cadrée, ou vraiment petite), et jamais par une photo moins bien cadrée. Le visage de face et la netteté réelle ne sont pas mesurés."""
from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import duckdb

from openfootball.careers_i18n import PROFILE_ORDER
from openfootball.enrich import _file_title, parse_imageinfo
from openfootball.parse.infobox_i18n import parse_player_profile
from openfootball.sources.wikipedia import WikipediaClient
from openfootball.stats import _pages

MARGIN = 1.25                    # photo mal cadrée : la nouvelle doit valoir au moins 25 % de plus
BAD_CROP = 0.7                   # facteur de cadrage en dessous duquel une photo est jugée mal cadrée (en pied ou très large)
SMALL = 150_000                  # pixels : en dessous, la photo actuelle est vraiment petite
GAIN = 4                         # photo petite : la nouvelle doit avoir au moins 4 fois plus de pixels
CHUNK = 200


def crop_factor(width: int, height: int) -> float:
    """1 pour un portrait (hauteur/largeur de 0,85 à 1,35) ; baisse pour une photo en pied (haute) ou une photo large."""
    ratio = height / width
    if ratio > 1.35:
        return max(0.15, 1 - (ratio - 1.35) * 1.4)             # 1,6 : 0,65 ; 2 : 0,15
    if ratio < 0.85:
        return max(0.4, 1 - (0.85 - ratio) * 1.2)              # 3:2 (0,67) : 0,78
    return 1.0


def resolution_factor(width: int, height: int) -> float:
    """De 0,3 (250 x 250 px et moins) à 1 (4 millions de pixels et plus), à l'échelle logarithmique."""
    res = min(1.0, max(0.0, math.log(width * height / 62500) / math.log(64)))
    return 0.3 + 0.7 * res


def photo_score(width: int, height: int) -> float:
    return crop_factor(width, height) * resolution_factor(width, height)


def choose(current: str | None, current_free: bool | None, candidates: dict[str, dict]) -> str | None:
    """Fichier à mettre à la place de `current`, ou None pour ne rien changer. `candidates` : {fichier: infos libres avec width/height} (l'actuel compris s'il est libre).
    `current_free` : False = photo actuelle non libre (jamais affichée), None = non vérifiée (on la garde sauf si une photo vérifiée la bat).
    Une photo libre n'est remplacée que dans deux cas, et jamais par une photo moins bien cadrée : (1) elle est mal cadrée (en pied ou très large) et l'autre est nettement
    mieux (`MARGIN`) ; (2) elle est vraiment petite (`SMALL`) et l'autre a au moins `GAIN` fois plus de pixels. Plus de pixels seuls ne suffisent pas : une photo
    plus grande peut montrer un visage plus petit."""
    sized = {n: i for n, i in candidates.items() if i.get("width") and i.get("height")}
    if not sized:
        return None
    def score(n: str) -> tuple[float, str]:
        return photo_score(sized[n]["width"], sized[n]["height"]), n
    if current not in sized:
        return max(sized, key=score) if current is None or current_free is False else None
    cur = sized[current]
    cur_crop, cur_px = crop_factor(cur["width"], cur["height"]), cur["width"] * cur["height"]

    def better(n: str) -> bool:
        i = sized[n]
        crop = crop_factor(i["width"], i["height"])
        if n == current or crop < cur_crop:
            return False
        if cur_crop < BAD_CROP and score(n)[0] >= score(current)[0] * MARGIN:
            return True
        return cur_px < SMALL and i["width"] * i["height"] >= GAIN * cur_px
    return max((n for n in sized if better(n)), key=score, default=None)


@dataclass
class PhotoReport:
    players: int = 0                       # joueurs lus
    contested: int = 0                     # joueurs avec au moins deux photos libres à comparer
    changed: int = 0                       # photos remplacées par une meilleure
    filled: int = 0                        # joueurs sans photo qui en reçoivent une
    by_crop: int = 0                       # remplacées surtout parce que l'ancienne cadrait mal (en pied ou large)
    by_resolution: int = 0                 # remplacées surtout pour la définition
    sizes: list[tuple[float, float]] = field(default_factory=list)      # (score avant, score après) des photos remplacées


_IMAGES_TTL = 30 * 86400


def free_sized_images(wp: WikipediaClient, names: list[str]) -> dict[str, dict]:
    """{fichier: infos avec width et height} des fichiers de `names` libres sur Wikipedia anglaise ou Wikimedia Commons (par lots de 50).
    Les réponses sont gardées 30 jours dans `<cache>/imageinfo.json` (fichier absent ou non libre compris : `None`) ; `OPENFOOTBALL_FRESH=1` les relit."""
    path = wp.cache_dir / "imageinfo.json"
    cache: dict[str, list] = {} if os.environ.get("OPENFOOTBALL_FRESH") or not path.exists() else json.loads(path.read_text(encoding="utf-8"))
    now = time.time()
    todo = [n for n in names if n not in cache or now - cache[n][0] > _IMAGES_TTL]
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        data = wp._call({"action": "query", "titles": "|".join(_file_title(n) for n in chunk), "prop": "imageinfo", "iiurlwidth": 300,
                         "iiextmetadatafilter": "LicenseShortName|Artist|NonFree", "iiprop": "url|extmetadata|size", "redirects": 1})
        info = parse_imageinfo(data.get("query", {}), chunk)
        for n in chunk:
            cache[n] = [now, info[n] if n in info and info[n]["free"] else None]
    if todo:
        path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return {n: cache[n][1] for n in names if cache[n][1]}


def best_photos(con: duckdb.DuckDBPyConnection, clients: dict[str, WikipediaClient], titles: dict[int, dict[str, str]], players: list[int], *,
                images: WikipediaClient, dry_run: bool = False, log: Callable[[str], None] = print) -> PhotoReport:
    """Pour chaque joueur qui a un profil : compare la photo actuelle et celles des infobox des pages `titles`, garde la meilleure (voir `choose`)."""
    report = PhotoReport()
    for i in range(0, len(players), CHUNK):
        chunk = players[i:i + CHUNK]
        wanted = {pid: {lang: t for lang, t in titles.get(pid, {}).items() if lang in clients} for pid in chunk}
        pages = {}
        for lang, wp in clients.items():
            todo = sorted({w[lang] for w in wanted.values() if lang in w})
            if todo:
                pages[lang] = dict(zip(todo, _pages(wp, todo, log)))
        current = {r[0]: r[1:] for r in con.execute("SELECT player_id, image_file, image_free FROM player_profile WHERE player_id IN (SELECT unnest(?))"
                                                    " AND NOT (image_file IS NULL AND image_url IS NOT NULL)", [chunk]).fetchall()}      # photo publiée sans nom de fichier (base restaurée) : gardée
        files: dict[int, list[str]] = {}
        for pid, want in wanted.items():
            if pid not in current:
                continue
            names = [current[pid][0]] if current[pid][0] else []
            for lang in PROFILE_ORDER:
                page = pages.get(lang, {}).get(want.get(lang, ""))
                if page is not None and page.exists and (pr := parse_player_profile(page.wikitext or "", lang)) and pr.image_file:
                    names.append(pr.image_file)
            files[pid] = list(dict.fromkeys(names))
        free = free_sized_images(images, sorted({n for names in files.values() for n in names}))
        con.execute("BEGIN")
        try:
            for pid, names in files.items():
                report.players += 1
                cands = {n: free[n] for n in names if n in free}
                report.contested += len(cands) >= 2
                cur, cur_free = current[pid]
                pick = choose(cur, cur_free, cands)
                if pick is None:
                    continue
                if cur is None or cur not in cands:
                    report.filled += cur is None
                    before = 0.0
                else:
                    before = photo_score(cands[cur]["width"], cands[cur]["height"])
                    if crop_factor(cands[cur]["width"], cands[cur]["height"]) < BAD_CROP:
                        report.by_crop += 1
                    else:
                        report.by_resolution += 1
                report.changed += cur is not None
                report.sizes.append((before, photo_score(cands[pick]["width"], cands[pick]["height"])))
                if not dry_run:
                    info = cands[pick]
                    con.execute("UPDATE player_profile SET image_file = ?, image_url = ?, image_page = ?, image_license = ?, image_author = ?, image_free = true,"
                                " image_caption = NULL WHERE player_id = ?", [pick, info["url"], info["page"], info["license"], info["author"], pid])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        log(f"  {min(i + CHUNK, len(players))}/{len(players)} joueurs : {report.contested} avec plusieurs photos, {report.changed} remplacées, {report.filled} comblées")
    return report
