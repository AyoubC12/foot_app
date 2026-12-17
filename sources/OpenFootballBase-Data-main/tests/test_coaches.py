"""Entraîneurs : lecture des mandats Wikidata (début, fin, doublons) et écriture de `club_coach`."""
import duckdb

from openfootball import cli
from openfootball.coaches import import_coach_careers, import_coaches, parse_coaches, parse_flags, parse_profiles
from openfootball.db import migrate

CLUB = "http://www.wikidata.org/entity/Q1893"


def _row(coach="Q923088", label="Stefano Pioli", start="2011-10-04T00:00:00Z", end="2014-01-07T00:00:00Z"):
    r = {"club": CLUB, "coach": f"http://www.wikidata.org/entity/{coach}", "coachLabel": label}
    if start:
        r["start"] = start
    if end:
        r["end"] = end
    return r


def test_mandat_lu_avec_dates():
    got = parse_coaches([_row()])
    ((key, (name, end)),) = got.items()
    assert key[:2] == ("Q1893", "Q923088") and str(key[2]) == "2011-10-04" and name == "Stefano Pioli" and str(end) == "2014-01-07"


def test_sans_debut_ou_sans_libelle_ignore():
    assert parse_coaches([_row(start=None), _row(label="Q923088")]) == {}


def test_fin_avant_debut_ignoree_et_doublon_fusionne():
    got = parse_coaches([_row(end="2010-01-01T00:00:00Z")])
    assert list(got.values())[0][1] is None                                       # fin impossible : mandat gardé, fin vide
    dup = parse_coaches([_row(end="2012-01-01T00:00:00Z"), _row(end="2013-01-01T00:00:00Z")])
    assert len(dup) == 1 and str(list(dup.values())[0][1]) == "2013-01-01"
    ouvert = parse_coaches([_row(end=None), _row(end="2013-01-01T00:00:00Z")])
    assert list(ouvert.values())[0][1] is None                                    # une déclaration sans fin : le mandat reste ouvert


def test_import_remplace_la_table():
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO country VALUES ('ITA', 'Italie', 'Italy')")
    con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ITA-SA', 'Serie A', 'Serie A', 'ITA', 1)")
    con.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2011, '2011/12', 'backfill')")
    con.execute("INSERT INTO club (id, wikidata_qid, wikipedia_title, name_en) VALUES (1, 'Q1893', 'Bologna F.C. 1909', 'Bologna'), (2, 'Q2', 'Sans effectif', 'X')")
    con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (1, 1, 1, 1)")
    asked = []

    class Wd:
        def query(self, sparql):
            asked.append(sparql)
            return [_row(), _row(coach="Q294351", label="Siniša Mihajlović", start="2019-01-28T00:00:00Z", end=None)]
    assert import_coaches(con, Wd(), log=lambda _: None) == 2
    assert "wd:Q1893" in asked[0] and "wd:Q2 " not in asked[0]                    # seuls les clubs à effectifs sont interrogés
    assert con.execute("SELECT coach_name, end_date IS NULL FROM club_coach ORDER BY start_date").fetchall() == [("Stefano Pioli", False), ("Siniša Mihajlović", True)]
    assert import_coaches(con, Wd(), log=lambda _: None) == 2                      # idempotent


def test_drapeau_pays_pour_le_sport_avant_la_citoyennete():
    rows = [{"coach": "http://www.wikidata.org/entity/Q1", "sportLabel": "England", "citLabel": "United Kingdom"},
            {"coach": "http://www.wikidata.org/entity/Q2", "citLabel": "France"},
            {"coach": "http://www.wikidata.org/entity/Q3", "citLabel": "Q42"}]                          # libellé absent : le service renvoie le QID
    got = parse_flags(rows)
    assert got["Q1"] == "gb-eng" and got["Q2"] == "fr" and "Q3" not in got


def test_import_ecrit_le_drapeau():
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO country VALUES ('ITA', 'Italie', 'Italy')")
    con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (1, 'ITA-SA', 'Serie A', 'Serie A', 'ITA', 1)")
    con.execute("INSERT INTO season (id, start_year, label, status) VALUES (1, 2011, '2011/12', 'backfill')")
    con.execute("INSERT INTO club (id, wikidata_qid, wikipedia_title, name_en) VALUES (1, 'Q1893', 'Bologna F.C. 1909', 'Bologna')")
    con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (1, 1, 1, 1)")

    class Wd:
        def query(self, sparql):
            assert "P1532" in sparql and "P27" in sparql
            return [{**_row(), "citLabel": "Italy"}]
    import_coaches(con, Wd(), log=lambda _: None)
    assert con.execute("SELECT flag FROM club_coach").fetchall() == [("it",)]


def test_fiche_naissance_jour_ou_annee_lieu_et_pages():
    rows = [{"c": "http://www.wikidata.org/entity/Q1", "birth": "1970-05-08T00:00:00Z", "prec": "11", "placeLabel": "Gijón", "en": "Luis Enrique", "fr": "Luis Enrique Martínez"},
            {"c": "http://www.wikidata.org/entity/Q2", "birth": "1955-01-01T00:00:00Z", "prec": "9", "placeLabel": "Q42"},          # année seule ; lieu sans libellé
            {"c": "http://www.wikidata.org/entity/Q3"}]
    got = parse_profiles(rows)
    assert str(got["Q1"][0]) == "1970-05-08" and got["Q1"][1] is None and got["Q1"][2] == "Gijón" and got["Q1"][3:] == ("Luis Enrique", "Luis Enrique Martínez")
    assert got["Q2"] == (None, 1955, None, None, None) and got["Q3"] == (None, None, None, None, None)


def test_carriere_d_entraineur_lue_dans_l_infobox():
    from openfootball.parse.infobox import parse_managerial
    wt = ("{{Infobox football biography | name = Hansi Flick | years1 = 1983–1985 | clubs1 = [[SV Sandhausen]] "
          "| manager_years1 = 2006–2014 | manager_clubs1 = [[Germany national football team|Germany]] (assistant) "
          "| manageryears2 = 2019–2021 | managerclubs2 = [[FC Bayern Munich]] | manageryears3 = 2024– | managerclubs3 = [[FC Barcelona]] }}")
    got = parse_managerial(wt)
    assert [(s.seq, s.start_year, s.end_year, s.team_name, s.team_link, s.assistant) for s in got] == [
        (1, 2006, 2014, "Germany", "Germany national football team", True), (2, 2019, 2021, "FC Bayern Munich", "FC Bayern Munich", False), (3, 2024, None, "FC Barcelona", "FC Barcelona", False)]


def test_import_carrieres_ecrit_la_table():
    from types import SimpleNamespace
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO coach_profile (coach_qid, wikipedia_en) VALUES ('Q577384', 'Hansi Flick')")

    class Wp:
        def get_pages(self, titles):
            return [SimpleNamespace(title="Hansi Flick", exists=True, wikitext="{{Infobox football biography | manageryears1 = 2019–2021 | managerclubs1 = [[FC Bayern Munich]] }}")]
    assert import_coach_careers(con, Wp(), log=lambda _: None) == 1
    assert con.execute("SELECT coach_qid, team_name FROM coach_career").fetchall() == [("Q577384", "FC Bayern Munich")]


def test_coaches_command_reads_spells_then_careers(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cli, "import_coaches", lambda con, wd: calls.append("spells"))
    monkeypatch.setattr(cli, "import_coach_careers", lambda con, wp: calls.append("careers"))
    assert cli.main(["coaches", "--db", str(tmp_path / "t.duckdb"), "--wd-cache", str(tmp_path / "w")]) == 0
    assert calls == ["spells", "careers"]


def test_an_open_mandate_is_closed_when_the_coach_page_says_he_left():
    from datetime import date
    from openfootball.coaches import close_ended_mandates
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO club (id, name_en, wikipedia_title) VALUES (1, 'Real Madrid', 'Real Madrid CF')")
    for qid, name, start in (("Q1", "Left", date(2026, 1, 13)), ("Q2", "Still there", date(2026, 1, 1)), ("Q3", "Stale page", date(2026, 7, 1))):
        con.execute("INSERT INTO club_coach (club_id, coach_qid, coach_name, start_date) VALUES (1, ?, ?, ?)", [qid, name, start])
    for qid, seq, start, end in (("Q1", 1, 2026, 2026), ("Q2", 1, 2026, None), ("Q3", 1, 2013, 2015)):
        con.execute("INSERT INTO coach_career VALUES (?, ?, ?, ?, 'x', 'Real Madrid', 'Real Madrid CF', FALSE)", [qid, seq, start, end])
    assert close_ended_mandates(con, today=date(2026, 11, 30)) == 1
    assert con.execute("SELECT coach_name, end_date FROM club_coach ORDER BY coach_qid").fetchall() == [("Left", date(2026, 6, 30)), ("Still there", None), ("Stale page", None)]


def test_a_file_without_metadata_is_not_free_and_does_not_fail():
    from openfootball.enrich import parse_imageinfo
    got = parse_imageinfo({"pages": [{"title": "File:A.jpg", "imageinfo": [{"url": "u", "extmetadata": []}]}]}, ["A.jpg"])
    assert got["A.jpg"]["free"] is False


def test_reserve_team_is_not_the_club_and_a_repeated_name_keeps_its_link():
    from openfootball.parse.infobox import parse_managerial
    wt = """{{Infobox football biography
| manager_years1 = 2001–2002 | manager_clubs1 = [[Olympique de Marseille|Marseille]]
| manager_years2 = 2006–2007 | manager_clubs2 = Marseille
| manager_years3 = 2016–2019 | manager_clubs3 = [[Olympique de Marseille|Marseille]] (reserves)
}}"""
    assert [(m.team_name, m.team_link) for m in parse_managerial(wt)] == [
        ("Marseille", "Olympique de Marseille"), ("Marseille", "Olympique de Marseille"), ("Marseille (reserves)", None)]


def test_a_coach_found_on_a_season_page_gets_the_mandates_of_his_own_career():
    from datetime import date
    from openfootball.coaches import add_season_mandates
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO club (id, name_en, wikipedia_title) VALUES (1, 'Marseille', 'Olympique de Marseille')")
    con.execute("INSERT INTO coach_career VALUES ('Q1', 1, 2005, 2006, '2005–2006', 'Marseille', 'Olympique de Marseille', FALSE)")
    found = [(1, "Q1", "Jean Fernandez", [2005]), (1, "Q2", "Someone (footballer)", [2008, 2009])]
    assert add_season_mandates(con, found, today=date(2026, 11, 30)) == 2
    assert con.execute("SELECT coach_name, start_date, end_date FROM club_coach ORDER BY coach_qid").fetchall() == [
        ("Jean Fernandez", date(2005, 7, 1), date(2006, 6, 30)), ("Someone", date(2008, 7, 1), date(2010, 6, 30))]


def test_drapeau_des_mandats_ajoutes():
    from openfootball.coaches import fill_coach_flags
    c = duckdb.connect(":memory:")
    c.execute("CREATE TABLE club_coach (club_id INTEGER, coach_qid VARCHAR, flag VARCHAR)")
    c.execute("INSERT INTO club_coach VALUES (1, 'Q1', 'fr'), (2, 'Q1', NULL), (1, 'Q2', NULL), (1, 'Q3', NULL)")

    class Wd:
        def query(self, sparql):
            assert "wd:Q1 " not in sparql
            return [{"coach": "http://www.wikidata.org/entity/Q2", "citLabel": "Kingdom of Denmark", "desc": "German football coach"}]

    assert fill_coach_flags(c, Wd(), log=lambda _: None) == 1
    assert c.execute("SELECT flag FROM club_coach ORDER BY coach_qid, club_id").fetchall() == [("fr",), ("fr",), ("dk",), (None,)]


def test_champ_manager_vide_et_nationalite_de_description():
    from openfootball.coaches import _MANAGER_FIELD
    from openfootball.countries import demonym_flag
    assert _MANAGER_FIELD.search("| manager = \n| league = [[Bundesliga]]") is None
    assert [demonym_flag(d) for d in ("German football coach", "Northern Irish manager", "German-Greek coach", "football coach", None)] == ["de", "gb-nir", None, None, None]


def test_liens_de_carriere_alignes_sur_le_titre_du_club():
    from openfootball.coaches import link_career_clubs
    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO club (id, wikipedia_title, wikipedia_en_url) VALUES (1, 'Paris Saint-Germain F.C.', 'https://en.wikipedia.org/wiki/Paris_Saint-Germain_FC'), (2, 'Lille OSC', 'https://en.wikipedia.org/wiki/Lille_OSC')")
    con.execute("INSERT INTO coach_career (coach_qid, seq, years_raw, team_name, team_link) VALUES ('Q1', 1, '2021', 'PSG', 'Paris Saint-Germain FC'), ('Q1', 2, '2022', 'Lille', 'LOSC Lille'), ('Q1', 3, '2023', 'Autre', 'Inconnu FC')")

    class Wp:
        def _call(self, params):
            return {"query": {"redirects": [{"from": "LOSC Lille", "to": "Lille OSC"}]}}

    link_career_clubs(con, Wp(), log=lambda _: None)
    assert [r[0] for r in con.execute("SELECT team_link FROM coach_career ORDER BY seq").fetchall()] == ["Paris Saint-Germain F.C.", "Lille OSC", "Inconnu FC"]
