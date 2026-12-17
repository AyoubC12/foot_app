"""Carrière et sélections lues dans l'infobox des pages fr, de, it, pt, es (extraits figés de vraies pages)."""
from pathlib import Path

import pytest

from openfootball.parse.infobox_i18n import _counts, national_level, normalize_team, parse_player_infobox

FIX = Path(__file__).parent / "fixtures"


def career(name: str, lang: str):
    return parse_player_infobox((FIX / f"{name}.wiki").read_text(encoding="utf-8"), lang)


def rows(spells):
    return [(s.years_raw, s.club_name, s.loan, s.apps, s.goals) for s in spells]


@pytest.mark.parametrize("raw,expected", [
    ("112 (36)", (112, 36)), ("{{0|00}}67 {{0|00}}(23)", (67, 23)), ("{{nobr|{{0}}778 (672)}}", (778, 672)),
    ("'''1011 (822)'''", (1011, 822)), ("168 (-159)", (168, None)), ("[[Liste|67]] (3)", (67, 3)),
    ("7", (7, None)), ("", (None, None)), ("n.d.", (None, None)), ("100000000000001 (2)", (None, None)),
])
def test_counts(raw, expected):
    assert _counts(raw) == expected


@pytest.mark.parametrize("name,level", [
    ("France -18 ans", "U18"), ("France espoirs", "U21"), ("Frankreich U18", "U18"), ("França Sub-21", "U21"), ("Italy Under-21", "U21"),
    ("Argentine olymp.", "OLY"), ("Italy Olympic", "OLY"), ("France", "A"), ("Frankreich", "A"), ("", "A"),
])
def test_national_level(name, level):
    assert national_level(name) == level


def test_normalize_team():
    assert normalize_team("France -18 ans") == "France U18" and normalize_team("França Sub-21") == "França U21"
    assert normalize_team("France espoirs") == "France U21" and normalize_team("Deutschland") == "Deutschland"


def test_french_infobox_counts_every_competition():
    c, n = career("plea_fr", "fr")
    assert rows(c)[3] == ("2014-2018", "OGC Nice", False, 135, 44)
    assert rows(c)[2][2] is True and c[2].club_name == "AJ Auxerre"                  # {{prêt}}
    assert [(s.team_name, s.caps, s.goals) for s in n] == [("France U18", 4, 1), ("France U19", 15, 2), ("France U20", 6, 3), ("France U21", 1, 0), ("France", 1, 0)]


def test_french_infobox_without_total_row_and_with_comments():
    c, n = career("messi_fr", "fr")
    assert [s.club_name for s in c] == ["FC Barcelone C", "FC Barcelone B", "FC Barcelone", "Paris Saint-Germain", "Inter Miami"]      # « Total » écarté
    assert rows(c)[2] == ("2004-2021", "FC Barcelone", False, 778, 672) and (c[-1].start_year, c[-1].end_year) == (2023, None)
    assert [(s.team_name, s.caps) for s in n] == [("Argentine U20", 18), ("Argentine olymp.", 5), ("Argentina", 208)]


def test_french_parcours_pro_template_name():
    c, _ = career("mahlich_fr", "fr")
    assert c and c[0].club_name == "Wiener SC" and (c[0].start_year, c[0].end_year) == (1989, 1994)


def test_german_team_station_rows_and_loan():
    c, n = career("plea_de", "de")
    assert rows(c)[1] == ("2014", "AJ Auxerre", True, 15, 3) and rows(c)[4][3:] == (2, 0)
    assert [(s.team_name, s.caps) for s in n][-2:] == [("Frankreich U21", 1), ("Frankreich", 1)]
    c, _ = career("neuer_de", "de")
    assert rows(c)[2] == ("2011–", "FC Bayern München", False, 394, 0) and c[2].end_year is None


def test_italian_carriera_sportivo_with_loan_arrow_and_goalkeeper_goals():
    c, n = career("plea_it", "it")
    assert rows(c)[2] == ("2014", "Auxerre", True, 15, 3) and c[2].club_link is None
    assert [(s.team_name, s.caps) for s in n] == [("France U18", 3), ("France U19", 15), ("France U20", 6), ("France U21", 1), ("France", 1)]
    c, n = career("buffon_it", "it")
    assert rows(c)[0] == ("1995-2001", "Parma", False, 168, None)                   # (-159) : buts encaissés, pas des buts marqués
    assert ("Italy Olympic", 0, 0) in [(s.team_name, s.caps, s.goals) for s in n]


def test_portuguese_br_lists_with_loan_template():
    c, n = career("plea_pt", "pt")
    assert rows(c)[2] == ("2014", "Auxerre", True, 16, 3) and rows(c)[3][3:] == (135, 44)
    assert [(s.team_name, s.caps) for s in n][:4] == [("França U18", 4), ("França U19", 15), ("França U20", 6), ("França U21", 1)]


def test_portuguese_numbered_parameters():
    c, n = career("ronaldo_pt", "pt")
    assert rows(c)[0] == ("2002–2003", "Sporting", False, 31, 5) and rows(c)[-1][3:] == (165, 142)
    assert [(s.team_name, s.caps) for s in n][:2] == [("Portugal U15", 9), ("Portugal U17", 7)]


def test_portuguese_total_row_at_the_end_is_dropped():
    c, _ = career("schmeichel_pt", "pt")
    assert [s.club_name for s in c][-1] == "Manchester City" and len(c) == 7 and "Total" not in [s.club_name for s in c]


def test_spanish_infobox_only_gives_the_a_team_totals():
    c, n = career("plea_es", "es")
    assert c == [] and [(s.caps, s.goals, s.team_name) for s in n] == [(1, 0, "")]


def test_page_without_infobox_gives_nothing():
    assert parse_player_infobox("Texte sans infobox.", "fr") == ([], []) and parse_player_infobox("", "de") == ([], [])


def test_country_template_without_text_gives_the_country_and_the_age():
    c, n = parse_player_infobox("""{{Infobox Footballeur
 | sélection nationale = {{trois colonnes
  |2018-2019|{{ITA football juniors|âge=16|catégorie=oui}}|{{0}}10 {{0}}(1)
  |2023-2025|{{ITA-d}} [[Équipe d'Italie espoirs de football|Italie espoirs]]|{{0|00}}9 {{0}}(5)
  |2022-|{{FRA football}}|{{0}}13 {{0}}(1)
  }}
}}""", "fr")
    assert [(s.team_name, s.caps) for s in n] == [("Italy U16", 10), ("Italie U21", 9), ("France", 13)]


@pytest.mark.parametrize("lang, expected", [
    ("fr", ("Alassane Alexandre Pléa", "Lille", None, "Loc-Nicca (1).jpg")),
    ("de", (None, "Lille", 180, "Loc-Nicca (1).jpg")),
    ("it", (None, None, 181, "Loc-Nicca (1).jpg")),
    ("pt", ("Alassane Alexandre Pléa", "Lille", 181, None)),
    ("es", (None, "Lille", 181, "Alassane Pléa - 2013 (cropped).JPG")),
])
def test_profile_of_each_language(lang, expected):
    from openfootball.parse.infobox_i18n import parse_player_profile
    pr = parse_player_profile((FIX / f"plea_{lang}.wiki").read_text(encoding="utf-8"), lang)
    got = (pr.full_name, pr.birth_place, pr.height_cm, pr.image_file)
    assert got[:3] == expected[:3] and (got[3] == expected[3] or (lang == "pt" and got[3] and got[3].startswith("2022128154313")))
    assert pr.death_date is None


def test_profile_without_infobox_is_none():
    from openfootball.parse.infobox_i18n import parse_player_profile
    assert parse_player_profile("Un article sans infobox.", "fr") is None


def test_dutch_infobox_career_national_teams_and_profile():
    from openfootball.parse.infobox_i18n import parse_player_profile
    w = (FIX / "depay_nl.wiki").read_text(encoding="utf-8")
    career, nat = parse_player_infobox(w, "nl")
    assert [(s.years_raw, s.club_name, s.apps, s.goals) for s in career][:2] == [("2011–2015", "PSV", 90, 39), ("2015–2017", "Manchester United", 33, 2)]
    assert [(s.team_name, s.caps, s.goals) for s in nat][-2:] == [("Netherlands U21", 7, 0), ("Netherlands", 112, 55)]
    pr = parse_player_profile(w, "nl")
    assert (pr.full_name, pr.birth_place, pr.height_cm, pr.image_file) == ("Memphis Depay", "Moordrecht", 178, "Memphis Depay Barca 2021.jpg")


def test_turkish_infobox_numbered_params_with_comments_and_youth_templates():
    from openfootball.parse.infobox_i18n import parse_player_profile
    w = (FIX / "calhanoglu_tr.wiki").read_text(encoding="utf-8")
    career, nat = parse_player_infobox(w, "tr")
    assert [(s.years_raw, s.club_name, s.apps, s.goals) for s in career][-2:] == [("2017-2021", "Milan", 135, 22), ("2021-", "Internazionale", 153, 39)]
    assert [(s.team_name, s.caps, s.goals) for s in nat][:1] == [("Turkey U16", 6, 1)] and nat[-1].team_name == "Turkey" and nat[-1].caps == 110
    pr = parse_player_profile(w, "tr")
    assert (pr.full_name, pr.birth_place, pr.height_cm) == ("Hakan Çalhanoğlu", "Mannheim", 178)


def test_dutch_and_turkish_youth_names_are_levelled():
    assert normalize_team("Nederland –19") == "Netherlands U19" and national_level("Nederland –19") == "U19"
    assert normalize_team("Nederland") == "Netherlands" and normalize_team("Türkiye") == "Turkey"
