from datetime import date

import duckdb

from openfootball.db import migrate
from openfootball.parse.transfer_lists import parse_fee, parse_title, parse_transfer_list
from openfootball.sources.wikipedia import Page
from openfootball.transferlists import consolidate_movements, import_transfer_lists, to_eur

ENGLAND = """
== Transfers ==
{| class="wikitable sortable"
!Date
!Player
!Moving from
!Moving to
!Fee
|-
|rowspan="2"|4 February 2025
|{{#invoke:Flagg|main|cxx|CIV}} {{sortname|Emmanuel|Latte Lath}}
|[[Middlesbrough F.C.|Middlesbrough]]
|{{#invoke:Flagg|main|cxx|USA}} [[Atlanta United FC|Atlanta United]]
|{{ntsh|22500000}}£22.5m<ref>x</ref>
|-
|{{sortname|Harry|McKirdy}}
|Unattached
|[[Bromley F.C.|Bromley]]
|{{ntsh|0}}Free
|-
|[[Moussa Dembélé]]
|[[Lyon]]
|[[Chelsea F.C.|Chelsea]]
|{{ntsh|3750}}€9.75
|}
== Loans ==
{| class="wikitable"
!Start date
!End date
!Player
!Moving from
!Moving to
|-
|4 February 2025
|30 June 2025
|{{sortname|Jack|Cooper-Love}}
|[[Burton Albion F.C.|Burton Albion]]
|[[De Graafschap]]
|}
"""

SPAIN = """
==La Liga==
=== Alavés ===
====In====
{| class="wikitable"
!Date
!Player
!From
!Type
!Fee
!Ref
|-
| 25 May 2018 || [[Anderson Emanuel|Anderson]] || [[NK Rudeš|Rudeš]] ||colspan=2|Loan return||<ref>x</ref>
|-
| 29 May 2018 || [[John Guidetti]] || [[Celta de Vigo|Celta Vigo]] || Transfer || €4M ||<ref>x</ref>
|-
| 17 June 2018 || [[Jony Rodríguez|Jony]] || [[Málaga CF|Málaga]] ||colspan=2|Loan ||<ref>x</ref>
|}
"""

FRANCE = """
==Ligue 1==
===Paris Saint-Germain===
'''In:'''
{{fs start}}
{{fs player|no=30|nat=FRA|pos=GK|name=[[Lucas Chevalier]]|other=from [[Lille OSC|Lille]]}}<ref>x</ref>
{{football squad player|no=9|nat=ESP|pos=FW|name=[[Gonçalo Ramos]]|other=on loan from {{flagg|cxxlo|POR}} [[S.L. Benfica|Benfica]]}}
{{fs player|no=7|nat=FRA|pos=MF|name=[[Rentré Prêt]]|other=loan return from [[Lens]]}}
{{Fs end}}
'''Out:'''
{{fs player|no=1|nat=ITA|pos=GK|name=[[Gianluigi Donnarumma]]|other=to {{flagg|cxxlo|ENG}} [[Manchester City F.C.|Manchester City]]}}
===Lille OSC===
'''Out:'''
{{fs player|no=30|nat=FRA|pos=GK|name=[[Lucas Chevalier]]|other=to [[Paris Saint-Germain FC|Paris Saint-Germain]]}}
"""

BULLETS = """
==Transfers==
;28 April 2004
*{{flagicon|FRA}}[[Fabien Barthez]] from [[Manchester United F.C.|Manchester United]] to {{flagicon|FRA}}[[Olympique de Marseille|Marseille]], free
;8 June 2004
*{{flagicon|CZE}}[[Petr Čech]] from {{flagicon|FRA}}[[Stade Rennais FC|Rennes]] to [[Chelsea F.C.|Chelsea]], £12m
"""


def test_titles_name_the_country_the_window_and_the_season():
    w = parse_title("List of English football transfers winter 2025–26")
    assert (w.country, w.window, w.season) == ("ENG", "winter", "2025/26")
    assert parse_title("List of Italian football transfers summer 2023").season == "2023/24"
    assert parse_title("List of Italian football transfers summer 2012 (co-ownership)") is None
    assert parse_title("List of French women's football transfers summer 2015") is None
    assert parse_title("List of French football transfers 2001") is None


def test_fees():
    f = parse_fee("{{ntsh|12000000}}£12m<ref>x</ref>")
    assert (f.kind, f.amount, f.currency) == ("fee", 12_000_000, "GBP")
    assert parse_fee("€3.75M").amount == 3_750_000
    assert parse_fee("€1,112,000").amount == 1_112_000
    assert parse_fee("{{ntsh|3750}} €3.75M").amount == 3_750_000                    # la clé de tri (en milliers) est ignorée
    assert parse_fee("€117, 000 (£78, 000)").amount == 117_000
    assert parse_fee("{{ntsh|0}}Free").kind == "free"
    assert parse_fee("Undisclosed").kind == "undisclosed"
    assert parse_fee("Season-long loan").kind == "loan"
    assert parse_fee("Co-ownership, €500").kind is None                            # moitié de droits : pas un prix
    assert parse_fee("€9.75").kind is None                                          # sans unité, sous 1 000 : il manque un « m »
    assert parse_fee("").kind is None


def test_english_table_carries_the_merged_date_and_the_loans():
    latte, mckirdy, dembele, cooper = parse_transfer_list(ENGLAND)
    assert (latte.moved_on, latte.player_link, latte.from_link, latte.to_link, latte.nationality) == (date(2025, 2, 4), "Emmanuel Latte Lath", "Middlesbrough F.C.", "Atlanta United FC", "CIV")
    assert latte.fee.amount == 22_500_000
    assert mckirdy.moved_on == date(2025, 2, 4) and mckirdy.from_club == "Unattached" and mckirdy.fee.kind == "free"      # `rowspan` : la date est reportée
    assert dembele.fee.kind is None
    assert (cooper.kind, cooper.moved_on, cooper.end_on) == ("loan", date(2025, 2, 4), date(2025, 6, 30))


def test_club_tables_use_the_enclosing_club_and_skip_loan_returns():
    guidetti, jony = parse_transfer_list(SPAIN)
    assert (guidetti.player, guidetti.to_club, guidetti.from_link, guidetti.fee.amount) == ("John Guidetti", "Alavés", "Celta de Vigo", 4_000_000)
    assert (jony.player, jony.kind) == ("Jony", "loan")


def test_per_club_lists_merge_the_two_sides_of_a_move():
    rows = parse_transfer_list(FRANCE)
    by = {r.player: r for r in rows}
    chevalier = by["Lucas Chevalier"]
    assert len([r for r in rows if r.player == "Lucas Chevalier"]) == 1                         # sortie de Lille + entrée à Paris = un transfert
    assert (chevalier.from_club, chevalier.to_club, chevalier.from_link, chevalier.to_link) == ("Lille OSC", "Paris Saint-Germain", "Lille OSC", "Paris Saint-Germain FC")
    assert by["Gonçalo Ramos"].kind == "loan" and by["Gonçalo Ramos"].from_club == "Benfica"
    assert by["Gianluigi Donnarumma"].to_club == "Manchester City"
    assert "Rentré Prêt" not in by                                                               # retour de prêt : pas un transfert


def test_dated_bullet_lists():
    barthez, cech = parse_transfer_list(BULLETS)
    assert (barthez.moved_on, barthez.fee.kind, barthez.to_link) == (date(2004, 4, 28), "free", "Olympique de Marseille")
    assert (cech.moved_on, cech.fee.amount, cech.fee.currency) == (date(2004, 6, 8), 12_000_000, "GBP")


def test_euro_conversion_is_per_year_and_keeps_euros():
    assert to_eur(1e6, "EUR", 2025) == 1e6
    assert to_eur(1e6, "GBP", 2025) == 1_170_000
    assert to_eur(None, "GBP", 2025) is None
    assert to_eur(1e6, "CHF", 2025) is None


class FakeClient:
    def __init__(self, pages: dict[str, str], categories: dict[str, list[str]]):
        self.pages, self.categories = pages, categories

    def category_members(self, category):
        return self.categories.get(category, [])

    redirects: dict[str, str] = {}

    def resolve_titles(self, titles):
        return {t: self.redirects.get(t, t) for t in titles}

    def get_pages(self, titles):
        return [Page(title=t, exists=t in self.pages, wikitext=self.pages.get(t)) for t in titles]


def test_import_reads_every_list_links_players_and_replaces_on_rerun():
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO club (id, wikipedia_title, name_en) VALUES (1, 'Lille OSC', 'Lille'), (2, 'Paris Saint-Germain FC', 'PSG')")
    con.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (10, 'Lucas Chevalier', 'en', 'Lucas Chevalier')")
    client = FakeClient(
        {"List of French football transfers summer 2025": FRANCE, "List of Spanish football transfers summer 2018": SPAIN,
         "List of English football transfers summer 2025": ENGLAND},
        {"Category:Lists of French football transfers": ["List of French football transfers summer 2025", "List of French football transfers 2001"],
         "Category:Lists of Spanish football transfers": ["List of Spanish football transfers summer 2018", "Category:La Liga transfers"],
         "Category:English football transfer lists": ["List of English football transfers summer 2025"]})
    stats = import_transfer_lists(con, client, log=lambda s: None)
    assert stats["pages"] == 3 and stats["rows"] == stats["read"]
    assert con.execute("SELECT player_id, from_club_id, to_club_id, season, country FROM transfer WHERE player_name = 'Lucas Chevalier'").fetchone() == (10, 1, 2, "2025/26", "FRA")
    assert con.execute("SELECT fee_amount, fee_eur FROM transfer WHERE player_name = 'Emmanuel Latte Lath'").fetchone() == (22_500_000, 26_325_000)
    import_transfer_lists(con, client, log=lambda s: None)
    assert con.execute("SELECT count(*) FROM transfer WHERE player_name = 'Lucas Chevalier'").fetchone()[0] == 1


def test_movements_without_a_date_get_the_date_of_the_matching_list_row():
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2004, '2004/05', 'open')")
    con.execute("INSERT INTO club (id, wikipedia_title, name_en) VALUES (1, 'Chelsea F.C.', 'Chelsea')")
    con.execute("INSERT INTO country (code, name_en, name_fr) VALUES ('ENG', 'England', 'Angleterre')")
    con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ENG-PL', 'Premier League', 'Premier League', 'ENG', 1)")
    con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (1, 1, 1, 1)")
    con.execute("INSERT INTO player (id, name) VALUES (10, 'Petr Čech')")
    con.execute("""INSERT INTO squad_movement (club_season_id, player_id, direction, kind, moved_on, transfer_window, other_club, mid_season, source_title)
                   VALUES (1, 10, 'in', 'transfer', NULL, 'summer', 'Rennes', FALSE, 'x')""")
    con.execute("""INSERT INTO transfer (id, season, transfer_window, country, kind, moved_on, player_name, player_id, from_club, to_club, to_club_id, source_title)
                   VALUES (1, '2004/05', 'summer', 'ENG', 'transfer', DATE '2004-06-08', 'Petr Čech', 10, 'Rennes', 'Chelsea', 1, 'x')""")
    assert consolidate_movements(con)["dated"] == 1
    assert con.execute("SELECT moved_on FROM squad_movement").fetchone()[0] == date(2004, 6, 8)


def _linker_db():
    from openfootball.transferlists import Linker
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2024, '2024/25', 'open'), (2, 2023, '2023/24', 'backfill'), (3, 2022, '2022/23', 'backfill')")
    con.execute("INSERT INTO country (code, name_en, name_fr) VALUES ('ITA', 'Italy', 'Italie')")
    con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ITA-SA', 'Serie A', 'Serie A', 'ITA', 1)")
    con.execute("""INSERT INTO club (id, wikipedia_title, name_en) VALUES (1, 'AS Roma', 'AS Roma'), (2, 'Sevilla FC', 'Sevilla FC'), (3, 'Sevilla Atlético', 'Sevilla Atlético'),
                   (4, 'B-SAD', 'B-SAD'), (5, 'Parma FC', 'Parma FC')""")
    for i, (cid, sid) in enumerate(((1, 1), (2, 1), (2, 2), (2, 3), (3, 1), (4, 1), (5, 1)), 1):    # Sevilla FC : 3 saisons, Sevilla Atlético : 1
        con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (?, ?, ?, 1)", [i, cid, sid])
    con.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (10, 'Luca Rossi', 'en', 'Luca Rossi (footballer, born 1990)'), (11, 'Luca Rossi', 'en', 'Luca Rossi (footballer, born 2001)')")
    con.execute("INSERT INTO player (id, name) VALUES (12, 'Mario Bianchi')")
    con.execute("INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source, source_section) VALUES (1, 12, 1, 'full', 'attested', 'wikipedia_season', 'Squad')")
    client = FakeClient({}, {})
    client.redirects = {"A.S. Roma": "AS Roma", "Parma Calcio 1913": "Parma Calcio 1913", "Parma FC": "Parma Calcio 1913"}
    return con, Linker(con, client)


def test_linker_follows_redirects_on_both_sides():
    _, linker = _linker_db()
    assert linker.canonical({"A.S. Roma"}, linker.clubs) == {"A.S. Roma": "AS Roma"}
    assert linker.club("Roma", "AS Roma") == 1
    assert linker.club("Parma", "Parma Calcio 1913") == 5                                      # la base garde l'ancien titre « Parma FC » : son titre actuel est indexé


def test_linker_matches_titles_despite_case_unicode_and_underscores():
    _, linker = _linker_db()
    assert linker.player("x", "luca_rossi_(footballer,_born_1990)", set()) == 10


def test_linker_names_a_club_without_link_only_when_one_club_fits():
    _, linker = _linker_db()
    assert linker.club("Sevilla", None) == 2                                                   # l'équipe première : au moins deux fois plus de saisons
    assert linker.club("Sevilla Atlético", None) == 3
    assert linker.club("Nulle part", None) is None
    assert linker.club("B", None) is None                                                      # « B-SAD » n'a aucun mot propre : il ne ressemble à rien


def test_linker_matches_a_name_only_with_a_proof_that_the_player_was_at_the_club():
    _, linker = _linker_db()
    assert linker.player("Mario Bianchi", None, {1}) == 12                                     # il a un effectif à l'AS Roma
    assert linker.player("Mario Bianchi", None, {2}) is None                                   # aucun lien avec Séville : pas de rapprochement au hasard
    assert linker.player("Luca Rossi", "Luca Rossi (footballer, born 1985)", {1}) is None      # deux homonymes, aucun ne porte cette page


def test_a_june_move_of_the_summer_window_belongs_to_the_new_season():
    from openfootball.parse.transfer_lists import Listed
    from openfootball.transferlists import season_of
    kai = Listed("transfer", date(2023, 6, 28), None, "Kai Havertz", None, None, "Chelsea", None, "Arsenal", None, parse_fee("£65m"))
    assert season_of(kai, "2023/24") == "2023/24"


def test_fees_written_with_space_or_dot_thousands_and_a_trailing_currency():
    assert parse_fee("€3 000 000").amount == 3_000_000
    assert parse_fee("€ 150.000").amount == 150_000
    assert (parse_fee("700.000 €").amount, parse_fee("700.000 €").currency) == (700_000, "EUR")
    assert parse_fee("± €1 500 000").amount == 1_500_000
    assert parse_fee("€1.500m").amount == 1_500_000                                            # le point suivi d'une unité reste décimal
    assert parse_fee("€9.75").kind is None


def test_fee_words_of_the_smaller_leagues():
    assert parse_fee("Contract Ended").kind == "free"
    assert parse_fee("Non-contract").kind == "free"
    for w in ("Transfer", "Compensation", "Nominal fee", "Undsiclosed", "Unidsclosed"):
        assert parse_fee(w).kind == "undisclosed", w
    assert parse_fee("NA").kind is None and parse_fee("NA7").kind is None


def test_titles_of_the_other_countries_and_whole_season_pages():
    assert parse_title("List of Belgian football transfers winter 2025–26").season == "2025/26"
    assert parse_title("List of Scottish football transfers 2007–08") == parse_title("List of Scottish football transfers 2007–08")
    w = parse_title("List of Scottish football transfers 2007–08")
    assert (w.country, w.window, w.season) == ("SCO", None, "2007/08")
    assert parse_title("List of 2009–10 Portuguese Liga transfers").country == "PRT"
    assert parse_title("List of most expensive Dutch football transfers") is None


def test_per_club_list_with_the_fee_before_the_club_and_the_unlink_alias():
    wt = ("==Süper Lig==\n===Ankaragücü===\n'''In:'''\n{{football squad start}}\n"
          "{{football squad player|no=11|pos=FW|nat=SVK|name=[[Robert Vittek]]|other=€2,100,000, from {{flagicon|FRA}} [[Lille OSC|Lille]]}}\n"
          "{{football squad player|no=19|pos=MF|nat=TUR|name=[[Güven Varol]]|other=free, from [[Manisaspor]]}}\n"
          "{{fs player unlink|no=3|nat=POR|pos=DF|name=[[Hélder Lopes]]|other=on loan from [[UD Las Palmas|Las Palmas]]}}\n")
    rows = {r.player: r for r in parse_transfer_list(wt)}
    assert rows["Robert Vittek"].fee.amount == 2_100_000 and rows["Robert Vittek"].from_club == "Lille"
    assert rows["Güven Varol"].fee.kind == "free"
    assert rows["Hélder Lopes"].kind == "loan" and rows["Hélder Lopes"].to_club == "Ankaragücü"


def test_dash_separated_bullets_of_the_portuguese_liga():
    wt = ("==Summer 2009==\n"
          "*1/7/2009 {{flagicon|Brazil}} [[Patric Cabral Lalau|Patric]] — {{flagicon|Brazil}} [[AD São Caetano|São Caetano]] → [[S.L. Benfica|Benfica]] — €3 million\n"
          "*1/7/2009 {{flagicon|France}} Jonathan Bru — {{flagicon|Cyprus}} [[AEP Paphos FC|AEP Paphos]] → [[Associação Académica de Coimbra - O.A.F.|Académica]] — Free\n")
    a, b = parse_transfer_list(wt)
    assert (a.player, a.from_club, a.to_club, a.moved_on, a.fee.amount) == ("Patric", "São Caetano", "Benfica", date(2009, 7, 1), 3_000_000)
    assert b.player == "Jonathan Bru" and b.fee.kind == "free"


def test_titles_of_calendar_year_and_other_calendars():
    t = lambda x: (lambda w: (w.country, w.window, w.season))(parse_title(x))
    assert t("List of French football transfers winter 2011") == ("FRA", "winter", "2010/11")       # janvier 2011 : saison 2010/11
    assert t("List of French football transfers winter 2011–12") == ("FRA", "winter", "2011/12")
    assert t("List of Chinese football transfers winter 2010") == ("CHN", "winter", "2010/11")      # année civile : janvier 2010 est de la saison 2010
    assert t("List of Brazilian football transfers winter 2018–19") == ("BRA", "winter", "2019/20")
    assert t("List of Brazilian football transfers 2022") == ("BRA", None, "2022/23")
    assert t("List of Mexican Football Transfers Winter 2011") == ("MEX", "winter", "2010/11")
    assert t("List of Qatari football transfers summer 2012") == ("QAT", "summer", "2012/13")
    assert parse_title("List of French football transfers 2001") is None                              # page d'index
    assert t("List of Argentine Primera División transfers (2008–09 season)") == ("ARG", None, "2008/09")
    assert t("List of Argentine Primera División transfers January 2009") == ("ARG", "winter", "2008/09")
    assert t("List of Argentine Primera División transfers July–August 2010") == ("ARG", "summer", "2010/11")
    assert t("List of Argentine Primera División transfers summer 2018–19") == ("ARG", "summer", "2018/19")


def test_chinese_pre_and_mid_season_pages_and_brazilian_fee_codes():
    w = parse_title("List of Chinese football transfers pre-season 2020")
    assert (w.country, w.window, w.season) == ("CHN", "winter", "2020/21")
    assert parse_title("List of Chinese football transfers mid-season 2020").window == "summer"
    assert [parse_fee(c).kind for c in ("L", "F", "U", "R")] == ["loan", "free", "undisclosed", None]


def test_club_bullets_of_the_old_argentine_and_mexican_pages():
    wt = ("== July–August (winter) transfer window ==\n=== Argentinos Juniors ===\n'''In'''\n"
          "*{{flagicon|ARG}} [[Mariano Matías Martínez|Mariano Martínez]] from {{flagicon|ARG}} [[Olimpo de Bahía Blanca|Olimpo]]<ref>x</ref>\n"
          "*{{flagicon|ARG}} [[Mauro Bogado]] from {{flagicon|ARG}} [[Instituto de Córdoba|Instituto]] (loan return)\n"
          "*{{flagicon|ARG}} [[Juan Pérez]] from [[River Plate]] (loan)\n"
          "'''Out'''\n*{{flagicon|ARG}} [[Luis Gómez]] to [[Boca Juniors]] (€1.5m)\n")
    rows = {r.player: r for r in parse_transfer_list(wt)}
    assert "Mauro Bogado" not in rows                                                           # retour de prêt
    m = rows["Mariano Martínez"]
    assert (m.from_club, m.to_club, m.kind) == ("Olimpo", "Argentinos Juniors", "transfer")
    assert rows["Juan Pérez"].kind == "loan"
    g = rows["Luis Gómez"]
    assert (g.from_club, g.to_club, g.fee.amount) == ("Argentinos Juniors", "Boca Juniors", 1_500_000)


def test_linker_prefers_the_club_of_the_list_country_when_a_name_is_ambiguous():
    con, linker = _linker_db()
    con.execute("INSERT INTO country (code, name_en, name_fr) VALUES ('MEX', 'Mexico', 'Mexique'), ('BRA', 'Brazil', 'Brésil')")
    con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (2, 'MEX-L1', 'Liga MX', 'Liga MX', 'MEX', 1), (3, 'BRA-SA', 'Serie A', 'Serie A', 'BRA', 1)")
    con.execute("INSERT INTO club (id, wikipedia_title, name_en) VALUES (20, 'Club America', 'Club America'), (21, 'America Mineiro', 'America Mineiro')")
    con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (20, 20, 1, 2), (21, 20, 2, 2), (22, 21, 1, 3), (23, 21, 2, 3)")
    from openfootball.transferlists import Linker
    linker = Linker(con, FakeClient({}, {}))
    assert linker.club("America", None) is None                                               # sans pays : deux candidats de poids égal
    assert linker.club("America", None, "MEX") == 20
    assert linker.club("America", None, "BRA") == 21
