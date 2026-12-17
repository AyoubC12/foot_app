"""Résultats de la saison EN COURS des trois coupes d'Europe (Ligue des champions, Ligue Europa, Ligue Conférence), lus sur les pages Wikipedia
« phase de ligue » et « phase à élimination » (encadrés de match). OpenFootball ne les donne qu'une fois la saison avancée ou terminée.

Les matchs d'une coupe-saison sont remplacés d'un bloc, seulement si les pages donnent au moins autant de scores que ce que la base a déjà : une page vide ou
cassée ne fait jamais perdre de résultats. Les buteurs ne sont écrits que si leur nombre redonne le score ; les journées à venir sont gardées sans score.
"""
from __future__ import annotations

import re
from typing import Callable

import duckdb

from openfootball.footballbox import Box, parse_boxes
from openfootball.matches import _club_index, current_start_year, resolve_club, season_label
from openfootball.sources.wikidata import club_qids

CUPS = {"UEFA-CL": "UEFA Champions League", "UEFA-EL": "UEFA Europa League", "UEFA-ECL": "UEFA Conference League"}
_HEADING = re.compile(r"^(={2,4})[ \t]*(.*?)[ \t]*\1[ \t]*$", re.M)
# Titre de section de niveau 2 de la page à élimination -> nom de tour utilisé partout ailleurs.
_KNOCKOUT = (("play-off", "Playoffs"), ("round of 16", "Finals, Round of 16"), ("quarter", "Finals, Quarterfinals"),
             ("semi", "Finals, Semifinals"), ("final", "Finals, Final"))


def rounds_of(wikitext: str, part: str) -> list[tuple[str, Box]]:
    """(tour, encadré) dans l'ordre de la page. `part` : « league phase » ou « knockout phase »."""
    cuts = [(m.start(), len(m[1]), m[2]) for m in _HEADING.finditer(wikitext)]
    out: list[tuple[str, Box]] = []
    stage = ""
    for i, (start, level, title) in enumerate(cuts):
        low = title.lower()
        if part == "league phase":
            day = re.fullmatch(r"matchday (\d+)", low)
            stage = f"League, Matchday {day[1]}" if day else ""
        elif level == 2:
            stage = next((name for key, name in _KNOCKOUT if key in low), "")
        if stage:
            end = cuts[i + 1][0] if i + 1 < len(cuts) else len(wikitext)
            out += [(stage, box) for box in parse_boxes(wikitext[start:end])]
    return [(r, b) for r, b in out if b.team1[1] and b.team2[1] and not re.search(r"winner|loser|\btbd\b|to be", f"{b.team1[1]} {b.team2[1]}", re.I)]


def import_uefa_results(con: duckdb.DuckDBPyConnection, wp, *, year: int | None = None, qids: Callable = club_qids,
                        log: Callable[[str], None] = print) -> dict[str, int]:
    """Matchs de la saison `year` (défaut : en cours) des trois coupes. Renvoie le nombre de matchs avec score écrits par coupe."""
    year = year or current_start_year()
    label = season_label(year)
    span = f"{year}–{(year + 1) % 100:02d}"
    done: dict[str, int] = {}
    for code, name in CUPS.items():
        parts = ("league phase", "knockout phase")
        found: list[tuple[str, Box]] = []
        for page, part in zip(wp.get_pages([f"{span} {name} {part}" for part in parts]), parts):
            if page.exists and page.wikitext:
                found += rounds_of(page.wikitext, part)
        scored = sum(b.ft is not None for _, b in found)
        had = con.execute("SELECT count(ft_home) FROM match WHERE competition_code = ? AND season_label = ?", [code, label]).fetchone()[0]
        if not found or scored < had:
            log(f"  {code} {label} : {scored} scores lus pour {had} déjà en base, rien n'est remplacé")
            continue
        # club : d'abord par l'identifiant Wikidata de la page liée, sinon par le nom parmi les participants
        links = sorted({t[0] for _, b in found for t in (b.team1, b.team2) if t[0]})
        by_link = qids(wp, links) if links else {}
        ours = {q: cid for cid, q in con.execute("SELECT id, wikidata_qid FROM club WHERE wikidata_qid IS NOT NULL").fetchall()}
        index = _club_index(con, code, label)

        def club(team: tuple[str | None, str]) -> int | None:
            return ours.get(by_link.get(team[0] or "")) or resolve_club(index, team[1])

        con.execute("BEGIN")
        try:
            old = "SELECT id FROM match WHERE competition_code = ? AND season_label = ?"
            for table in ("match_goal", "match_card", "match_lineup"):
                con.execute(f"DELETE FROM {table} WHERE match_id IN ({old})", [code, label])
            con.execute("DELETE FROM match WHERE competition_code = ? AND season_label = ?", [code, label])
            next_id = con.execute("SELECT coalesce(max(id), 0) + 1 FROM match").fetchone()[0]
            for mid, (stage, box) in enumerate(found, next_id):
                home, away = box.ft if box.ft else (None, None)
                con.execute("""INSERT INTO match (id, competition_code, season_label, round, match_date, home_name, away_name, home_club_id, away_club_id,
                                                  ft_home, ft_away, attendance, referee, source_ref)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            [mid, code, label, stage, box.day, box.team1[1], box.team2[1], club(box.team1), club(box.team2), home, away,
                             box.attendance, box.referee, f"wikipedia:{span} {name}"])
                if box.ft and box.goals and (sum(g.side == "home" for g in box.goals), sum(g.side == "away" for g in box.goals)) == box.ft:
                    for seq, g in enumerate(box.goals, 1):
                        con.execute("INSERT INTO match_goal (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, g.side, g.player, g.minute, g.kind])
                for seq, (side, player, minute, kind) in enumerate(box.cards, 1):
                    con.execute("INSERT INTO match_card (match_id, seq, side, player_name, minute, kind) VALUES (?,?,?,?,?,?)", [mid, seq, side, player, minute, kind])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        done[code] = scored
        unknown = con.execute("SELECT count(*) FROM match WHERE competition_code = ? AND season_label = ? AND (home_club_id IS NULL OR away_club_id IS NULL)", [code, label]).fetchone()[0]
        log(f"  {code} {label} : {len(found)} matchs, {scored} avec score, {unknown} avec un club non reconnu")
    return done
