"""Point d'entrée `openfootball`. Sous-commande actuelle : `probe` (M0, SPEC §10)."""
from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date
from collections import Counter
from pathlib import Path

from openfootball.audit import run_audit
from openfootball.backfill import fill_gaps_from_history, run_backfill
from openfootball.selection import import_selection, import_selectors
from openfootball.coaches import import_coach_careers, season_managers, add_season_mandates, fill_coach_flags, import_coaches
from openfootball.oftxt import import_domestic, import_txt_repos
from openfootball.playersdata import import_players
from openfootball.wikiresults import LEAGUES as WIKI_LEAGUES, import_wikipedia_results
from openfootball.uefaresults import import_uefa_results
from openfootball.tournaments import import_tournament_history
from openfootball.history import CUPS as NATIONAL_CUPS, import_cup_seasons, import_tournament_squads
from openfootball.footballbox import BIG_FIVE, PRIORITY_CLUBS, import_club_boxes
from openfootball.matches import OpenFootballClient, current_start_year, drop_cancelled_fixtures, import_full, import_leagues, import_tournaments, link_match_players, purge_unseen
from openfootball.checks import run_checks
from openfootball.db import connect, migrate
from openfootball.enrich import add_career_clubs, check_images, enrich_edition_logos, enrich_club_facts, enrich_player_ids, enrich_match_competition_logos, fill_shirt_numbers, enrich_player_photos, enrich_birth_dates, enrich_career_clubs, enrich_context_labels, enrich_league_logos, enrich_logos, enrich_wiki_links
from openfootball.progress import build_progress
from openfootball.world_clubs import import_world_clubs, purge_non_clubs
from openfootball.careers import import_profiles, import_careers, import_careers_by_qid, prune_after_career_end
from openfootball.best_photo import best_photos
from openfootball.careers_i18n import import_careers_i18n, scope_titles, select_players as select_i18n_players
from openfootball.parse.infobox_i18n import LANGS as INFOBOX_LANGS
from openfootball.schema_doc import build_schema_doc
from openfootball.ratings import compute_ratings
from openfootball.valuation import compute_values, import_sitelinks, import_uefa_ranking
from openfootball.awards import import_awards, import_ballon_dor
from openfootball.clubstats import import_club_stats
from openfootball.deductions import import_deductions
from openfootball.transferlists import CATEGORIES as TRANSFER_CATEGORIES, consolidate_movements, import_transfer_lists
from openfootball.topscorers import import_top_scorers
from openfootball.nationals import import_national_titles
from openfootball.teams import import_national_teams
from openfootball.brands import import_brands
from openfootball.honours import drop_vacant, ensure_cups, fill_uefa_cup_winners, fill_winners_from_wikipedia, import_winners, relink_winner_clubs, resolve_competition_qids
from openfootball.reconstruct import reconstruct, reconstruct_from_careers
from openfootball.stats import COUNTRIES, StatsClient, clean_contradicted_goals, clean_implausible_apps, clean_implausible_goals, import_stats, link_later_mentions, OTHER_LANGS, other_titles, select_active_players, select_all_players, select_players, select_priority_players, select_without_stats
from openfootball.transfers import mark_moves_from_careers, apply_transfers, drop_stale_current_rows, drop_summer_departures, drop_unlisted_departures
from openfootball.reconcile import (apply_player_aliases, clean_player_names, drop_impossible_births, merge_split_players, remove_orphan_players, merge_squad_duplicates, normalize_player_names, reconcile_by_infobox, reconcile_by_name,
                                    reconcile_by_wikidata, reconcile_players, detach_club_redirects, remove_non_players, purge_misplaced_squads, split_implausible_stays)
from openfootball.export import export_all, pack, verify_continuity
from openfootball.scopes import load_scopes
from openfootball.store import FreezeRefused, SeasonFrozen, freeze
from openfootball.parse.league import league_teams, season_label
from openfootball.parse.squad import is_excluded_section, parse_squad
from openfootball.parse.squad_i18n import PARSERS
from openfootball.sources.wikidata import WikidataClient, club_qids, season_articles
from openfootball.sources.wikipedia import WikipediaClient, WikipediaError

LEAGUE_CHOICES = sorted({sc.code for sc in load_scopes()} | {sc.competition_code for sc in load_scopes()})   # pays (toutes ses divisions) ou compétition
LEAGUES = {sc.competition_code: sc.competition_en for sc in load_scopes()}      # un fichier scopes/*.toml par championnat


def expected_teams(code: str, year: int) -> int:
    """Taille du championnat : la Ligue 1 est passée à 18 clubs en 2023–24."""
    return 18 if code == "FRA" and year >= 2023 else 20


MIN_PLAYERS = 11          # SPEC §4, invariant 6


def classify(page, entries) -> str:
    """missing | no_squad | implausible | ok  (jamais d'hypothèse sur un échec réseau)."""
    if not page.exists:
        return "missing"
    if not entries:
        return "no_squad"
    main = [e for e in entries if not is_excluded_section(e.section)]
    if len(main) < MIN_PLAYERS or not any(e.position == "GK" for e in main):
        return "implausible"
    return "ok"


def probe(args: argparse.Namespace) -> int:
    client = WikipediaClient(args.cache)
    leagues = {k: v for k, v in LEAGUES.items() if not args.league or k in args.league or k.split("-")[0] in args.league}
    years = range(args.first, args.last + 1)

    league_titles = [(c, y, f"{season_label(y)} {name}") for c, name in leagues.items() for y in years]
    league_pages = client.get_pages([t for _, _, t in league_titles])
    todo, anomalies = [], []
    for (code, year, title), page in zip(league_titles, league_pages):
        want = expected_teams(code, year)
        teams = league_teams(page.wikitext or "", want) if page.exists else []
        if len(teams) != want:
            anomalies.append({"league": code, "season": season_label(year),
                              "title": title, "teams_found": len(teams), "expected": want, "exists": page.exists})
        todo += [(code, year, t, f"{season_label(year)} {t} season") for t in teams]

    pages = client.get_pages([t for *_, t in todo])
    rows = []
    for (code, year, club, title), page in zip(todo, pages):
        entries = parse_squad(page.wikitext) if page.exists else []
        main = [e for e in entries if not is_excluded_section(e.section)]
        rows.append({
            "league": code, "season": season_label(year), "club": club, "title": title,
            "status": classify(page, entries), "entries": len(main),
            "gk": sum(1 for e in main if e.position == "GK"),
            "unknown_pos": sum(1 for e in main if e.position is None),
            "fmt": sorted({e.fmt for e in main}), "revid": page.revid,
        })

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"rows": rows, "anomalies": anomalies}, ensure_ascii=False, indent=1))
    report(rows, anomalies)
    print(f"\nDétail : {out}")
    return 0


def report(rows: list[dict], anomalies: list[dict]) -> None:
    total = len(rows)
    by = Counter(r["status"] for r in rows)
    print(f"\n=== {total} club-saisons ===")
    for s in ("ok", "implausible", "no_squad", "missing"):
        print(f"  {s:12}{by[s]:6}  {100 * by[s] / max(total, 1):5.1f} %")
    print(f"  postes inconnus (joueurs): {sum(r['unknown_pos'] for r in rows)}")
    print("\n--- par championnat / statut ---")
    for lg in sorted({r["league"] for r in rows}):
        c = Counter(r["status"] for r in rows if r["league"] == lg)
        print(f"  {lg}: " + ", ".join(f"{s}={c[s]}" for s in ("ok", "implausible", "no_squad", "missing")))
    print("\n--- par saison (ok / total) ---")
    seasons = sorted({r["season"] for r in rows})
    print("  " + "  ".join(f"{s[2:4]}:{sum(1 for r in rows if r['season'] == s and r['status'] == 'ok')}/"
                           f"{sum(1 for r in rows if r['season'] == s)}" for s in seasons))
    print("\n--- format ---")
    print("  ", Counter(f for r in rows for f in r["fmt"]).most_common())
    if anomalies:
        print(f"\n!!! {len(anomalies)} énumérations de championnat anormales (≠ effectif attendu) :")
        for a in anomalies:
            print("  ", a)


def _year(iso: str | None) -> int | None:
    return int(iso[:4]) if iso and iso[:4].lstrip("-").isdigit() else None


def probe_wikidata(args: argparse.Namespace) -> int:
    """Pour chaque club-saison NON ok du sondage Wikipedia : joueurs P54 datés (Wikidata)
    et pages « saison du club » dans d'autres langues. Mesure seulement, n'écrit pas de données."""
    rows = json.loads(Path(args.probe).read_text(encoding="utf-8"))["rows"]
    gaps = [r for r in rows if r["status"] != "ok"]
    wp, wd = WikipediaClient(args.cache), WikidataClient(args.wd_cache)
    clubs = sorted({r["club"] for r in gaps})
    qids = club_qids(wp, clubs)
    per_club: dict[str, dict] = {}
    for i, club in enumerate(clubs, 1):
        qid = qids.get(club)
        if not qid:
            per_club[club] = {"qid": None}
            continue
        spells = []
        for b in wd.career_rows(qid):
            spells.append((b["player"], _year(b.get("start")), _year(b.get("end"))))
        langs: dict[int, set[str]] = {}
        for b in wd.season_items(qid):
            art, y = b.get("article"), _year(b.get("start"))
            if art and y:
                langs.setdefault(y, set()).add(art.split("//")[1].split(".")[0])
        per_club[club] = {"qid": qid, "spells": spells, "langs": langs}
        if i % 10 == 0:
            print(f"  {i}/{len(clubs)} clubs", flush=True)

    out = []
    for r in gaps:
        info = per_club[r["club"]]
        y = int(r["season"][:4])
        strict = open_ended = 0
        if info.get("qid"):
            players_strict, players_open = set(), set()
            for pl, sy, ey in info["spells"]:
                if sy is None:
                    continue
                if ey is not None and sy <= y and ey >= y + 1:
                    players_strict.add(pl)
                elif ey is None and sy <= y:
                    players_open.add(pl)
            strict, open_ended = len(players_strict), len(players_open - players_strict)
        other = sorted(info.get("langs", {}).get(y, set()) - {"en"}) if info.get("qid") else []
        out.append({**{k: r[k] for k in ("league", "season", "club", "status")},
                    "qid": info.get("qid"), "p54_strict": strict, "p54_open": open_ended,
                    "other_langs": other})
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1))

    n = len(out)
    f = lambda c: f"{c:4} ({100 * c / n:4.1f} %)"
    print(f"\n=== {n} club-saisons en trou (hors ok) ===")
    print("  club sans QID Wikidata        ", f(sum(1 for o in out if not o["qid"])))
    print("  P54 strict >= 11 joueurs      ", f(sum(1 for o in out if o["p54_strict"] >= 11)))
    print("  P54 strict+ouverts >= 11      ", f(sum(1 for o in out if o["p54_strict"] + o["p54_open"] >= 11)))
    print("  page saison dans une autre langue", f(sum(1 for o in out if o["other_langs"])))
    cover = sum(1 for o in out if o["other_langs"] or o["p54_strict"] + o["p54_open"] >= 11)
    print("  au moins une des deux pistes  ", f(cover))
    print("  aucune piste                  ", f(n - cover))
    from collections import Counter
    print("  langues:", Counter(l for o in out for l in o["other_langs"]).most_common(8))
    print("  par statut du trou:", {st: (sum(1 for o in out if o["status"] == st),
          sum(1 for o in out if o["status"] == st and (o["other_langs"] or o["p54_strict"] + o["p54_open"] >= 11)))
          for st in ("missing", "no_squad", "implausible")}, "(total, avec piste)")
    return 0


def probe_langs(args: argparse.Namespace) -> int:
    """Pour les trous du sondage EN : tente les pages fr/it et mesure le gain réel."""
    rows = json.loads(Path(args.probe).read_text(encoding="utf-8"))["rows"]
    gaps = [r for r in rows if r["status"] != "ok"]
    wp, wd = WikipediaClient(args.cache), WikidataClient(args.wd_cache)
    qids = club_qids(wp, sorted({r["club"] for r in gaps}))
    arts = {c: season_articles(wd.season_items(q)) for c, q in qids.items() if q}
    clients = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in PARSERS}
    res = []
    for lang, parse in PARSERS.items():
        todo = [(r, arts.get(r["club"], {}).get((int(r["season"][:4]), lang))) for r in gaps]
        todo = [(r, t) for r, t in todo if t]
        for (r, t), page in zip(todo, clients[lang].get_pages([t for _, t in todo])):
            entries = parse(page.wikitext) if page.exists else []
            res.append({**{k: r[k] for k in ("league", "season", "club", "status")}, "lang": lang,
                        "title": t, "result": classify(page, entries), "entries": len(entries),
                        "revid": page.revid})
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    key = lambda r: (r["league"], r["season"], r["club"])
    best = {}
    for r in res:
        if r["result"] == "ok":
            best.setdefault(key(r), r["lang"])
    n = len(gaps)
    print(f"\n=== {n} trous du sondage anglais ===")
    for lang in PARSERS:
        sub = [r for r in res if r["lang"] == lang]
        print(f"  {lang}: pages tentées {len(sub):3} | ok {sum(1 for r in sub if r['result'] == 'ok'):3} | "
              + ", ".join(f"{k}={sum(1 for r in sub if r['result'] == k)}" for k in ("implausible", "no_squad", "missing")))
    print(f"  récupérés (au moins une langue ok): {len(best)} / {n}  ({100 * len(best) / n:.1f} %)")
    print(f"  trous restants: {n - len(best)}")
    ok_en = sum(1 for r in rows if r["status"] == "ok")
    print(f"  => couverture attestée: {ok_en + len(best)} / {len(rows)}  ({100 * (ok_en + len(best)) / len(rows):.1f} %)")
    left = [r for r in gaps if key(r) not in best]
    print("  restants par championnat:", dict(Counter(r["league"] for r in left)))
    return 0


DB_DEFAULT = "data/work/openfootball.duckdb"


def _season_id(con, year: int) -> int:
    row = con.execute("SELECT id FROM season WHERE start_year = ?", [year]).fetchone()
    if row is None:
        raise SystemExit(f"saison {year} absente : lancer d'abord `backfill --season {year}`")
    return row[0]


def snapshot_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    langs = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in PARSERS}
    try:
        res = fill_gaps_from_history(con, load_scopes(args.league), args.season, wp=WikipediaClient(args.cache), lang_clients=langs, wd=WikidataClient(args.wd_cache))
    except SeasonFrozen as exc:
        raise SystemExit(f"refusé : {exc}")
    print(f"snapshot {args.season} : {sum(1 for r in res if r.lang)}/{len(res)} effectifs manquants remplis")
    return 0


def backfill_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    wp = WikipediaClient(args.cache)
    langs = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in PARSERS}
    try:
        res = run_backfill(con, load_scopes(args.league), args.season, wp=wp, lang_clients=langs,
                           wd=WikidataClient(args.wd_cache), qid_lookup=lambda ts: club_qids(wp, ts), current=args.open)
    except SeasonFrozen as exc:
        raise SystemExit(f"refusé : {exc}")
    if args.open:                                     # saison courante : « en cours », mise à jour au fil du mercato
        con.execute("UPDATE season SET status = 'open' WHERE start_year = ? AND status = 'backfill'", [args.season])
    gaps = [r for r in res if r.lang is None]
    print(f"\n=== backfill {args.season}/{str(args.season + 1)[2:]} : {len(res) - len(gaps)}/{len(res)} effectifs attestés ===")
    print("  par langue:", dict(Counter(r.lang for r in res if r.lang)))
    for r in gaps:
        print(f"  TROU {r.league} {r.club}")
    if gaps:
        print("  -> à valider un par un avec `known-gap` (D2) avant `freeze`.")
    return 0


def uefa_cmd(args: argparse.Namespace) -> int:
    """Participants de la Ligue des champions (phase de groupes / de ligue) et effectif des clubs pas encore couverts."""
    from openfootball.uefa import CUPS, run_cup
    con = connect(args.db)
    migrate(con)
    wp = WikipediaClient(args.cache)
    langs = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in PARSERS}
    wd = WikidataClient(args.wd_cache)
    for year in args.season:
        print(f"=== {CUPS[args.cup].page} {year}/{str(year + 1)[2:]} ===")
        try:
            res = run_cup(con, CUPS[args.cup], year, wp=wp, lang_clients=langs, wd=wd, qid_lookup=lambda ts: club_qids(wp, ts))
        except SeasonFrozen as exc:
            raise SystemExit(f"refusé : {exc}")
        except Exception as exc:                  # exécution longue sans surveillance : on note la saison en échec et on continue
            print(f"  ECHEC saison {year}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        gaps = [r for r in res if r.lang is None]
        print(f"  {len(res) - len(gaps)}/{len(res)} nouveaux clubs avec effectif ; {len(gaps)} sans effectif")
    # Une fois toutes les saisons lues (les championnats nationaux existent), on les complète : tous les clubs, avec ou sans effectif.
    from openfootball.uefa import fill_national_leagues
    for year in args.season:
        print(f"=== Championnats nationaux {year}/{str(year + 1)[2:]} ===")
        try:
            n = fill_national_leagues(con, year, wp=wp, qid_lookup=lambda ts: club_qids(wp, ts))
        except SeasonFrozen as exc:
            raise SystemExit(f"refusé : {exc}")
        except Exception as exc:
            print(f"  ECHEC saison {year}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        print(f"  {n} nouveaux clubs-saisons listés (sans effectif)")
    return 0


def continental_cmd(args: argparse.Namespace) -> int:
    """Participants (phase de groupes ou de ligue) de la Copa Libertadores, de la Ligue des champions CAF ou AFC : liste seulement."""
    from openfootball.continental import CUPS, run_cup as run_cup_continental
    con = connect(args.db)
    migrate(con)
    wp = WikipediaClient(args.cache)
    if args.squads:                                   # effectifs des clubs participants (au lieu de la liste des participants)
        from openfootball.continental import run_squads
        langs = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in PARSERS}
        wd = WikidataClient(args.wd_cache)
        for year in args.season:
            print(f"=== Coupes continentales : effectifs {year}/{str(year + 1)[2:]} ===")
            try:
                res = run_squads(con, year, wp=wp, lang_clients=langs, wd=wd, qid_lookup=lambda ts: club_qids(wp, ts))
            except SeasonFrozen as exc:
                raise SystemExit(f"refusé : {exc}")
            except Exception as exc:
                print(f"  ECHEC saison {year}: {type(exc).__name__}: {str(exc)[:120]}")
                continue
            gaps = [r for r in res if r.lang is None]
            print(f"  {len(res) - len(gaps)}/{len(res)} clubs avec effectif ; {len(gaps)} sans effectif")
        return 0
    for key in args.cup:
        cup = CUPS[key]
        for year in args.season:
            try:
                n = run_cup_continental(con, cup, year, wp=wp, qid_lookup=lambda ts: club_qids(wp, ts))
            except SeasonFrozen as exc:
                raise SystemExit(f"refusé : {exc}")
            except Exception as exc:                  # exécution longue : on note l'édition en échec et on continue
                print(f"{cup.name_en} {year}/{str(year + 1)[2:]} : ECHEC {type(exc).__name__}: {str(exc)[:140]}")
                continue
            print(f"{cup.name_en} {year}/{str(year + 1)[2:]} : {n} participants")
    return 0


def complete_clubs_cmd(args: argparse.Namespace) -> int:
    """Lit l'effectif de TOUTES les saisons en première division des clubs étrangers déjà vus en coupe d'Europe."""
    from openfootball.uefa import complete_national_clubs
    con = connect(args.db)
    migrate(con)
    wp = WikipediaClient(args.cache)
    langs = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in PARSERS}
    wd = WikidataClient(args.wd_cache)
    for year in args.season:
        print(f"=== Clubs européens à compléter {year}/{str(year + 1)[2:]} ===")
        try:
            res = complete_national_clubs(con, year, wp=wp, lang_clients=langs, wd=wd, qid_lookup=lambda ts: club_qids(wp, ts), refresh=args.refresh, unseen=args.unseen)
        except SeasonFrozen as exc:
            raise SystemExit(f"refusé : {exc}")
        except Exception as exc:
            print(f"  ECHEC saison {year}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        gaps = [r for r in res if r.lang is None]
        print(f"  {len(res) - len(gaps)}/{len(res)} nouveaux clubs avec effectif ; {len(gaps)} sans effectif")
    return 0


def status_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    sid = _season_id(con, args.season)
    st = con.execute("SELECT label, status, content_hash FROM season WHERE id = ?", [sid]).fetchone()
    print(f"saison {st[0]} : {st[1]}" + (f" (empreinte {st[2][:12]}…)" if st[2] else ""))
    for code, n, players in con.execute("""
            SELECT co.code, count(DISTINCT cs.id), count(pcs.id) FROM club_season cs
            JOIN competition co ON co.id = cs.competition_id
            LEFT JOIN player_club_season pcs ON pcs.club_season_id = cs.id
            WHERE cs.season_id = ? GROUP BY co.code ORDER BY co.code""", [sid]).fetchall():
        print(f"  {code}: {n} clubs, {players} joueurs")
    probs = run_checks(con, sid)
    for p in probs:
        print(f"  [{p.severity}] {p.check} — {p.scope}: {p.detail}")
    print(f"{sum(1 for p in probs if p.severity == 'blocking')} bloquant(s), "
          f"{sum(1 for p in probs if p.severity == 'warning')} avertissement(s)")
    return 0


def audit_cmd(args: argparse.Namespace) -> int:
    """Contrôles de cohérence sur toute la base ; code de sortie 1 s'il y a un problème bloquant (ou un avertissement avec --strict)."""
    con = connect(args.db)
    probs = run_audit(con)
    for p in probs:
        print(f"  [{p.severity}] {p.check} — {p.scope}: {p.detail}")
    blocking = sum(1 for p in probs if p.severity == "blocking")
    print(f"{blocking} bloquant(s), {len(probs) - blocking} avertissement(s)")
    return 1 if blocking or (args.strict and probs) else 0


def known_gap_cmd(args: argparse.Namespace) -> int:
    """Valide explicitement des trous (D2). Ne touche qu'aux club-saisons SANS effectif attesté."""
    con = connect(args.db)
    migrate(con)
    sid = _season_id(con, args.season)
    empty = con.execute("""
        SELECT cs.id, c.wikipedia_title FROM club_season cs JOIN club c ON c.id = cs.club_id
        WHERE cs.season_id = ? AND NOT EXISTS (SELECT 1 FROM player_club_season p WHERE p.club_season_id = cs.id)
          AND NOT EXISTS (SELECT 1 FROM known_gap k WHERE k.club_season_id = cs.id)""", [sid]).fetchall()
    wanted = [(i, t) for i, t in empty if args.all_unresolved or t in (args.club or [])]
    unknown = set(args.club or []) - {t for _, t in empty}
    if unknown:
        raise SystemExit(f"pas un trou ouvert pour cette saison : {sorted(unknown)}")
    for i, t in wanted:
        con.execute("INSERT INTO known_gap VALUES (?, ?, now())", [i, args.reason])
        print(f"  trou validé : {t}")
    print(f"{len(wanted)} trou(s) validé(s) — motif : {args.reason}")
    return 0


def freeze_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    sid = _season_id(con, args.season)
    try:
        digest = freeze(con, sid)
    except FreezeRefused as exc:
        print("GEL REFUSÉ :")
        for p in exc.problems:
            print(f"  [{p.severity}] {p.check} — {p.scope}: {p.detail}")
        return 1
    except SeasonFrozen as exc:
        raise SystemExit(f"refusé : {exc}")
    print(f"saison {args.season} figée. Empreinte {digest}")
    return 0


def export_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    m = export_all(con, args.out)
    n = sum(len(s["files"]) for s in m["seasons"].values()) + len(m["tables"])
    print(f"{n} fichiers Parquet + manifest.json dans {args.out}")
    for label, s in m["seasons"].items():
        c = s["coverage"]
        print(f"  {label} [{s['status']}] {c['with_squad']}/{c['club_seasons']} effectifs, {c['known_gaps']} trou(s)")
    if args.previous:
        errors = verify_continuity(m, json.loads(Path(args.previous).read_text(encoding="utf-8")))
        if errors:
            print("CONTINUITÉ ROMPUE avec la release précédente :")
            for e in errors:
                print("  ", e)
            return 1
        print("continuité OK avec la release précédente")
    if args.archive:
        print(f"archive de release : {pack(args.out, args.archive)}")
    return 0


def verify_release_cmd(args: argparse.Namespace) -> int:
    errors = verify_continuity(json.loads(Path(args.new).read_text(encoding="utf-8")),
                               json.loads(Path(args.previous).read_text(encoding="utf-8")))
    for e in errors:
        print("ERREUR", e)
    print("continuité OK" if not errors else f"{len(errors)} violation(s)")
    return 1 if errors else 0


def reconcile_cmd(args: argparse.Namespace) -> int:
    """Résout les liens Wikipedia des joueurs en QID Wikidata et fusionne les doublons inter-langues."""
    con = connect(args.db)
    migrate(con)
    clients = {l: WikipediaClient(f"cache/wikipedia_{l}", lang=l) for l in ("en", *PARSERS)}
    aliased = apply_player_aliases(con)
    if aliased:
        print(f"{aliased} joueurs rattachés à leur page (table `player_alias`)")
    cleaned = clean_player_names(con)
    if cleaned:
        print(f"{cleaned} noms de joueurs nettoyés (restes de wikicode : renvoi de note, « (U18) », « † », « NOM, Prénom »…)")
    renamed = normalize_player_names(con)
    if renamed:
        print(f"{renamed} noms de joueurs complétés d'après le titre de leur page (« Lloris » -> « Hugo Lloris »)")
    purge_misplaced_squads(con)
    redirected = detach_club_redirects(con)
    if redirected:
        print(f"{redirected} joueurs détachés d'un lien qui redirigeait vers leur club")
    fake = remove_non_players(con)
    if fake:
        print(f"{fake} faux joueurs retirés (date, valeur de tableau, club, fédération ou code pays lu comme un nom)")
    dups = merge_squad_duplicates(con)
    if dups.merged or dups.removed or dups.blocked or dups.unresolved:
        print(f"{dups.merged} doublons fusionnés dans un même effectif (même joueur écrit de deux façons) ; {dups.removed} lignes retirées à un homonyme lié à tort "
              f"(sa carrière ne contient pas ce club) ; {dups.unresolved} paires à deux identités non tranchées")
        for b in dups.blocked:
            print("  refusé :", b)
    cut = merge_split_players(con)
    if cut.merged or cut.blocked:
        print(f"{cut.merged} fiches d'un même joueur, coupées entre deux saisons d'un club, fusionnées")
        for b in cut.blocked:
            print("  refusé :", b)
    split = split_implausible_stays(con)
    if split.merged or split.blocked:
        print(f"{split.merged} lignes d'effectif détachées d'un homonyme impossible (âge ou carrière incompatibles), rendues à un joueur sans lien")
        for b in split.blocked:
            print("  refusé :", b)
    relinked = relink_winner_clubs(con)
    if relinked:
        print(f"{relinked} vainqueur(s) rattaché(s) au club qui a des effectifs plutôt qu'au club omnisports")
    before = con.execute("SELECT count(*) FROM player").fetchone()[0]
    r = reconcile_players(con, clients)
    after = con.execute("SELECT count(*) FROM player").fetchone()[0]
    print(f"joueurs {before} -> {after} : {r.resolved} QID appris, {r.merged} doublons fusionnés, "
          f"{r.unresolved} liens sans QID")
    for b in r.blocked:
        print("  refusé :", b)
    if args.names:
        n = reconcile_by_name(con)
        print(f"sans lien -> identifiés par nom + carrière : {n.merged} fusionnés, {n.unresolved} laissés séparés (non prouvés ou ambigus)")
        for b in n.blocked:
            print("  refusé :", b)
    if args.wikidata:
        w = reconcile_by_wikidata(con, WikidataClient(args.wd_cache))
        print(f"sans QID -> identifiés par Wikidata (même nom + mêmes clubs) : {w.resolved} nouveaux QID, {w.merged} fusionnés, "
              f"{w.unresolved} laissés sans QID (aucun ou plusieurs footballeurs correspondants)")
        for b in w.blocked:
            print("  refusé :", b)
    if args.infobox:
        lead = WikipediaClient("cache/wikipedia_en_lead", lang="en", lead_only=True, batch_size=50)

        def search(name: str) -> list[str]:
            data = lead._call({"action": "query", "list": "search", "srsearch": f'"{name}" football',
                               "srnamespace": 0, "srlimit": 5})
            return [h["title"] for h in data.get("query", {}).get("search", [])]

        i = reconcile_by_infobox(con, lead.get_pages, search, lambda ts: club_qids(lead, ts), since=args.infobox_since, direct_only=args.infobox_direct_only)
        print(f"sans lien -> page anglaise trouvée par l'infobox : {i.resolved} identifiés, {i.merged} fusionnés, "
              f"{i.unresolved} laissés sans lien (aucune page dont la carrière contienne tous leurs clubs)")
        for b in i.blocked:
            print("  refusé :", b)
    # Les fusions par nom, Wikidata et infobox peuvent rattacher une ligne à un homonyme dont l'âge ou la carrière l'interdit : on détache A LA FIN, une fois
    # toutes les fusions faites (au début seulement, la recherche suivante les remettait). Le joueur détaché garde une identité faible plutôt qu'une fausse.
    dups = merge_squad_duplicates(con)
    cut = merge_split_players(con)
    if dups.merged or cut.merged:
        print(f"{dups.merged} doublons d'effectif et {cut.merged} fiches coupées entre deux saisons fusionnés après les rapprochements d'identité")
    split = split_implausible_stays(con)                  # en dernier : une fusion peut réunir un séjour et un homonyme impossible
    if split.merged:
        print(f"{split.merged} lignes d'effectif détachées d'un homonyme impossible après les fusions")
    detach_club_redirects(con)                            # la résolution des liens vient de leur redonner le QID du club
    remove_non_players(con)
    births = drop_impossible_births(con)
    if births:
        print(f"{births} dates de naissance impossibles effacées (homonyme historique ou erreur Wikidata)")
    orphans = remove_orphan_players(con)
    if orphans:
        print(f"{orphans} fiches vides retirées (plus rien ne les référence)")
    return 0


def careers_cmd(args: argparse.Namespace) -> int:
    """Importe la carrière (infobox « Senior career ») des joueurs liés à une page anglaise."""
    con = connect(args.db)
    migrate(con)
    client = WikipediaClient("cache/wikipedia_en_lead", lang="en", lead_only=True, batch_size=50)
    r = import_careers(con, client, refresh=args.refresh or args.active, active_only=args.active, limit=args.limit)
    print(f"{r.players} joueurs lus : {r.with_career} avec carrière ({r.rows} lignes), "
          f"{r.no_infobox} sans infobox exploitable, {r.missing_page} pages absentes")
    r2 = import_careers_by_qid(con, client, WikidataClient(args.wd_cache))
    print(f"par QID/sitelink : {r2.players} joueurs lus : {r2.with_career} avec carrière ({r2.rows} lignes), "
          f"{r2.no_infobox} sans infobox exploitable, {r2.missing_page} sans page anglaise")
    print(f"{prune_after_career_end(con)} ligne(s) d'effectif retirée(s) : carrière terminée avant la saison")
    print(f"{import_profiles(con, client)} profil(s) lus (lieu de naissance, taille, photo)")
    return 0


def careers_i18n_cmd(args: argparse.Namespace) -> int:
    """Complète la carrière et les sélections avec les infobox des pages fr, es (tous les joueurs), pt, de, it (joueurs de ces pays) : le plus complet gagne, rien n'est retiré."""
    con = connect(args.db)
    migrate(con)
    langs = tuple(args.lang or INFOBOX_LANGS)
    players = select_i18n_players(con, active_only=args.active, limit=args.limit)
    print(f"{len(players)} joueurs à lire ({', '.join(langs)})")
    titles = scope_titles(con, other_titles(con, WikidataClient(args.wd_cache), players, langs))          # pt, de, it : seulement les joueurs de ces pays
    clients = {lang: WikipediaClient(f"{args.cache}_{lang}_lead", lang=lang, lead_only=True, batch_size=50) for lang in langs}
    r = import_careers_i18n(con, clients, titles, players, images=WikipediaClient("cache/wikipedia_en_files", lang="en", batch_size=50))
    print(f"{r.players} joueurs avec une infobox lisible : {r.improved} complétés ({r.rows_career} lignes de carrière, {r.rows_national} de sélection), "
          f"{r.created} carrières créées, {r.unmatched} lignes étrangères sans équivalent ignorées")
    print(f"profils comblés : {r.profiles} joueurs (nom complet, ville de naissance, taille, photo), dont {r.photos} photos libres apportées")
    if r.by_lang:
        print("  lignes améliorées par langue : " + ", ".join(f"{lang} {n}" for lang, n in sorted(r.by_lang.items())))
    return 0


def best_photos_cmd(args: argparse.Namespace) -> int:
    """Choisit pour chaque joueur la meilleure photo libre parmi celles des infobox de toutes les langues : la plus définie, la mieux cadrée (portrait plutôt que corps entier)."""
    con = connect(args.db)
    migrate(con)
    langs = tuple(INFOBOX_LANGS)
    players = select_i18n_players(con, active_only=False, limit=args.limit)
    print(f"{len(players)} joueurs à lire ({', '.join(langs)})")
    titles = scope_titles(con, other_titles(con, WikidataClient(args.wd_cache), players, langs))
    clients = {lang: WikipediaClient(f"{args.cache}_{lang}_lead", lang=lang, lead_only=True, batch_size=50) for lang in langs}
    r = best_photos(con, clients, titles, players, images=WikipediaClient("cache/wikipedia_en_files", lang="en", batch_size=50), dry_run=args.dry_run)
    avg = lambda xs: sum(xs) / len(xs) if xs else 0.0          # noqa: E731
    print(f"{r.players} joueurs lus, {r.contested} avec plusieurs photos libres à comparer : {r.changed} photos remplacées par une meilleure "
          f"({r.by_crop} mal cadrées, {r.by_resolution} moins définies), {r.filled} joueurs sans photo en reçoivent une"
          + (f" ; score moyen des photos changées {avg([a for a, _ in r.sizes if a]):.2f} -> {avg([b for _, b in r.sizes]):.2f}" if r.sizes else "")
          + (" (essai à blanc : rien n'est écrit)" if args.dry_run else ""))
    return 0


def profiles_cmd(args: argparse.Namespace) -> int:
    """Profil des joueurs (lieu de naissance, taille, photo…) depuis les pages d'introduction ; `--offline` : cache seulement, aucune requête."""
    if args.offline:
        os.environ["OPENFOOTBALL_OFFLINE"] = "1"
    con = connect(args.db)
    migrate(con)
    client = WikipediaClient("cache/wikipedia_en_lead", lang="en", lead_only=True, batch_size=50)
    print(f"{import_profiles(con, client)} profil(s) lus")
    return 0


def enrich_cmd(args: argparse.Namespace) -> int:
    """Liens Wikipedia par langue, noms français des clubs, dates de naissance, logos."""
    con = connect(args.db)
    migrate(con)
    wd, wp = WikidataClient(args.wd_cache), WikipediaClient(args.cache)
    what = set(args.what or ["clubs", "players", "logos", "leaguelogos", "labels", "careerclubs", "photos", "imagecheck", "clubfacts", "playerids"])
    if "clubs" in what:
        qids = [r[0] for r in con.execute("SELECT wikidata_qid FROM club WHERE wikidata_qid IS NOT NULL AND EXISTS "
                                          "(SELECT 1 FROM club_season cs WHERE cs.club_id = club.id)").fetchall()]
        enrich_wiki_links(con, wd, qids, ("en", "fr", "it", "de", "es"), labels=("en", "fr"))
    if "players" in what:
        qids = [r[0] for r in con.execute("SELECT qid FROM player_wikidata").fetchall()]
        enrich_wiki_links(con, wd, qids, ("en", "fr"))
        enrich_birth_dates(con, wd)
    if "photos" in what:
        enrich_player_photos(con, wp)
    if "imagecheck" in what:                             # tous les fichiers à chaque passage
        try:
            check_images(con, wp, wd)
        except WikipediaError as exc:                    # contrôle facultatif : Wikipedia qui répond mal ne doit pas faire perdre tout le passage hebdomadaire
            print(f"  imagecheck ignoré (Wikipedia indisponible) : {exc} ; il sera refait au prochain passage")
    if "careerclubs" in what:
        enrich_career_clubs(con, wp)
        add_career_clubs(con, wd)
    if "labels" in what:
        enrich_context_labels(con, wd)
    if "clubfacts" in what:
        enrich_club_facts(con, wd)
    if "playerids" in what:
        enrich_player_ids(con, wd)
    if "shirtnumbers" in what:                           # sur demande : touche aux effectifs, que le passage hebdomadaire ne change jamais
        label = f"{current_start_year()}/{(current_start_year() + 1) % 100:02d}"      # écriture de la table `season`
        titles = [f"{code}|{t}" for code, ts in PRIORITY_CLUBS.items() for t in ts]
        ids = [r[0] for r in con.execute(f"""SELECT DISTINCT cs.club_id FROM club_season cs JOIN season s ON s.id = cs.season_id JOIN competition co ON co.id = cs.competition_id
            JOIN club cl ON cl.id = cs.club_id WHERE s.label = ? AND (co.code IN ({', '.join('?' for _ in BIG_FIVE)}) OR list_contains(?, co.code || '|' || cl.wikipedia_title))""",
            [label, *BIG_FIVE, titles]).fetchall()]
        fill_shirt_numbers(con, WikipediaClient("cache/wikipedia_numbers"), ids, label)
    if "leaguelogos" in what:
        enrich_league_logos(con, wp)
        enrich_match_competition_logos(con, wp)
        enrich_edition_logos(con, wp)
    if "logos" in what:
        enrich_logos(con, wp, refresh=args.refresh_logos, all_clubs=args.all_clubs, limit=args.logo_limit)
    return 0


def progress_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    Path(args.out).write_text(build_progress(con), encoding="utf-8")
    print(f"suivi écrit dans {args.out}")
    return 0


def clean_squads_cmd(args: argparse.Namespace) -> int:
    """Nettoie les effectifs des départs restés listés (sans réseau). À lancer à la main à la mise à jour du mercato, JAMAIS dans le passage hebdomadaire."""
    con = connect(args.db)
    migrate(con)
    for label, fn in (("départs d'été présents ailleurs la même saison", drop_summer_departures),
                      ("départs cités seulement par « Altas y bajas », sans mouvement, présents ailleurs", drop_unlisted_departures),
                      ("joueurs de la saison en cours partis ailleurs (encore listés par une seule langue en retard)", drop_stale_current_rows)):
        print(f"{fn(con)} joueurs retirés : {label}")
    return 0


def transfers_cmd(args: argparse.Namespace) -> int:
    """Statuts datés (arrivé/parti en cours de saison, prêts) d'après les tableaux de transferts des pages anglaises."""
    con = connect(args.db)
    migrate(con)
    if args.from_careers:
        print(f"{mark_moves_from_careers(con)} transferts en cours de saison déduits de l'ordre des carrières")
        return 0
    r = apply_transfers(con, WikipediaClient(args.cache), fr_wp=WikipediaClient("cache/wikipedia_fr", lang="fr"), start_year=args.season)
    summer = drop_summer_departures(con)
    if summer:
        print(f"{summer} joueurs retirés d'un club qu'ils ont quitté avant la saison (fenêtre d'été), présents ailleurs la même saison")
    unlisted = drop_unlisted_departures(con)
    if unlisted:
        print(f"{unlisted} joueurs retirés d'un club que seule la section « Altas y bajas » citait (départ sans mouvement connu), présents ailleurs la même saison")
    stale = drop_stale_current_rows(con)
    if stale:
        print(f"{stale} joueurs retirés de la saison en cours (partis ailleurs, encore listés par une seule langue en retard)")
    print(f"{r.club_seasons} club-saisons lues, {r.with_transfers} avec des transferts reconnus : "
          f"{r.marked} statuts posés, {r.added} joueurs ajoutés (partis/arrivés autour de l'instantané), {r.movements} mouvements")
    return 0


def reconstruct_cmd(args: argparse.Namespace) -> int:
    """Effectif reconstitué (saison d'avant − sortants + arrivants) pour des club-saisons sans effectif ; lignes marquées « inferred »."""
    con = connect(args.db)
    migrate(con)
    if args.from_careers:
        n = sum(reconstruct_from_careers(con, y, args.league, min_players=args.min_players) for y in args.season)
    else:
        n = sum(reconstruct(con, WikipediaClient(args.cache), y, args.club) for y in args.season)
    print(f"{n} club-saisons reconstituées")
    return 0


def selection_cmd(args: argparse.Namespace) -> int:
    """Équipe de France depuis 2000 : matchs, buteurs, joueurs entrés en jeu et listes de rassemblement (Wikipedia française)."""
    if args.fresh:
        os.environ["OPENFOOTBALL_FRESH"] = "1"
    con = connect(args.db)
    migrate(con)
    print(import_selection(con, WikipediaClient(args.cache, lang="fr")))
    print({"coaches": import_selectors(con, WikidataClient(args.wd_cache))})
    return 0


def teams_cmd(args: argparse.Namespace) -> int:
    """Fiches des sélections masculines A : écusson, classement FIFA, palmarès et dernier effectif (Wikipedia anglaise)."""
    if args.fresh:
        os.environ["OPENFOOTBALL_FRESH"] = "1"
    con = connect(args.db)
    migrate(con)
    import_national_teams(con, WikipediaClient(args.cache), only=args.team)
    return 0


def brands_cmd(args: argparse.Namespace) -> int:
    """Nom de parrainage et logo des championnats selon la saison (liste relevée à la main dans openfootball/brands.py)."""
    con = connect(args.db)
    migrate(con)
    import_brands(con, lambda lang: WikipediaClient(f"{args.cache}_{lang}", lang=lang))
    return 0


def stats_cmd(args: argparse.Namespace) -> int:
    """Statistiques de carrière (section « Career statistics ») des joueurs d'un club de Ligue des champions des pays choisis."""
    con = connect(args.db)
    migrate(con)
    players = select_priority_players(con) if args.priority else select_active_players(con) if args.active else select_without_stats(con) if args.missing else select_all_players(con) if args.all else select_players(con, since=args.since, countries=tuple(args.country))
    if args.limit:
        players = players[:args.limit]
    print(f"{len(players)} joueurs à lire")
    others = {} if args.english_only else {lang: StatsClient(f"{args.cache}_{lang}", lang=lang) for lang in OTHER_LANGS}
    titles = other_titles(con, WikidataClient(args.wd_cache), [p for p, _ in players]) if others else {}
    read, with_table, rows = import_stats(con, StatsClient(args.cache), players, others=others, titles=titles)
    print(f"{read} pages lues, {with_table} avec un tableau club, {rows} lignes")
    linked = link_later_mentions(con)
    if linked:
        print(f"  {linked} ligne(s) reliée(s) au club d'une mention précédente")
    cleaned = clean_implausible_goals(con)
    if cleaned:
        print(f"  {cleaned} nombre(s) de buts impossible(s) vidé(s)")
    cleaned = clean_implausible_apps(con)
    if cleaned:
        print(f"  {cleaned} nombre(s) de matches impossible(s) vidé(s) (année lue comme un nombre de matches, saison trop longue)")
    cleaned = clean_contradicted_goals(con)
    if cleaned:
        print(f"  {cleaned} nombre(s) de buts vidé(s) : le tableau contredit la carrière du joueur")
    return 0


def honours_cmd(args: argparse.Namespace) -> int:
    """Palmarès : le vainqueur de chaque saison de chaque compétition, d'après Wikidata."""
    con = connect(args.db)
    migrate(con)
    ensure_cups(con, WikipediaClient(args.cache))
    resolve_competition_qids(con, WikipediaClient(args.cache))
    import_winners(con, WikidataClient(args.wd_cache))
    fill_winners_from_wikipedia(con, WikipediaClient(args.cache))
    fill_uefa_cup_winners(con, WikipediaClient(args.cache))
    drop_vacant(con)
    relinked = relink_winner_clubs(con)
    if relinked:
        print(f"  {relinked} vainqueur(s) rattaché(s) au club qui a des effectifs plutôt qu'au club omnisports")
    return 0


def ratings_cmd(args: argparse.Namespace) -> int:
    """Cartes des joueurs : niveau (bleu, bronze, argent, or, platine) et note de 45 à 99, calculés sur la base (stats, palmarès, distinctions)."""
    con = connect(args.db)
    migrate(con)
    compute_ratings(con)
    return 0


def uefa_ranking_cmd(args: argparse.Namespace) -> int:
    """Classement UEFA des associations (page « UEFA coefficient ») : niveau sportif des championnats européens pour l'indice de valeur."""
    con = connect(args.db)
    migrate(con)
    import_uefa_ranking(con, WikipediaClient(args.cache))
    return 0


def sitelinks_cmd(args: argparse.Namespace) -> int:
    """Notoriété des joueurs (éditions linguistiques de Wikipédia, via Wikidata) pour l'estimation de valeur ; reprenable."""
    con = connect(args.db)
    migrate(con)
    import_sitelinks(con)
    return 0


def values_cmd(args: argparse.Namespace) -> int:
    """Indice de valeur (0 à 100) des joueurs en activité, d'après la méthode du CIES Football Observatory (voir `valuation.py`)."""
    con = connect(args.db)
    migrate(con)
    compute_values(con)
    compute_ratings(con)                      # les cartes tiennent compte du niveau de marché : on les recalcule avec les valeurs fraîches
    return 0


def awards_cmd(args: argparse.Namespace) -> int:
    """Distinctions individuelles : le Ballon d'Or depuis 1956 (pages « <année> Ballon d'Or ») et les autres prix (joueur FIFA, UEFA, Soulier d'or, Ballon d'or africain, Golden Boy…, onze de l'année)."""
    con = connect(args.db)
    migrate(con)
    wp = WikipediaClient(args.cache)
    import_ballon_dor(con, wp, since=args.since, until=args.until)
    import_awards(con, wp)                                  # les autres prix individuels et les « onze de l'année »
    return 0


def topscorers_cmd(args: argparse.Namespace) -> int:
    """Classement des buteurs de chaque championnat et de chaque saison (tableau « Top scorers » de la page Wikipedia de la saison) : les saisons passées depuis le cache (elles ne changent plus), la saison en cours relue."""
    con = connect(args.db)
    migrate(con)
    langs = ("en", "fr", "es")
    now = current_start_year()
    os.environ.pop("OPENFOOTBALL_FRESH", None)
    if not args.current_only:
        import_top_scorers(con, {l: WikipediaClient(f"cache/wikipedia_results_{l}", lang=l) for l in langs}, years=list(range(args.since, now)))
    os.environ["OPENFOOTBALL_FRESH"] = "1"                         # la saison en cours change chaque semaine : toujours relue
    import_top_scorers(con, {l: WikipediaClient(f"cache/wikipedia_results_{l}", lang=l) for l in langs}, years=[now])
    return 0


def deductions_cmd(args: argparse.Namespace) -> int:
    """Retraits de points des championnats (pages de saison anglaises et locales), appliqués au classement : les saisons passées depuis le cache, la saison en cours relue."""
    con = connect(args.db)
    migrate(con)
    now = current_start_year()
    for years, fresh in (([] if args.current_only else list(range(args.since, now)), False), ([now], True)):
        os.environ.pop("OPENFOOTBALL_FRESH", None)
        if fresh:
            os.environ["OPENFOOTBALL_FRESH"] = "1"
        if years:
            import_deductions(con, {l: WikipediaClient(f"cache/wikipedia_results_{l}", lang=l) for l in ("en", "fr", "es", "it")}, years=years)
    return 0


def transfer_lists_cmd(args: argparse.Namespace) -> int:
    """Listes de transferts de Wikipédia (une page par fenêtre et par pays) : qui a bougé, entre quels clubs, et le prix quand la page le donne."""
    con = connect(args.db)
    migrate(con)
    os.environ.pop("OPENFOOTBALL_FRESH", None)
    client = WikipediaClient("cache/wikipedia_transfers")
    os.environ["OPENFOOTBALL_FRESH"] = "1"                       # le client « frais » relit chaque page une fois ; l'autre garde le cache
    fresh = WikipediaClient("cache/wikipedia_transfers")
    os.environ.pop("OPENFOOTBALL_FRESH", None)
    since = 0 if args.fresh else current_start_year() - 1        # --fresh : tout ; sinon la saison en cours et la précédente (le reste vient du cache)
    stats = import_transfer_lists(con, client, args.country or None, recent_client=fresh, recent_from=since)
    print(dict(stats))
    print("recoupement avec les mouvements des pages de club :", dict(consolidate_movements(con)))
    return 0


def clubstats_cmd(args: argparse.Namespace) -> int:
    """Statistiques des pages « saison du club » des cinq grands championnats (en et langues locales), consolidées à l'export avec celles des pages de joueurs."""
    con = connect(args.db)
    migrate(con)
    now = current_start_year()
    wd = WikidataClient(args.wd_cache)
    for years, fresh in (([] if args.current_only else list(range(args.since, now)), False), ([now], True)):
        os.environ.pop("OPENFOOTBALL_FRESH", None)
        if fresh:
            os.environ["OPENFOOTBALL_FRESH"] = "1"
        if years:
            import_club_stats(con, {l: WikipediaClient(f"cache/clubseason_{l}", lang=l) for l in ("en", "it", "fr", "es", "de")}, wd, years=years)
    return 0


def nationals_cmd(args: argparse.Namespace) -> int:
    """Titres en équipe nationale : le vainqueur de chaque édition (Coupe du monde, Euro, Copa América…) et sa liste de joueurs."""
    con = connect(args.db)
    migrate(con)
    import_national_titles(con, WikipediaClient(args.cache))
    return 0


def coaches_cmd(args: argparse.Namespace) -> int:
    """Entraîneurs des clubs : mandats (début, fin) lus sur Wikidata. Remplace la table à chaque passage."""
    con = connect(args.db)
    migrate(con)
    import_coaches(con, WikidataClient(args.wd_cache))
    os.environ["OPENFOOTBALL_FRESH"] = "1"              # une fiche d'entraîneur change à chaque limogeage : toujours relue
    try:                                                # la carrière d'infobox est un plus : un échec Wikipedia ne perd pas les mandats
        wp = WikipediaClient(args.cache)
        found = season_managers(con, WikipediaClient("cache/wikipedia_boxes"))
        import_coach_careers(con, wp)
        print(f"  mandats ajoutés d'après les pages de saison : {add_season_mandates(con, found)}")
    except Exception as exc:
        print(f"  carrières d'entraîneurs ignorées (Wikipedia indisponible) : {exc}")
    fill_coach_flags(con, WikidataClient(args.wd_cache))      # après les mandats ajoutés
    return 0


def players_data_cmd(args: argparse.Namespace) -> int:
    """Taille et lieu de naissance (dépôt `players` d'OpenFootball, CC0) là où Wikipedia n'en a pas ; reliés par nom + date de naissance exacte."""
    con = connect(args.db)
    migrate(con)
    import_players(con, OpenFootballClient(args.cache))
    return 0


def _matches_current_season(con: duckdb.DuckDBPyConnection, client: OpenFootballClient) -> int:
    """Passage quotidien : seulement la saison en cours, pour tous les championnats et coupes lisibles. OpenFootball relu, puis Wikipedia relu à chaque appel
    (résultats de tous les championnats de `WIKI_LEAGUES`, buteurs et cartons des cinq grands, coupes d'Europe, coupes nationales). Aucune compétition n'est retirée
    (`purge_unseen` demande une lecture complète) et les saisons passées ne sont pas relues."""
    year = current_start_year()
    done = import_leagues(con, client, since=year, fresh_seasons=1)
    done |= import_txt_repos(con, client, fresh_from=year, since=year, already=set(done))
    for key, report in import_domestic(con, client, fresh_from=year, since=year).items():
        done.setdefault(key, report)
    os.environ["OPENFOOTBALL_FRESH"] = "1"                         # les pages de résultats changent chaque jour : toujours relues
    import_wikipedia_results(con, {l: WikipediaClient(f"cache/wikipedia_results_{l}", lang=l) for l in ("en", "fr", "es")})
    local = {code: WikipediaClient(f"cache/wikipedia_boxes_{lang}", lang=lang) for code, lang in (("FRA-L1", "fr"), ("ITA-SA", "it"))}
    import_club_boxes(con, WikipediaClient("cache/wikipedia_boxes"), local=local)
    try:
        import_uefa_results(con, WikipediaClient("cache/wikipedia_uefa_results"))
        cups = WikipediaClient("cache/wikipedia_history")
        for code in NATIONAL_CUPS:
            import_cup_seasons(con, cups, code, [year])
    except WikipediaError as exc:
        print(f"  coupes d'Europe ignorées (Wikipedia indisponible) : {exc}")
    drop_cancelled_fixtures(con)
    link_match_players(con)
    print(f"saison {year} : {sum(r.matches for r in done.values())} matchs lus chez OpenFootball, {len(done)} compétitions")
    return 0


def matches_cmd(args: argparse.Namespace) -> int:
    """Matchs (scores, buteurs, calendriers) des championnats et coupes : données ouvertes OpenFootball (CC0). Remplace les matchs de chaque compétition-saison lue."""
    con = connect(args.db)
    migrate(con)
    client = OpenFootballClient(args.cache)
    if args.current_only:
        return _matches_current_season(con, client)
    done = import_leagues(con, client, since=args.since, keys=args.only.split(",") if args.only else None, fresh_seasons=args.fresh_seasons)
    if not args.only:
        done |= import_tournaments(con, client)
        import_full(con, client)                       # après les championnats : ils recréent les matchs, donc leur détail
        done |= import_txt_repos(con, client, already=set(done))
        for key, report in import_domestic(con, client).items():      # après les autres sources : il n'ajoute que ce qui manque
            done.setdefault(key, report)
        langs = ("en", "fr", "es")
        # saisons passées d'abord, depuis le cache (elles ne changent plus) : clients créés AVANT le mode « frais », qui est lu à la création
        big = ("ENG-PL", "ITA-SA", "DEU-BL", "ESP-LL", "FRA-L1")
        os.environ.pop("OPENFOOTBALL_FRESH", None)
        past_wps = {l: WikipediaClient(f"cache/wikipedia_results_{l}", lang=l) for l in langs}
        import_wikipedia_results(con, past_wps, leagues={k: WIKI_LEAGUES[k] for k in big},
                                 years=list(range(max(args.since, 2010), current_start_year())))      # les cinq premières divisions : seconde source, trous comblés, désaccords signalés
        import_wikipedia_results(con, past_wps, leagues={k: v for k, v in WIKI_LEAGUES.items() if k not in big},
                                 years=[current_start_year() - 1])                                    # les autres : la saison précédente seulement (OpenFootball s'arrête souvent avant la fin)
        local = {code: WikipediaClient(f"cache/wikipedia_boxes_{lang}", lang=lang) for code, lang in (("FRA-L1", "fr"), ("ITA-SA", "it"))}
        import_club_boxes(con, WikipediaClient("cache/wikipedia_boxes"), local=local, years=list(range(max(args.since, 2010), current_start_year())))      # buteurs et cartons des cinq grands
        try:                                              # histoire de la Coupe du monde et de l'Euro : depuis le cache, ces pages ne changent plus
            import_tournament_history(con, WikipediaClient("cache/wikipedia_tournaments"))
        except WikipediaError as exc:
            print(f"  Coupe du monde et Euro ignorés (Wikipedia indisponible) : {exc}")
        os.environ["OPENFOOTBALL_FRESH"] = "1"                         # les pages de résultats changent chaque jour : toujours relues
        import_wikipedia_results(con, {l: WikipediaClient(f"cache/wikipedia_results_{l}", lang=l) for l in langs})        # saison en cours : complète OpenFootball (en retard)
        local = {code: WikipediaClient(f"cache/wikipedia_boxes_{lang}", lang=lang) for code, lang in (("FRA-L1", "fr"), ("ITA-SA", "it"))}      # créés après FRESH : relus
        import_club_boxes(con, WikipediaClient("cache/wikipedia_boxes"), local=local)      # saison en cours, après les scores
        try:                                              # coupes d'Europe de la saison en cours (relues : le mode « frais » est actif)
            import_uefa_results(con, WikipediaClient("cache/wikipedia_uefa_results"))
            cups = WikipediaClient("cache/wikipedia_history")          # coupes nationales de la saison en cours
            for code in NATIONAL_CUPS:
                import_cup_seasons(con, cups, code, [current_start_year()])
        except WikipediaError as exc:
            print(f"  coupes d'Europe ignorées (Wikipedia indisponible) : {exc}")
        dropped = drop_cancelled_fixtures(con)
        if dropped:
            print(f"  {dropped} matchs du calendrier jamais joués retirés (saisons arrêtées)")
        purged = purge_unseen(con, {k.split(" ")[0] for k in done})
        if purged:
            print(f"  {purged} compétitions OF:* retirées (plus de fichier source, ou rattachées à une compétition à nous)")
    link_match_players(con)                            # buteurs, compositions et cartons -> joueurs de l'effectif (les lignes sont recréées à chaque import)
    print(f"{sum(r.matches for r in done.values())} matchs, {len(done)} compétitions-saisons")
    return 0


def history_cmd(args: argparse.Namespace) -> int:
    """Histoire des coupes (à lancer une fois) : coupes nationales, coupes d'Europe d'avant OpenFootball, effectifs des Coupes du monde et des Euros."""
    con = connect(args.db)
    migrate(con)
    wp = WikipediaClient("cache/wikipedia_history")
    what = set(args.what or ["squads", "cups", "europe"])
    now = current_start_year()
    if "squads" in what:
        import_tournament_squads(con, wp)
    if "cups" in what:
        for code in NATIONAL_CUPS:
            import_cup_seasons(con, wp, code, list(range(args.since, now + 1)))
    if "europe" in what:
        import_cup_seasons(con, wp, "UEFA-CL", list(range(1955, 2011)))          # 2011/12 et après : OpenFootball
        import_cup_seasons(con, wp, "UEFA-EL", list(range(1971, now)))           # saison en cours : `matches`
    link_match_players(con)
    return 0


def fix_player_cmd(args: argparse.Namespace) -> int:
    """Rustine : le joueur que la page du club nomme `name` (sans lien) est celui dont la page Wikipedia est `--page`."""
    con = connect(args.db)
    migrate(con)
    con.execute("INSERT INTO player_alias VALUES (?, ?, ?) ON CONFLICT (name) DO UPDATE SET link_lang = excluded.link_lang, "
                "link_title = excluded.link_title", [args.name, args.lang, args.page])
    n = apply_player_aliases(con)
    print(f"« {args.name} » -> {args.lang}:{args.page} enregistré ; {n} joueur(s) déjà en base rattaché(s). "
          f"Étapes suivantes : openfootball reconcile --names, careers, enrich --what players, export")
    return 0


def recover_work_cmd(args: argparse.Namespace) -> int:
    """Reprend les données de travail qu'une reconstruction depuis une ancienne release avait perdues (mouvements, joueurs prêtés, libellés…)."""
    from openfootball.worksnap import recover_work
    con = connect(args.db)
    migrate(con)
    done = recover_work(con, args.source)
    print("récupéré :", ", ".join(f"{k} {v}" for k, v in done.items()))
    return 0


def restore_db_cmd(args: argparse.Namespace) -> int:
    """Reconstitue une base DuckDB de travail depuis une release de données (voir docs/fr/restoring-a-database.md)."""
    import tempfile
    from openfootball.restore import compare_with_release, download_release, extract_archive, restore_database
import utils.transport
import utils.session
    if Path(args.db).exists():
        raise SystemExit(f"refusé : {args.db} existe déjà. Choisissez un autre chemin avec --db (ou déplacez l'ancienne base).")
    with tempfile.TemporaryDirectory() as tmp:
        if args.data:
            data = Path(args.data)
        else:
            archive = Path(args.archive) if args.archive else download_release(args.release, Path(tmp))
            data = extract_archive(archive, Path(tmp) / "data")
        counts = restore_database(data, args.db)
        print("base reconstituée : " + ", ".join(f"{n} {t}" for t, n in counts.items()))
        if args.verify:
            diffs = compare_with_release(args.db, data)
            print("vérification : la base restaurée, ré-exportée, redonne les mêmes fichiers" if not diffs
                  else "vérification : petits écarts attendus (joueurs sans équipe exportée, doublons de nom ; voir docs/fr/restoring-a-database.md)")
            for d in diffs:
                print("  ", d)
    return 0


def schema_cmd(args: argparse.Namespace) -> int:
    """Écrit le dictionnaire de données (Markdown) d'un export existant."""
    data = Path(args.data)
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    out = Path(args.out)
    for lang, path in (("fr", out), ("en", out.parent.parent / "en" / out.name)):       # docs/fr/data-model.md et docs/en/data-model.md
        path.parent.mkdir(parents=True, exist_ok=True)
        text = build_schema_doc(data, manifest, lang)
        # Dans la release, les deux dictionnaires sont voisins (`SCHEMA.md` / `SCHEMA.fr.md`) ; dans la documentation, ils sont dans docs/fr et docs/en.
        text = text.replace("(SCHEMA.fr.md)", "(../fr/data-model.md)").replace("(SCHEMA.md)", "(../en/data-model.md)")
        path.write_text(text, encoding="utf-8")
        print(f"dictionnaire de données ({lang}) écrit dans {path}")
    return 0


def import_world_clubs_cmd(args: argparse.Namespace) -> int:
    con = connect(args.db)
    migrate(con)
    purged = purge_non_clubs(con)                       # saisons/effectifs pris pour des clubs
    n = import_world_clubs(con, args.csv)
    total = con.execute("SELECT count(*) FROM club").fetchone()[0]
    if purged:
        print(f"{purged} éléments qui ne sont pas des clubs (saisons…) retirés de la table")
    squads = con.execute("SELECT count(DISTINCT club_id) FROM club_season").fetchone()[0]
    print(f"{n} clubs du CSV fusionnés dans `club` : {total} clubs au total, dont {squads} avec effectifs")
    return 0

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="openfootball")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe", help="mesure la couverture des pages « saison du club »")
    p.add_argument("--first", type=int, default=2010)
    p.add_argument("--last", type=int, default=2025)
    p.add_argument("--league", nargs="*", choices=LEAGUE_CHOICES)
    p.add_argument("--cache", default="cache/wikipedia")
    p.add_argument("--out", default="data/work/probe/results.json")
    p.set_defaults(func=probe)
    w = sub.add_parser("probe-wikidata", help="mesure le secours Wikidata/autres langues sur les trous")
    w.add_argument("--probe", default="data/work/probe/results.json")
    w.add_argument("--cache", default="cache/wikipedia")
    w.add_argument("--wd-cache", default="cache/wikidata")
    w.add_argument("--out", default="data/work/probe/wikidata.json")
    w.set_defaults(func=probe_wikidata)
    g = sub.add_parser("probe-langs", help="tente les pages fr/it pour les trous")
    g.add_argument("--probe", default="data/work/probe/results.json")
    g.add_argument("--cache", default="cache/wikipedia")
    g.add_argument("--wd-cache", default="cache/wikidata")
    g.add_argument("--out", default="data/work/probe/langs.json")
    g.set_defaults(func=probe_langs)
    common = lambda p: (p.add_argument("--db", default=DB_DEFAULT), p.add_argument("--season", type=int, required=True))
    b = sub.add_parser("backfill", help="construit une saison (une seule fois), sans la figer")
    common(b)
    b.add_argument("--league", nargs="*", choices=LEAGUE_CHOICES)
    b.add_argument("--fresh", action="store_true", help="ignore le cache Wikipedia : relit les pages (mise à jour de la saison en cours)")
    b.add_argument("--open", action="store_true", help="marque la saison comme « en cours » (saison courante)")
    b.add_argument("--cache", default="cache/wikipedia")
    b.add_argument("--wd-cache", default="cache/wikidata")
    b.set_defaults(func=backfill_cmd)
    sn = sub.add_parser("snapshot", help="saison terminée : effectifs manquants lus sur la page du club telle qu'elle était en avril de la saison")
    common(sn)
    sn.add_argument("--league", nargs="*", choices=LEAGUE_CHOICES)
    sn.add_argument("--cache", default="cache/wikipedia")
    sn.add_argument("--wd-cache", default="cache/wikidata")
    sn.set_defaults(func=snapshot_cmd)
    u = sub.add_parser("uefa", help="Ligue des champions : participants (phase de groupes/ligue) et effectifs des clubs manquants")
    u.add_argument("--db", default=DB_DEFAULT)
    u.add_argument("--season", type=int, nargs="+", required=True)
    u.add_argument("--cup", choices=["UCL", "UEL", "UECL", "UC"], default="UCL", help="UCL = Ligue des champions (défaut), UEL = Ligue Europa, UECL = Ligue Conférence, UC = Coupe UEFA (2004-2008)")
    u.add_argument("--cache", default="cache/wikipedia")
    u.add_argument("--wd-cache", default="cache/wikidata")
    u.set_defaults(func=uefa_cmd)
    ct = sub.add_parser("continental", help="Copa Libertadores, Ligues des champions CAF et AFC : participants (liste seulement)")
    ct.add_argument("--db", default=DB_DEFAULT)
    ct.add_argument("--cup", nargs="+", choices=["LIB", "CAF", "AFC"], default=["LIB", "CAF", "AFC"])
    ct.add_argument("--season", type=int, nargs="+", required=True)
    ct.add_argument("--wd-cache", default="cache/wikidata")
    ct.add_argument("--squads", action="store_true", help="lit l'effectif des clubs participants (au lieu de la liste des participants)")
    ct.add_argument("--cache", default="cache/wikipedia")
    ct.set_defaults(func=continental_cmd)
    cc_ = sub.add_parser("complete-clubs", help="effectif de toutes les saisons des clubs étrangers déjà vus en coupe d'Europe")
    cc_.add_argument("--db", default=DB_DEFAULT)
    cc_.add_argument("--season", type=int, nargs="+", required=True)
    cc_.add_argument("--refresh", action="store_true", help="relit aussi les clubs qui ont déjà un effectif (avec --fresh : mise à jour de la saison en cours)")
    cc_.add_argument("--unseen", action="store_true", help="tente aussi les clubs qui n'ont encore aucun effectif dans aucune saison (championnats hors périmètre : Pologne, Serbie…)")
    cc_.add_argument("--fresh", action="store_true", help="ignore le cache Wikipedia : relit les pages")
    cc_.add_argument("--cache", default="cache/wikipedia")
    cc_.add_argument("--wd-cache", default="cache/wikidata")
    cc_.set_defaults(func=complete_clubs_cmd)
    t = sub.add_parser("status", help="état d'une saison et invariants")
    common(t)
    t.set_defaults(func=status_cmd)
    au = sub.add_parser("audit", help="contrôles de cohérence sur toute la base (palmarès, statistiques, carrières) avant publication")
    au.add_argument("--db", default=DB_DEFAULT)
    au.add_argument("--strict", action="store_true", help="échoue aussi sur les avertissements")
    au.set_defaults(func=audit_cmd)
    k = sub.add_parser("known-gap", help="valide explicitement des club-saisons sans effectif (D2)")
    common(k)
    k.add_argument("--reason", required=True)
    k.add_argument("--club", nargs="*")
    k.add_argument("--all-unresolved", action="store_true")
    k.set_defaults(func=known_gap_cmd)
    f = sub.add_parser("freeze", help="fige une saison si les invariants passent (D3)")
    common(f)
    f.set_defaults(func=freeze_cmd)
    e = sub.add_parser("export", help="exporte Parquet + manifest.json (release, D9)")
    e.add_argument("--db", default=DB_DEFAULT)
    e.add_argument("--out", default="dist/data")
    e.add_argument("--previous", help="manifest.json de la release précédente (garde de continuité)")
    e.add_argument("--archive", help="écrit aussi une archive .tar.gz pour la release GitHub")
    e.set_defaults(func=export_cmd)
    v = sub.add_parser("verify-release", help="compare deux manifests : une saison figée ne doit pas changer")
    v.add_argument("--new", required=True)
    v.add_argument("--previous", required=True)
    v.set_defaults(func=verify_release_cmd)
    rc = sub.add_parser("reconcile", help="un joueur = un QID Wikidata (fusionne les doublons inter-langues)")
    rc.add_argument("--db", default=DB_DEFAULT)
    rc.add_argument("--names", action="store_true", help="rattache aussi les joueurs sans lien (nom + preuve de carrière)")
    rc.add_argument("--wikidata", action="store_true",
                    help="identifie les joueurs sans QID par Wikidata : footballeur de même nom dont les clubs (P54) contiennent les nôtres")
    rc.add_argument("--wd-cache", default="cache/wikidata")
    rc.add_argument("--infobox-since", type=int, default=None, metavar="ANNEE",
                    help="avec --infobox : seulement les joueurs d'un effectif depuis cette saison (début de saison, ex. 2020)")
    rc.add_argument("--infobox-direct-only", action="store_true",
                    help="avec --infobox : seulement le nom comme titre de page (rapide, lecture groupée) ; sans la recherche, une requête par joueur")
    rc.add_argument("--infobox", action="store_true",
                    help="cherche la page anglaise des joueurs sans lien et la valide par son infobox (carrière = nos clubs)")
    rc.set_defaults(func=reconcile_cmd)
    ca = sub.add_parser("careers", help="importe la carrière (infobox Wikipedia) des joueurs")
    ca.add_argument("--db", default=DB_DEFAULT)
    ca.add_argument("--refresh", action="store_true", help="relit aussi les joueurs déjà importés")
    ca.add_argument("--active", action="store_true",
                    help="relit les joueurs NON RETRAITÉS (effectif de la saison en cours ou carrière encore ouverte) ; avec --fresh : chiffres à jour")
    ca.add_argument("--fresh", action="store_true", help="ignore le cache Wikipedia (relit les pages)")
    ca.add_argument("--limit", type=int, help="n'importe que N joueurs (essai)")
    ca.add_argument("--wd-cache", default="cache/wikidata")
    ca.set_defaults(func=careers_cmd)
    ci = sub.add_parser("careers-i18n", help="complète la carrière et les sélections avec les infobox des autres langues (fr, de, it, pt, es, nl, tr)")
    ci.add_argument("--db", default=DB_DEFAULT)
    ci.add_argument("--active", action="store_true", help="seulement les joueurs NON RETRAITÉS (comme `careers --active`)")
    ci.add_argument("--fresh", action="store_true", help="ignore le cache Wikipedia (relit les pages)")
    ci.add_argument("--lang", action="append", choices=INFOBOX_LANGS, help="une langue à lire (répétable ; par défaut toutes)")
    ci.add_argument("--limit", type=int, help="n'importe que N joueurs (essai)")
    ci.add_argument("--cache", default="cache/wikipedia", help="préfixe du cache : <préfixe>_<langue>_lead")
    ci.add_argument("--wd-cache", default="cache/wikidata")
    ci.set_defaults(func=careers_i18n_cmd)
    bp = sub.add_parser("best-photos", help="garde pour chaque joueur la meilleure photo libre des infobox de toutes les langues (définition, cadrage)")
    bp.add_argument("--db", default=DB_DEFAULT)
    bp.add_argument("--limit", type=int, help="n'examine que N joueurs (essai)")
    bp.add_argument("--dry-run", action="store_true", help="compte ce qui changerait, n'écrit rien")
    bp.add_argument("--cache", default="cache/wikipedia", help="préfixe du cache : <préfixe>_<langue>_lead")
    bp.add_argument("--wd-cache", default="cache/wikidata")
    bp.set_defaults(func=best_photos_cmd)
    rd = sub.add_parser("restore-db", help="reconstitue une base DuckDB de travail depuis une release de données")
    src = rd.add_mutually_exclusive_group(required=True)
    src.add_argument("--release", help="tag de la release à télécharger (data-1.10.0) ou « latest »")
    src.add_argument("--archive", help="archive *-data.tar.gz déjà téléchargée")
    src.add_argument("--data", help="dossier déjà extrait (avec manifest.json)")
    rd.add_argument("--db", default=DB_DEFAULT, help="base à créer (ne doit pas exister)")
    rd.add_argument("--verify", action="store_true", help="ré-exporte la base restaurée et compare le nombre de lignes à la release")
    rd.set_defaults(func=restore_db_cmd)
    rw = sub.add_parser("recover-work", help="reprend mouvements, joueurs prêtés, libellés, alias et corrections depuis une ancienne base de travail")
    rw.add_argument("--from", dest="source", required=True, help="ancienne base de travail (ouverte en lecture seule)")
    rw.add_argument("--db", default=DB_DEFAULT, help="base à compléter (faites une sauvegarde avant)")
    rw.set_defaults(func=recover_work_cmd)
    pf = sub.add_parser("profiles", help="profil des joueurs (lieu de naissance, taille, photo) depuis l'infobox")
    pf.add_argument("--db", default=DB_DEFAULT)
    pf.add_argument("--offline", action="store_true", help="cache seulement : aucune requête Wikipedia")
    pf.set_defaults(func=profiles_cmd)
    en = sub.add_parser("enrich", help="liens wiki par langue, noms fr, dates de naissance, logos")
    en.add_argument("--db", default=DB_DEFAULT)
    en.add_argument("--what", nargs="*", choices=["clubs", "players", "logos", "leaguelogos", "labels", "careerclubs", "photos", "imagecheck", "clubfacts", "playerids", "shirtnumbers"])
    en.add_argument("--refresh-logos", action="store_true", help="efface puis refait tous les logos")
    en.add_argument("--logo-limit", type=int, help="ne traite que N clubs (les plus notoires d'abord)")
    en.add_argument("--all-clubs", action="store_true", help="logos de TOUS les clubs ayant une page anglaise (sinon : clubs à effectifs)")
    en.add_argument("--cache", default="cache/wikipedia")
    en.add_argument("--wd-cache", default="cache/wikidata")
    en.set_defaults(func=enrich_cmd)
    pr = sub.add_parser("progress", help="génère PROGRESS.md (avancement par saison/championnat et manques)")
    pr.add_argument("--db", default=DB_DEFAULT)
    pr.add_argument("--out", default="PROGRESS.md")
    pr.set_defaults(func=progress_cmd)
    tr = sub.add_parser("transfers", help="statuts datés (arrivé/parti en cours de saison, prêts) depuis les tableaux de transferts")
    tr.add_argument("--db", default=DB_DEFAULT)
    tr.add_argument("--fresh", action="store_true", help="ignore le cache Wikipedia : relit les pages de transferts")
    tr.add_argument("--from-careers", action="store_true", help="seulement : déduit left_mid / arrived_mid des joueurs vus dans deux clubs la même saison, d'après l'ordre de leur carrière")
    tr.add_argument("--season", type=int, help="une seule saison (année de début) ; par défaut toutes les saisons non figées")
    tr.add_argument("--cache", default="cache/wikipedia")
    tr.set_defaults(func=transfers_cmd)
    cs = sub.add_parser("clean-squads", help="retire des effectifs les départs restés listés (mercato, à la main ; pas dans le passage hebdomadaire)")
    cs.add_argument("--db", default=DB_DEFAULT)
    cs.set_defaults(func=clean_squads_cmd)
    rc = sub.add_parser("reconstruct", help="effectif reconstitué (saison d'avant − sortants + arrivants) pour des club-saisons sans effectif")
    rc.add_argument("--db", default=DB_DEFAULT)
    rc.add_argument("--season", type=int, nargs="+", required=True)
    rc.add_argument("--club", nargs="+", default=[], help="titres Wikipedia des clubs")
    rc.add_argument("--from-careers", action="store_true", help="effectif partiel d'après les carrières des joueurs (club-saisons sans page) ; avec --league")
    rc.add_argument("--league", nargs="+", default=[], help="codes de compétition (ESP-LL, FRA-L1…) pour --from-careers")
    rc.add_argument("--min-players", type=int, default=10, help="--from-careers : nombre minimal de joueurs trouvés pour retenir le club-saison")
    rc.add_argument("--cache", default="cache/wikipedia")
    rc.set_defaults(func=reconstruct_cmd)
    ho = sub.add_parser("honours", help="palmarès : vainqueur de chaque saison de chaque compétition (Wikidata)")
    ho.add_argument("--db", default=DB_DEFAULT)
    ho.add_argument("--cache", default="cache/wikipedia")
    ho.add_argument("--wd-cache", default="cache/wikidata")
    ho.set_defaults(func=honours_cmd)
    nt = sub.add_parser("nationals", help="titres en équipe nationale : la liste de l'équipe victorieuse de chaque édition (Coupe du monde, Euro…)")
    nt.add_argument("--db", default=DB_DEFAULT)
    nt.add_argument("--cache", default="cache/wikipedia")
    nt.set_defaults(func=nationals_cmd)
    co = sub.add_parser("coaches", help="entraîneurs des clubs : mandats avec dates (Wikidata)")
    co.add_argument("--db", default=DB_DEFAULT)
    co.add_argument("--wd-cache", default="cache/wikidata")
    co.add_argument("--cache", default="cache/wikipedia")
    co.set_defaults(func=coaches_cmd)
    pd_ = sub.add_parser("players-data", help="taille et lieu de naissance des joueurs (OpenFootball, CC0), reliés par nom + date de naissance exacte")
    pd_.add_argument("--db", default=DB_DEFAULT)
    pd_.add_argument("--cache", default="cache/openfootball")
    pd_.set_defaults(func=players_data_cmd)
    ma = sub.add_parser("matches", help="matchs : résultats, buteurs et calendriers des championnats et coupes (données ouvertes OpenFootball, CC0)")
    ma.add_argument("--db", default=DB_DEFAULT)
    ma.add_argument("--cache", default="cache/openfootball")
    ma.add_argument("--since", type=int, default=2010, help="première saison lue (année de début)")
    ma.add_argument("--only", help="clés de championnat séparées par des virgules (ex. en.1,fr.1) ; par défaut toutes")
    ma.add_argument("--fresh-seasons", type=int, default=2, help="nombre de dernières saisons relues à chaque passage (les autres viennent du cache)")
    ma.add_argument("--current-only", action="store_true", help="seulement la saison en cours (passage quotidien) : ne relit pas les saisons passées et ne retire aucune compétition")
    ma.set_defaults(func=matches_cmd)
    aw = sub.add_parser("awards", help="distinctions individuelles : Ballon d'Or, autres prix et onze de l'année (pages Wikipedia)")
    aw.add_argument("--db", default=DB_DEFAULT)
    aw.add_argument("--cache", default="cache/wikipedia")
    aw.add_argument("--since", type=int, default=1956)
    aw.add_argument("--until", type=int, default=2026)
    aw.set_defaults(func=awards_cmd)
    rt = sub.add_parser("ratings", help="cartes des joueurs : niveau et note (à relancer après `stats`, `honours` ou `awards`)")
    rt.add_argument("--db", default=DB_DEFAULT)
    rt.set_defaults(func=ratings_cmd)
    ur = sub.add_parser("uefa-ranking", help="classement UEFA des associations (niveau des championnats européens)")
    ur.add_argument("--db", default=DB_DEFAULT)
    ur.add_argument("--cache", default="cache/wikipedia")
    ur.set_defaults(func=uefa_ranking_cmd)
    sl = sub.add_parser("sitelinks", help="notoriété des joueurs (éditions linguistiques de Wikipédia, via Wikidata), pour l'estimation de valeur")
    sl.add_argument("--db", default=DB_DEFAULT)
    sl.set_defaults(func=sitelinks_cmd)
    vl = sub.add_parser("values", help="indice de valeur des joueurs en activité (à relancer après `ratings` et `uefa-ranking`)")
    vl.add_argument("--db", default=DB_DEFAULT)
    vl.set_defaults(func=values_cmd)
    ts = sub.add_parser("topscorers", help="classement des buteurs de chaque championnat et de chaque saison (pages Wikipedia)")
    ts.add_argument("--db", default=DB_DEFAULT)
    ts.add_argument("--since", type=int, default=2010)
    ts.add_argument("--current-only", action="store_true", help="ne relit que la saison en cours (le passage hebdomadaire : les saisons passées viennent de la release)")
    ts.set_defaults(func=topscorers_cmd)
    dd = sub.add_parser("deductions", help="retraits de points des championnats (pages Wikipedia de saison)")
    dd.add_argument("--db", default=DB_DEFAULT)
    dd.add_argument("--since", type=int, default=2000)
    dd.add_argument("--current-only", action="store_true", help="ne relit que la saison en cours (passage hebdomadaire)")
    dd.set_defaults(func=deductions_cmd)
    tl = sub.add_parser("transfer-lists", help="listes de transferts de Wikipédia (21 pays) : mouvements et prix")
    tl.add_argument("--db", default=DB_DEFAULT)
    tl.add_argument("--country", action="append", choices=sorted(TRANSFER_CATEGORIES), help="un pays seulement (répétable) ; par défaut les vingt et un")
    tl.add_argument("--fresh", action="store_true", help="relit toutes les pages ; par défaut seulement les fenêtres de la saison en cours et de la précédente")
    tl.set_defaults(func=transfer_lists_cmd)
    cst = sub.add_parser("clubstats", help="statistiques des pages « saison du club » (cinq grands championnats)")
    cst.add_argument("--db", default=DB_DEFAULT)
    cst.add_argument("--wd-cache", default="cache/wikidata")
    cst.add_argument("--since", type=int, default=2010)
    cst.add_argument("--current-only", action="store_true", help="ne relit que la saison en cours (passage hebdomadaire)")
    cst.set_defaults(func=clubstats_cmd)
    se = sub.add_parser("selection", help="équipe de France depuis 2000 : matchs, joueurs et listes de rassemblement (Wikipedia française)")
    se.add_argument("--db", default=DB_DEFAULT)
    se.add_argument("--cache", default="cache/wikipedia-fr")
    se.add_argument("--wd-cache", default="cache/wikidata")
    se.add_argument("--fresh", action="store_true", help="relit les pages (passage hebdomadaire)")
    se.set_defaults(func=selection_cmd)
    tm = sub.add_parser("teams", help="fiches des sélections : écusson, surnom, classement FIFA, palmarès, dernier effectif (Wikipedia anglaise)")
    tm.add_argument("--db", default=DB_DEFAULT)
    tm.add_argument("--cache", default="cache/wikipedia_teams")
    tm.add_argument("--team", nargs="*", help="titres de pages à relire (défaut : toutes les sélections citées par les joueurs)")
    tm.add_argument("--fresh", action="store_true", help="relit les pages (passage hebdomadaire)")
    tm.set_defaults(func=teams_cmd)
    br = sub.add_parser("brands", help="nom de parrainage et logo des championnats selon la saison (à relancer quand la liste de brands.py change)")
    br.add_argument("--db", default=DB_DEFAULT)
    br.add_argument("--cache", default="cache/wikipedia_brands")
    br.set_defaults(func=brands_cmd)
    st = sub.add_parser("stats", help="statistiques de carrière (matchs, buts par club, saison, compétition, sélection) depuis la page du joueur")
    st.add_argument("--db", default=DB_DEFAULT)
    st.add_argument("--since", type=int, default=2010, help="première saison de Ligue des champions prise en compte (année de début)")
    st.add_argument("--country", nargs="+", default=list(COUNTRIES), help="pays des clubs (codes de la base)")
    st.add_argument("--all", action="store_true", help="tous les joueurs qui ont une page anglaise (sinon : clubs de Ligue des champions des pays choisis)")
    st.add_argument("--missing", action="store_true", help="seulement les joueurs déjà lus sans aucune statistique (relire avec un autre --cache)")
    st.add_argument("--active", action="store_true", help="seulement les joueurs encore en activité (effectif de la saison en cours ou carrière ouverte) ; avec --fresh : chiffres à jour")
    st.add_argument("--fresh", action="store_true", help="ignore le cache Wikipedia (relit les pages)")
    st.add_argument("--priority", action="store_true", help="seulement les effectifs en cours des premières divisions prioritaires")
    st.add_argument("--english-only", action="store_true", help="ne lit pas les pages italiennes, espagnoles et françaises")
    st.add_argument("--wd-cache", default="cache/wikidata")
    st.add_argument("--limit", type=int, help="seulement les N premiers joueurs (essai)")
    st.add_argument("--cache", default="cache/wikipedia_stats")
    st.set_defaults(func=stats_cmd)
    hi = sub.add_parser("history", help="histoire des coupes (une fois) : coupes nationales, Europe, effectifs des tournois")
    hi.add_argument("--db", default=DB_DEFAULT)
    hi.add_argument("--what", nargs="*", choices=["squads", "cups", "europe"])
    hi.add_argument("--since", type=int, default=2000, help="première saison des coupes nationales")
    hi.set_defaults(func=history_cmd)

    fp = sub.add_parser("fix-player", help="rustine : relie le nom écrit sur une page de club (sans lien) à la page Wikipedia du joueur")
    fp.add_argument("name", help="le nom tel qu'écrit sur la page du club, ex. \"Joseph Layousse\"")
    fp.add_argument("--lang", required=True, help="langue de la page du joueur, ex. fr")
    fp.add_argument("--page", required=True, help="titre exact de la page Wikipedia du joueur, ex. \"Layousse Samb\"")
    fp.add_argument("--db", default="data/work/openfootball.duckdb")
    fp.set_defaults(func=fix_player_cmd)
    sc_ = sub.add_parser("schema", help="écrit le dictionnaire de données des Parquet (Markdown) depuis un export")
    sc_.add_argument("--data", default="dist/data", help="dossier d'export (avec manifest.json)")
    sc_.add_argument("--out", default="docs/fr/data-model.md")
    sc_.set_defaults(func=schema_cmd)
    wc = sub.add_parser("import-world-clubs", help="importe le CSV des clubs du monde (fiches club)")
    wc.add_argument("--db", default=DB_DEFAULT)
    wc.add_argument("--csv", default="data/source/clubs_football.csv")
    wc.set_defaults(func=import_world_clubs_cmd)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if getattr(args, "fresh", False):
        os.environ["OPENFOOTBALL_FRESH"] = "1"            # lu par WikipediaClient à sa création : cache contourné
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
