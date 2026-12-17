"""Entraîneurs des clubs : les mandats de la propriété Wikidata « entraîneur » (P286), avec leurs dates de début (P580) et de fin (P582).

Un mandat sans date de début n'est pas gardé (on ne saurait pas le placer dans le temps) ; deux déclarations identiques (même club, même
entraîneur, même début) n'en font qu'un. Les libellés sont ceux de Wikidata, en anglais puis en français.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Callable

import duckdb

from openfootball.countries import demonym_flag, flag_code
from openfootball.enrich import _chunks, _file_title, parse_imageinfo
from openfootball.footballbox import BIG_FIVE
from openfootball.sources.wikidata import club_qids
from openfootball.parse.infobox import parse_managerial, parse_profile
from openfootball.parse.league import article_title

BATCH = 80


def _date(raw: str | None) -> date | None:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", raw or "")
    if not m:
        return None                                    # absent, année négative ou format inattendu
    try:
        return date(int(m.group(1)), max(int(m.group(2)), 1), max(int(m.group(3)), 1))
    except ValueError:
        return None


def parse_coaches(rows: list[dict]) -> dict[tuple[str, str, date], tuple[str, date | None]]:
    """Lignes SPARQL (?club ?coach ?coachLabel ?start ?end) -> {(club_qid, coach_qid, début): (nom, fin)}."""
    out: dict[tuple[str, str, date], tuple[str, date | None]] = {}
    for r in rows:
        start = _date(r.get("start"))
        label = r.get("coachLabel", "")
        if start is None or not label or re.fullmatch(r"Q\d+", label) or not re.search(r"/Q\d+$", r["coach"]):          # sans libellé, le service renvoie le QID lui-même
            continue
        end = _date(r.get("end"))
        if end is not None and end < start:
            end = None                                  # fin antérieure au début : fin ignorée, le mandat reste daté
        key = (r["club"].rsplit("/", 1)[-1], r["coach"].rsplit("/", 1)[-1], start)
        if key in out:
            old = out[key][1]
            end = None if old is None or end is None else max(old, end)             # deux déclarations : on ne ferme le mandat que si les deux le font
        out[key] = (label, end)
    return out


def parse_flags(rows: list[dict]) -> dict[str, str]:
    """Lignes SPARQL (?coach ?sportLabel ?citLabel) -> {coach_qid: code de drapeau} : le pays pour le sport (P1532, « England ») d'abord, la citoyenneté (P27) à défaut."""
    sport: dict[str, str] = {}
    citizen: dict[str, str] = {}
    for r in rows:
        qid = r["coach"].rsplit("/", 1)[-1]
        for label, into in ((r.get("sportLabel"), sport), (r.get("citLabel"), citizen)):
            code = flag_code(label) if label and not re.fullmatch(r"Q\d+", label) else None
            if code and qid not in into:
                into[qid] = code
    return {**citizen, **sport}


def parse_profiles(rows: list[dict]) -> dict[str, tuple]:
    """Lignes SPARQL (?c ?birth ?prec ?placeLabel ?en ?fr) -> {coach_qid: (jour, année, lieu, titre en, titre fr)} ; une valeur déjà lue n'est pas remplacée."""
    out: dict[str, list] = {}
    for r in rows:
        qid = r["c"].rsplit("/", 1)[-1]
        cur = out.setdefault(qid, [None, None, None, None, None])
        d = _date(r.get("birth"))
        try:
            prec = int(float(r.get("prec") or 0))
        except ValueError:
            prec = 0
        if d is not None and cur[0] is None and cur[1] is None:
            if prec >= 11:
                cur[0] = d
            elif prec >= 9:
                cur[1] = d.year
        place = r.get("placeLabel")
        if place and not re.fullmatch(r"Q\d+", place) and cur[2] is None:
            cur[2] = place
        for i, k in ((3, "en"), (4, "fr")):
            if r.get(k) and cur[i] is None:
                cur[i] = r[k]
    return {q: tuple(v) for q, v in out.items()}


def fill_coach_flags(con: duckdb.DuckDBPyConnection, wd, *, log: Callable[[str], None] = print) -> int:
    """Drapeau des mandats qui n'en ont pas (entraîneurs ajoutés d'après les pages de saison notamment) : celui d'un autre mandat du même entraîneur,
    sinon son pays pour le sport ou sa citoyenneté sur Wikidata, sinon la nationalité écrite dans sa description Wikidata. Renvoie le nombre d'entraîneurs qui restent sans drapeau."""
    known = "UPDATE club_coach SET flag = (SELECT max(o.flag) FROM club_coach o WHERE o.coach_qid = club_coach.coach_qid) WHERE flag IS NULL"
    con.execute(known)
    missing = [q for (q,) in con.execute("SELECT DISTINCT coach_qid FROM club_coach WHERE flag IS NULL ORDER BY 1").fetchall()]
    for i in range(0, len(missing), BATCH):
        sparql = ("SELECT ?coach ?sportLabel ?citLabel ?desc WHERE { VALUES ?coach { " + " ".join(f"wd:{q}" for q in missing[i:i + BATCH]) + " } "
                  "OPTIONAL { ?coach wdt:P1532 ?sport } OPTIONAL { ?coach wdt:P27 ?cit } OPTIONAL { ?coach schema:description ?desc FILTER(lang(?desc) = 'en') } "
                  'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr". } }')
        rows = wd.query(sparql)
        described = {r["coach"].rsplit("/", 1)[-1]: f for r in rows if (f := demonym_flag(r.get("desc")))}
        for qid, flag in {**described, **parse_flags(rows)}.items():
            con.execute("UPDATE club_coach SET flag = ? WHERE coach_qid = ? AND flag IS NULL", [flag, qid])
    left = con.execute("SELECT count(DISTINCT coach_qid) FROM club_coach WHERE flag IS NULL").fetchone()[0]
    log(f"  drapeaux d'entraîneurs : {len(missing)} à chercher, {left} sans pays connu")
    return left


def import_coaches(con: duckdb.DuckDBPyConnection, wd, *, log: Callable[[str], None] = print) -> int:
    """Remplace `club_coach` : les mandats de tous les clubs ayant des effectifs et un QID."""
    clubs = {q: cid for cid, q in con.execute("""SELECT c.id, c.wikidata_qid FROM club c WHERE c.wikidata_qid IS NOT NULL
                                                  AND EXISTS (SELECT 1 FROM club_season cs WHERE cs.club_id = c.id) ORDER BY c.id""").fetchall()}
    qids = list(clubs)
    found: dict[tuple[str, str, date], tuple[str, date | None]] = {}
    flags: dict[str, str] = {}
    for i in range(0, len(qids), BATCH):
        chunk = qids[i:i + BATCH]
        sparql = ("SELECT ?club ?coach ?coachLabel ?start ?end ?sportLabel ?citLabel WHERE { VALUES ?club { " + " ".join(f"wd:{q}" for q in chunk) + " } "
                  "?club p:P286 ?st . ?st ps:P286 ?coach . OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end } "
                  "OPTIONAL { ?coach wdt:P1532 ?sport } OPTIONAL { ?coach wdt:P27 ?cit } "
                  'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr". } }')
        rows = wd.query(sparql)
        found.update(parse_coaches(rows))
        flags.update({q: f for q, f in parse_flags(rows).items() if q not in flags})
    if not found:
        log("  entraîneurs : aucun mandat reçu, table inchangée")
        return 0
    coach_qids = sorted({coach for (_, coach, _) in found})
    profiles: dict[str, tuple] = {}
    for i in range(0, len(coach_qids), BATCH):
        chunk = coach_qids[i:i + BATCH]
        sparql = ("SELECT ?c ?birth ?prec ?placeLabel ?en ?fr WHERE { VALUES ?c { " + " ".join(f"wd:{q}" for q in chunk) + " } "
                  "OPTIONAL { ?c p:P569/psv:P569 ?bv . ?bv wikibase:timeValue ?birth ; wikibase:timePrecision ?prec } OPTIONAL { ?c wdt:P19 ?place } "
                  "OPTIONAL { ?ea schema:about ?c ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?en } "
                  "OPTIONAL { ?fa schema:about ?c ; schema:isPartOf <https://fr.wikipedia.org/> ; schema:name ?fr } "
                  'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }')
        try:
            profiles.update(parse_profiles(wd.query(sparql)))
        except Exception as exc:                        # la fiche est un plus : un échec Wikidata ne doit pas faire perdre les mandats
            log(f"  fiches d'entraîneurs : lot ignoré ({exc})")
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM club_coach")
        con.executemany("INSERT INTO club_coach (club_id, coach_qid, coach_name, start_date, end_date, flag) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                        [(clubs[club], coach, name, start, end, flags.get(coach)) for (club, coach, start), (name, end) in found.items() if club in clubs])
        if profiles:
            photos = con.execute("SELECT coach_qid, image_url, image_page, image_license, image_author FROM coach_profile WHERE image_url IS NOT NULL").fetchall()
            con.execute("DELETE FROM coach_profile")
            con.executemany("INSERT INTO coach_profile (coach_qid, birth_date, birth_year, birth_place, wikipedia_en, wikipedia_fr) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                            [(q, *v) for q, v in profiles.items() if q in {c for (_, c, _) in found}])
            for qid, *image in photos:                    # les photos déjà lues restent si leur relecture échoue ensuite
                con.execute("UPDATE coach_profile SET image_url = ?, image_page = ?, image_license = ?, image_author = ? WHERE coach_qid = ?", [*image, qid])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    n = con.execute("SELECT count(*) FROM club_coach").fetchone()[0]
    log(f"  entraîneurs : {n} mandats, {con.execute('SELECT count(DISTINCT club_id) FROM club_coach').fetchone()[0]} clubs sur {len(clubs)}")
    return n


_MANAGER_FIELD = re.compile(r"^\s*\|\s*(?:manager|head[ _]?coach|coach)[ \t]*=[ \t]*[^\n\[]*\[\[([^\]|#]+)(?:\|[^\]]*)?\]\]", re.I | re.M)


def season_managers(con: duckdb.DuckDBPyConnection, wp, *, since: int = 2000, log: Callable[[str], None] = print) -> list[tuple[int, str, str, list[int]]]:
    """Entraîneurs que Wikidata ne rattache pas à un club des cinq grands championnats (Jean Fernandez à Marseille) : le champ « manager » de la page anglaise
    de chaque saison du club. Rend [(club_id, coach_qid, titre de sa page, saisons)] et crée la fiche (`coach_profile`) des inconnus, pour que leur page soit lue."""
    todo = con.execute(f"""SELECT DISTINCT cl.id, cl.wikipedia_title, cl.wikipedia_en_url, s.start_year FROM club_season cs JOIN season s ON s.id = cs.season_id
        JOIN club cl ON cl.id = cs.club_id JOIN competition co ON co.id = cs.competition_id
        WHERE s.start_year >= ? AND co.code IN ({', '.join('?' for _ in BIG_FIVE)}) ORDER BY 2, 4""", [since, *BIG_FIVE]).fetchall()
    found: dict[tuple[int, str], list[int]] = {}
    for i in range(0, len(todo), 200):
        chunk = todo[i:i + 200]
        pages = wp.get_pages([f"{y}–{str(y + 1)[2:]} {article_title(title, url)} season" for _, title, url, y in chunk])
        for (cid, _, _, year), page in zip(chunk, pages):
            if page.exists and page.wikitext and (m := _MANAGER_FIELD.search(page.wikitext)):
                found.setdefault((cid, m[1].strip().replace("_", " ")), []).append(year)
    qids = club_qids(wp, sorted({title for _, title in found})) if found else {}            # titre -> QID, redirections comprises
    known = {(cid, qid) for cid, qid in con.execute("SELECT club_id, coach_qid FROM club_coach").fetchall()}
    out: list[tuple[int, str, str, list[int]]] = []
    for (cid, title), years in found.items():
        qid = qids.get(title)
        if not qid or (cid, qid) in known:
            continue
        con.execute("INSERT INTO coach_profile (coach_qid, wikipedia_en) VALUES (?, ?) ON CONFLICT DO NOTHING", [qid, title])
        out.append((cid, qid, title, sorted(years)))
    log(f"  entraîneurs lus sur les pages de saison, absents de Wikidata pour leur club : {len(out)}")
    return out


def add_season_mandates(con: duckdb.DuckDBPyConnection, found: list[tuple[int, str, str, list[int]]], today: date | None = None) -> int:
    """Mandats des entraîneurs de `season_managers` : les passages de leur propre infobox dans ce club ; à défaut, les saisons où la page du club les cite.
    Les jours ne sont pas connus (1er juillet / 30 juin, 31 décembre pour une seule année) : le site n'affiche que les années. À lancer APRÈS les carrières."""
    today = today or date.today()
    current = today.year if today.month >= 7 else today.year - 1
    added = 0
    for cid, qid, title, years in found:
        names = con.execute("SELECT wikipedia_title, wikipedia_en_url FROM club WHERE id = ?", [cid]).fetchone()
        titles = [names[0], article_title(names[0], names[1])]
        spells = con.execute("""SELECT start_year, end_year, years_raw FROM coach_career WHERE coach_qid = ? AND team_link IN (?, ?)
                                AND coalesce(assistant, FALSE) = FALSE AND start_year IS NOT NULL""", [qid, *titles]).fetchall()
        periods = []
        for start, end, raw in spells:
            if end is None and re.search(r"[–-]\s*$", raw or ""):
                periods.append((date(start, 7, 1), None))
            else:
                last = end or start
                periods.append((date(start, 7 if last > start else 1, 1), date(last, 6, 30) if last > start else date(last, 12, 31)))
        if not periods:
            runs: list[list[int]] = []
            for y in years:
                if runs and y == runs[-1][-1] + 1:
                    runs[-1].append(y)
                else:
                    runs.append([y])
            periods = [(date(r[0], 7, 1), None if r[-1] >= current else date(r[-1] + 1, 6, 30)) for r in runs]
        name = re.sub(r"\s*\([^)]*\)$", "", title)
        for start, end in periods:
            con.execute("INSERT INTO club_coach (club_id, coach_qid, coach_name, start_date, end_date) VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING", [cid, qid, name, start, end])
            added += 1
    return added


def link_career_clubs(con: duckdb.DuckDBPyConnection, wp, *, log: Callable[[str], None] = print) -> int:
    """Aligne `coach_career.team_link` sur `club.wikipedia_title` : l'infobox pointe souvent un titre de redirection (« LOSC Lille », « Paris Saint-Germain FC »)
    alors que le club est connu sous le titre canonique (« Lille OSC », « Paris Saint-Germain F.C. »). Sans cet alignement la carrière n'a ni lien ni logo.
    D'abord le titre de l'URL anglaise du club, puis les redirections de Wikipedia pour les liens restants. Un lien sans club correspondant reste tel quel."""
    known = {t for (t,) in con.execute("SELECT wikipedia_title FROM club WHERE wikipedia_title IS NOT NULL").fetchall()}
    to_club = {article_title(t, u): t for t, u in con.execute("SELECT wikipedia_title, wikipedia_en_url FROM club WHERE wikipedia_title IS NOT NULL").fetchall()}
    loose = [t for (t,) in con.execute("SELECT DISTINCT team_link FROM coach_career WHERE team_link IS NOT NULL").fetchall() if t not in known]
    moves = {t: to_club[t] for t in loose if t in to_club}
    rest = [t for t in loose if t not in moves]
    for chunk in _chunks(rest, 50):
        try:
            q = wp._call({"action": "query", "titles": "|".join(chunk), "redirects": 1})["query"]
        except Exception as exc:                        # un lot perdu laisse ses liens tels quels
            log(f"  redirections de clubs : lot ignoré ({exc})")
            continue
        step = {m["from"]: m["to"] for key in ("normalized", "redirects") for m in q.get(key, [])}
        for t in chunk:
            target = t
            for _ in range(3):
                target = step.get(target, target)
            if target in known:
                moves[t] = target
            elif target in to_club:
                moves[t] = to_club[target]
    for old, new in moves.items():
        con.execute("UPDATE coach_career SET team_link = ? WHERE team_link = ?", [new, old])
    log(f"  liens de clubs alignés sur la base : {len(moves)} titres sur {len(loose)} sans club")
    return len(moves)


def import_coach_careers(con: duckdb.DuckDBPyConnection, wp, *, log: Callable[[str], None] = print) -> int:
    """Remplace `coach_career` : l'infobox (« Teams managed ») de la page anglaise de chaque entraîneur qui en a une (`coach_profile.wikipedia_en`).
    Une page qui n'a pas d'infobox de carrière d'entraîneur ne donne aucune ligne ; un échec de lecture laisse la table inchangée."""
    titles = {t: q for q, t in con.execute("SELECT coach_qid, wikipedia_en FROM coach_profile WHERE wikipedia_en IS NOT NULL").fetchall()}
    if not titles:
        log("  carrières d'entraîneurs : aucune page à lire")
        return 0
    rows: list[tuple] = []
    images: dict[str, list[str]] = {}                 # nom du fichier d'infobox -> entraîneurs
    todo = list(titles)
    for i in range(0, len(todo), 200):
        for page in wp.get_pages(todo[i:i + 200]):
            if not page.exists or not page.wikitext:
                continue
            profile = parse_profile(page.wikitext)
            if profile and profile.image_file:
                images.setdefault(profile.image_file, []).append(titles[page.title])
            for sp in parse_managerial(page.wikitext):
                rows.append((titles[page.title], sp.seq, sp.start_year, sp.end_year, sp.years_raw, sp.team_name, sp.team_link, sp.assistant))
        log(f"  {min(i + 200, len(todo))}/{len(todo)} pages d'entraîneurs lues")
    if not rows:
        log("  carrières d'entraîneurs : aucune ligne lue, table inchangée")
        return 0
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM coach_career")
        con.executemany("INSERT INTO coach_career VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING", rows)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    log(f"  carrières d'entraîneurs : {len(rows)} lignes pour {len({r[0] for r in rows})} entraîneurs")
    link_career_clubs(con, wp, log=log)
    log(f"  mandats terminés d'après la fiche de l'entraîneur : {close_ended_mandates(con)}")
    if images:
        try:                                            # les photos sont un plus : leur échec ne doit pas faire sauter la suite du passage
            log(f"  photos d'entraîneurs : {_coach_photos(con, wp, images)}")
        except Exception as exc:
            log(f"  photos d'entraîneurs incomplètes : {exc}")
    return len(rows)


def _coach_photos(con: duckdb.DuckDBPyConnection, wp, images: dict[str, list[str]]) -> int:
    """Miniature, page, licence et auteur des photos d'infobox ; une licence non libre n'est pas gardée."""
    done = 0
    for chunk in _chunks(sorted(images), 20):            # au-delà, l'adresse de la requête devient trop longue (réponse non-JSON)
        data = wp._call({"action": "query", "titles": "|".join(_file_title(n) for n in chunk), "prop": "imageinfo", "iiurlwidth": 300,
                         "iiextmetadatafilter": "LicenseShortName|Artist|NonFree", "iiprop": "url|extmetadata", "redirects": 1})
        for name, r in parse_imageinfo(data.get("query", {}), chunk).items():
            if r["free"] and r["url"]:
                for qid in images[name]:
                    con.execute("UPDATE coach_profile SET image_url = ?, image_page = ?, image_license = ?, image_author = ? WHERE coach_qid = ?",
                                [r["url"], r["page"], r["license"], r["author"], qid])
                    done += 1
    return done


def close_ended_mandates(con: duckdb.DuckDBPyConnection, today: date | None = None) -> int:
    """Wikidata oublie souvent la date de fin (Arbeloa restait « entraîneur du Real Madrid »). Un mandat sans fin est fermé quand la carrière de l'infobox
    montre que l'entraîneur a quitté ce club : au moins un passage d'entraîneur principal finissant l'année du début du mandat ou après, et aucun passage en cours.
    Le jour n'est pas connu : 30 juin de l'année de fin, borné entre le début du mandat et aujourd'hui (le site n'affiche que l'année)."""
    today = today or date.today()
    titles: dict[int, set[str]] = {}
    for cid, title, url in con.execute("SELECT id, wikipedia_title, wikipedia_en_url FROM club").fetchall():
        if title:
            titles[cid] = {title, article_title(title, url)}
    career: dict[str, list[tuple[str, int | None]]] = {}
    for qid, link, end in con.execute("SELECT coach_qid, team_link, end_year FROM coach_career WHERE team_link IS NOT NULL AND coalesce(assistant, FALSE) = FALSE").fetchall():
        career.setdefault(qid, []).append((link, end))
    closed = 0
    for cid, qid, start in con.execute("SELECT club_id, coach_qid, start_date FROM club_coach WHERE end_date IS NULL").fetchall():
        spells = [end for link, end in career.get(qid, []) if link in titles.get(cid, ())]
        if not spells or any(end is None for end in spells) or max(spells) < start.year:
            continue
        end = max(start, min(date(max(spells), 6, 30), today))
        con.execute("UPDATE club_coach SET end_date = ? WHERE club_id = ? AND coach_qid = ? AND start_date = ?", [end, cid, qid, start])
        closed += 1
    return closed
