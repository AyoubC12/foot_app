from datetime import date
from pathlib import Path

from openfootball.parse.transfers import parse_date, parse_transfers

FIX = Path(__file__).parent / "fixtures"


def test_arsenal_2022_23_transfers_have_dates_directions_and_players():
    t = parse_transfers((FIX / "arsenal_2022_transfers.wiki").read_text(encoding="utf-8"))
    by = {(x.name): x for x in t}
    j = by["Jorginho"]
    assert (j.direction, j.kind, j.moved_on, j.other_club) == ("in", "transfer", date(2023, 1, 31), "Chelsea")
    assert (j.position, j.shirt_number, j.nationality, j.link) == ("MF", 20, "ITA", "Jorginho (footballer, born December 1991)")
    assert (by["Bernd Leno"].direction, by["Bernd Leno"].moved_on, by["Bernd Leno"].other_club) == ("out", date(2022, 8, 2), "Fulham")
    assert by["Auston Trusty"].kind == "loan" and by["Auston Trusty"].direction == "out"
    assert "Player" not in by and "Transferred from" not in {x.other_club for x in t}      # la ligne d'en-tête n'est pas un joueur


def test_a_date_shared_by_two_rows_with_rowspan_applies_to_both():
    t = {x.name: x for x in parse_transfers((FIX / "arsenal_2022_transfers.wiki").read_text(encoding="utf-8"))}
    assert t["Konstantinos Mavropanos"].moved_on == t["Matteo Guendouzi"].moved_on == date(2022, 6, 30)


def test_parse_date_formats_and_unreadable_values():
    assert parse_date("10 June 2022") == date(2022, 6, 10)
    assert parse_date("January 31, 2023") == date(2023, 1, 31)
    assert parse_date("2023-01-31") == date(2023, 1, 31)
    assert parse_date("1st September 2022<ref>x</ref>") == date(2022, 9, 1)
    assert parse_date("Summer 2022") is None and parse_date("") is None and parse_date(None) is None


def test_dates_written_with_a_template_are_read():
    assert parse_date("{{dts|1 July 2022}}") == date(2022, 7, 1)
    assert parse_date("{{dts|2022|7|1}}") == date(2022, 7, 1)
    assert parse_date("{{date|31 January 2023}}") == date(2023, 1, 31)


# ----------------------------------------------------------------------------- application à la base
import duckdb
import pytest

from openfootball.db import migrate
from openfootball.sources.wikipedia import Page
from openfootball.transfers import apply_transfers, is_mid_season


class _Wp:
    def __init__(self, pages):
        self.pages = pages

    def get_pages(self, titles):
        return [self.pages.get(t) or Page(title=t, exists=False) for t in titles]


@pytest.fixture
def arsenal():
    c = duckdb.connect(":memory:")
    migrate(c)
    c.execute("INSERT INTO country VALUES ('ENG', 'England', 'Angleterre')")
    c.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ENG-PL', 'Premier League', 'Premier League', 'ENG', 1)")
    c.execute("INSERT INTO season (id, start_year, label) VALUES (1, 2022, '2022/23')")
    c.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (1, 'Arsenal', 'ENG', 'Arsenal F.C.')")
    c.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (1, 1, 1, 1)")
    c.execute("INSERT INTO squad_source VALUES (1, 1, 'en', '2022–23 Arsenal F.C. season', 1, 3, 3)")
    for pid, name, link, num in ((1, "Jorginho", "Jorginho (footballer, born December 1991)", 20), (2, "Bernd Leno", "Bernd Leno", 1),
                                 (3, "Bukayo Saka", "Bukayo Saka", 7)):
        c.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (?, ?, 'en', ?)", [pid, name, link])
        c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, shirt_number, confidence, source) "
                  "VALUES (?, ?, 1, ?, 'attested', 'wikipedia_season')", [pid, pid, num])
    return c


def _page(extra=""):
    text = (FIX / "arsenal_2022_transfers.wiki").read_text(encoding="utf-8") + extra
    return Page(title="2022–23 Arsenal F.C. season", exists=True, wikitext=text)


def test_mid_season_window_and_winter_without_date():
    from openfootball.parse.transfers import Transfer
    mk = lambda d, w=None: Transfer("in", "transfer", d, "X", None, None, None, None, None, None, "In", w)
    assert is_mid_season(mk(date(2023, 1, 31)), 2022) and not is_mid_season(mk(date(2022, 7, 4)), 2022)
    assert not is_mid_season(mk(date(2022, 8, 31)), 2022) and not is_mid_season(mk(date(2023, 6, 30)), 2022)
    assert is_mid_season(mk(None, "winter"), 2022) and not is_mid_season(mk(None, "summer"), 2022) and not is_mid_season(mk(None), 2022)


def test_a_single_club_player_gets_a_dated_movement_but_no_status(arsenal):
    wp = _Wp({"2022–23 Arsenal F.C. season": _page()})
    r = apply_transfers(arsenal, wp, log=lambda *_: None)
    assert arsenal.execute("SELECT stint FROM player_club_season WHERE player_id = 1").fetchone() == ("unknown",)   # présent dans un seul club : l'effectif de la page fait foi
    assert arsenal.execute("SELECT stint FROM player_club_season WHERE player_id = 2").fetchone() == ("unknown",)
    assert arsenal.execute("SELECT moved_on, mid_season, other_club FROM squad_movement WHERE player_id = 1").fetchone() == (date(2023, 1, 31), True, "Chelsea")
    assert r.with_transfers == 1


def test_a_player_missing_from_the_squad_page_is_never_added(arsenal):
    extra = """
===Transfers out===
{| class="wikitable"
! Date !! No. !! Pos. !! Player !! Transferred to !! Fee
|-
| 31 January 2023 || 23 || FW || [[Joe Missing]] || [[Fulham F.C.|Fulham]] || £5m
|}
"""
    wp = _Wp({"2022–23 Arsenal F.C. season": _page(extra)})
    r = apply_transfers(arsenal, wp, log=lambda *_: None)
    assert arsenal.execute("SELECT count(*) FROM player WHERE name = 'Joe Missing'").fetchone() == (0,)
    assert r.added == 0


def test_applying_twice_changes_nothing(arsenal):
    wp = _Wp({"2022–23 Arsenal F.C. season": _page()})
    apply_transfers(arsenal, wp, log=lambda *_: None)
    before = arsenal.execute("SELECT count(*), string_agg(stint, ',' ORDER BY player_id) FROM player_club_season").fetchone()
    apply_transfers(arsenal, wp, log=lambda *_: None)
    assert arsenal.execute("SELECT count(*), string_agg(stint, ',' ORDER BY player_id) FROM player_club_season").fetchone() == before


def test_a_player_in_two_squads_with_a_movement_in_each_is_marked_even_on_deadline_day(arsenal):
    from openfootball.transfers import mark_moves_between_clubs
    arsenal.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (2, 'Chelsea', 'ENG', 'Chelsea F.C.')")
    arsenal.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (2, 2, 1, 1)")
    arsenal.execute("INSERT INTO player_club_season (id, player_id, club_season_id, confidence, source) VALUES (99, 2, 2, 'attested', 'wikipedia_season')")
    for cs, d in ((1, "out"), (2, "in")):                       # Leno : 31 août, donc hors fenêtre « en cours de saison »
        arsenal.execute("INSERT INTO squad_movement VALUES (?, 2, ?, 'transfer', DATE '2022-08-31', NULL, 'X', NULL, false, 't')", [cs, d])
    assert mark_moves_between_clubs(arsenal) == 2
    got = dict(arsenal.execute("SELECT club_season_id, stint FROM player_club_season WHERE player_id = 2").fetchall())
    assert got == {1: "left_mid", 2: "arrived_mid"}


def test_a_loan_listed_as_transfer_by_the_lending_club_is_a_loan_out_there(arsenal):
    from openfootball.transfers import reconcile_loans
    arsenal.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (2, 'Chelsea', 'ENG', 'Chelsea F.C.')")
    arsenal.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (2, 2, 1, 1)")
    arsenal.execute("INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source) VALUES (99, 2, 2, 'left_mid', 'attested', 'wikipedia_season')")
    arsenal.execute("INSERT INTO squad_movement VALUES (2, 2, 'out', 'transfer', DATE '2022-08-26', 'summer', 'X', NULL, false, 't')")
    arsenal.execute("INSERT INTO squad_movement VALUES (1, 2, 'in', 'loan', DATE '2022-08-26', NULL, 'Chelsea', NULL, false, 't')")
    assert reconcile_loans(arsenal) == 1
    assert arsenal.execute("SELECT stint FROM player_club_season WHERE player_id = 2 AND club_season_id = 2").fetchone()[0] == "loan_out"
    assert arsenal.execute("SELECT kind FROM squad_movement WHERE club_season_id = 2").fetchone()[0] == "loan"


def test_a_club_that_both_sends_and_receives_on_loan_the_same_player_the_same_day_is_the_lender(arsenal):
    from openfootball.transfers import reconcile_loans
    arsenal.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (2, 'Monaco', 'ENG', 'AS Monaco FC')")
    arsenal.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (2, 2, 1, 1)")
    arsenal.execute("INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source) VALUES (99, 2, 2, 'arrived_mid', 'attested', 'wikipedia_season')")
    arsenal.execute("UPDATE player_club_season SET stint = 'loan_in' WHERE player_id = 2 AND club_season_id = 1")
    arsenal.execute("INSERT INTO squad_movement VALUES (1, 2, 'out', 'transfer', DATE '2022-07-01', NULL, 'Monaco', NULL, false, 't')")
    arsenal.execute("INSERT INTO squad_movement VALUES (1, 2, 'in', 'loan', DATE '2022-07-01', NULL, 'Monaco', NULL, false, 't')")
    arsenal.execute("INSERT INTO squad_movement VALUES (2, 2, 'in', 'transfer', DATE '2022-06-30', NULL, 'Arsenal', NULL, false, 't')")
    assert reconcile_loans(arsenal) == 1
    got = dict(arsenal.execute("SELECT club_season_id, stint FROM player_club_season WHERE player_id = 2").fetchall())
    assert got == {1: "loan_out", 2: "loan_in"}


def test_the_lending_club_does_not_list_a_player_it_lent_out(arsenal):
    from openfootball.transfers import lender_is_not_a_member
    arsenal.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (2, 'Chelsea', 'ENG', 'Chelsea F.C.')")
    arsenal.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (2, 2, 1, 1)")
    arsenal.execute("INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source) VALUES (99, 2, 2, 'unknown', 'attested', 'wikipedia_season')")
    arsenal.execute("INSERT INTO squad_movement VALUES (1, 2, 'in', 'loan', DATE '2022-09-01', NULL, 'Chelsea', NULL, false, 't')")
    assert lender_is_not_a_member(arsenal) == 1
    assert arsenal.execute("SELECT stint FROM player_club_season WHERE club_season_id = 2 AND player_id = 2").fetchone()[0] == "loan_out"


def test_french_transfer_table_gives_direction_kind_and_window():
    from pathlib import Path
    from openfootball.parse.transfers_fr import parse_transfers_fr
    got = parse_transfers_fr(Path(__file__).parent.joinpath("fixtures/monaco_2021_transferts_fr.wiki").read_text(encoding="utf8"))
    by = {t.name: t for t in got}
    assert by["Myron Boadu"].direction == "in" and by["Myron Boadu"].kind == "transfer" and by["Myron Boadu"].window == "summer"
    assert by["Alexander Nübel"].kind == "loan" and by["Alexander Nübel"].position == "GK"
    assert "Giulian Biancone" not in by                      # « Retour de prêt » n'est pas un mouvement d'effectif
    assert by["Stevan Jovetic"].direction == "out"


def test_loan_return_rows_are_not_loan_arrivals(arsenal):
    from openfootball.parse.transfers import parse_transfers
    wt = """===Loans returned===
{| class="wikitable"
! Date !! No. !! Pos. !! Player !! Returned from !! Fee
|-
| 1 July 2022 || 22 || DF || [[Back Home]] || [[Fulham F.C.|Fulham]] || Loan return
|}
===Loans in===
{| class="wikitable"
! Date !! No. !! Pos. !! Player !! Loaned from !! Fee
|-
| 1 September 2022 || 11 || FW || [[Real Loan]] || [[Chelsea F.C.|Chelsea]] || Loan
|}"""
    got = parse_transfers(wt)
    assert [t.name for t in got] == ["Real Loan"] and got[0].kind == "loan"


def test_open_season_drops_player_listed_only_by_a_lagging_language():
    from openfootball.transfers import drop_stale_current_rows
    c = duckdb.connect(":memory:")
    migrate(c)
    c.execute("INSERT INTO country VALUES ('ENG', 'England', 'Angleterre')")
    c.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ENG-PL', 'Premier League', 'Premier League', 'ENG', 1)")
    c.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2026, '2026/27', 'open')")
    for cid, title in ((1, "Arsenal F.C."), (2, "Al Hilal SFC")):
        c.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (?, ?, 'ENG', ?)", [cid, title, title])
        c.execute("INSERT INTO club_season (id, club_id, season_id, competition_id, source_lang, source_title, source_revid, retrieved_at) "
                  "VALUES (?, ?, 1, 1, 'en', ?, 1, now())", [cid, cid, title])
    c.execute("INSERT INTO player (id, name) VALUES (1, 'Gabriel Martinelli')")
    for pcs, cs in ((1, 1), (2, 2)):
        c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, confidence, source) VALUES (?, 1, ?, 'attested', 'wikipedia_season')", [pcs, cs])
    c.execute("INSERT INTO squad_row_source VALUES (1, 1, 'it'), (2, 1, 'en')")      # Arsenal : seule l'italienne le liste encore
    assert drop_stale_current_rows(c) == 1
    assert [r[0] for r in c.execute("SELECT club_season_id FROM player_club_season").fetchall()] == [2]
    assert drop_stale_current_rows(c) == 0


def test_summer_departure_present_elsewhere_is_dropped_but_a_single_club_player_stays():
    from openfootball.transfers import drop_summer_departures
    c = duckdb.connect(":memory:")
    migrate(c)
    c.execute("INSERT INTO country VALUES ('ESP', 'Spain', 'Espagne')")
    c.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ESP-LL', 'La Liga', 'La Liga', 'ESP', 1)")
    c.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2026, '2026/27', 'open')")
    for cid, title in ((1, "Barca"), (2, "Chicago")):
        c.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (?, ?, 'ESP', ?)", [cid, title, title])
        c.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (?, ?, 1, 1)", [cid, cid])
    for pid, name in ((1, "Lewa"), (2, "Solo")):
        c.execute("INSERT INTO player (id, name) VALUES (?, ?)", [pid, name])
        c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source) VALUES (?, ?, 1, 'left_mid', 'attested', 'wikipedia_season')", [pid, pid])
    c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, confidence, source) VALUES (9, 1, 2, 'attested', 'wikipedia_season')")
    for pid in (1, 2):
        c.execute("INSERT INTO squad_movement (club_season_id, player_id, direction, kind, moved_on, mid_season, source_title) VALUES (1, ?, 'out', 'transfer', DATE '2026-07-01', false, 'x')", [pid])
    assert drop_summer_departures(c) == 1
    assert [r[0] for r in c.execute("SELECT player_id FROM player_club_season WHERE club_season_id = 1").fetchall()] == [2]


def test_departure_listed_only_in_altas_y_bajas_without_movement_is_dropped():
    from openfootball.transfers import drop_unlisted_departures
    c = duckdb.connect(":memory:")
    migrate(c)
    c.execute("INSERT INTO country VALUES ('ESP', 'Spain', 'Espagne')")
    c.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ESP-LL', 'La Liga', 'La Liga', 'ESP', 1)")
    c.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2026, '2026/27', 'open')")
    for cid, title in ((1, "Barca"), (2, "United")):
        c.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (?, ?, 'ESP', ?)", [cid, title, title])
        c.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (?, ?, 1, 1)", [cid, cid])
    for pid, name in ((1, "Rashford"), (2, "Arrival"), (3, "Solo")):
        c.execute("INSERT INTO player (id, name) VALUES (?, ?)", [pid, name])
        c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source, source_section) VALUES (?, ?, 1, 'unknown', 'attested', 'wikipedia_season', 'Altas y bajas')", [pid, pid])
        c.execute("INSERT INTO squad_row_source VALUES (1, ?, 'es')", [pid])
    c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, confidence, source) VALUES (9, 1, 2, 'attested', 'wikipedia_season')")   # Rashford est aussi à United
    c.execute("INSERT INTO player_club_season (id, player_id, club_season_id, confidence, source) VALUES (10, 2, 2, 'attested', 'wikipedia_season')")  # l'arrivée a un mouvement : reste
    c.execute("INSERT INTO squad_movement (club_season_id, player_id, direction, kind, moved_on, mid_season, source_title) VALUES (1, 2, 'in', 'transfer', DATE '2026-07-01', false, 'x')")
    assert drop_unlisted_departures(c) == 1
    assert sorted(r[0] for r in c.execute("SELECT player_id FROM player_club_season WHERE club_season_id = 1").fetchall()) == [2, 3]


def test_reading_one_season_keeps_the_statuses_of_the_others(arsenal):
    arsenal.execute("INSERT INTO season (id, start_year, label) VALUES (2, 2021, '2021/22')")
    arsenal.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (2, 1, 2, 1)")
    for pid, stint in ((1, "left_mid"), (2, "loan_out")):
        arsenal.execute("INSERT INTO player_club_season (id, player_id, club_season_id, confidence, source, stint) VALUES (?, ?, 2, 'attested', 'wikipedia_season', ?)", [10 + pid, pid, stint])
    arsenal.execute("INSERT INTO squad_movement (club_season_id, player_id, direction, kind, mid_season, source_title) VALUES (2, 2, 'out', 'loan', FALSE, 'x')")
    apply_transfers(arsenal, _Wp({"2022–23 Arsenal F.C. season": _page()}), start_year=2022, log=lambda *_: None)
    assert arsenal.execute("SELECT stint FROM player_club_season WHERE club_season_id = 2 ORDER BY player_id").fetchall() == [("left_mid",), ("loan_out",)]


def test_a_column_named_club_takes_its_direction_from_the_heading():
    text = """===Transfers in===
{| class="wikitable"
! Date !! Pos. !! Nat. !! Name !! Club !! Fee
|-
|7 May 2026
|FW
|{{flagicon|HAI}}
|[[Kenny Quetant]]
|{{flagicon|FRA}} [[Le Havre AC|Le Havre]]
|Transfer
|}
===Loans out===
{| class="wikitable"
! Date !! Pos. !! Name !! Club
|-
| 1 July 2026 || MF || [[Some Player]] || [[Hamburger SV]]
|}"""
    assert [(t.direction, t.kind, t.name, t.other_link, t.moved_on) for t in parse_transfers(text)] == [
        ("in", "transfer", "Kenny Quetant", "Le Havre AC", date(2026, 5, 7)), ("out", "loan", "Some Player", "Hamburger SV", date(2026, 7, 1))]


def test_french_table_with_one_cell_per_line():
    from openfootball.parse.transfers_fr import parse_transfers_fr
    text = """== Tableau des transferts ==
{| class="wikitable"
|+ Mercato d'été
|-
! Nat.
! Nom
! Poste
! Transfert
! Provenance/Destination
|-
! colspan="5" | '''Arrivées'''
|-
| {{BFA-d}}
| [[Hervé Koffi]]
| Gardien
| Retour de prêt
| [[Angers SCO]]
! rowspan="2" |
|-
| {{COM-d}}
| [[Yannick Pandor]]
| Gardien
| Prêt
| [[Royal Francs-Borains]]
|-
! colspan="5" | Départs
|-
| {{ARG-d}}
| [[Facundo Medina]]
| Défenseur
| Transfert
| [[Olympique de Marseille]]
|}"""
    assert [(t.direction, t.kind, t.name) for t in parse_transfers_fr(text)] == [("in", "loan", "Yannick Pandor"), ("out", "transfer", "Facundo Medina")]
