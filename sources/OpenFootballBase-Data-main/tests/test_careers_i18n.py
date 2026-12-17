"""Fusion de l'infobox anglaise avec celles des autres langues : le plus complet gagne, rien n'est retiré."""
from pathlib import Path

import duckdb
import pytest

from openfootball.careers_i18n import best_table, better, import_careers_i18n, merge_career, merge_national
from openfootball.db import migrate
from openfootball.parse.infobox import CareerSpell, NationalSpell
from openfootball.parse.infobox_i18n import parse_player_infobox
from openfootball.sources.wikipedia import Page

FIX = Path(__file__).parent / "fixtures"


def wiki(name: str) -> str:
    return (FIX / f"{name}.wiki").read_text(encoding="utf-8")


# Alassane Pléa dans l'infobox anglaise : championnat seul.
EN_CAREER = [CareerSpell(1, 2010, 2014, "2010–2014", "Lyon B", None, False, 67, 23), CareerSpell(2, 2012, 2014, "2012–2014", "Lyon", None, False, 7, 0),
             CareerSpell(3, 2014, 2014, "2014", "Auxerre", None, True, 15, 3), CareerSpell(4, 2014, 2018, "2014–2018", "Nice", None, False, 112, 36),
             CareerSpell(5, 2018, 2025, "2018–2025", "Borussia Mönchengladbach", None, False, 209, 58), CareerSpell(6, 2025, None, "2025–", "PSV", None, False, 3, 0)]
EN_NATIONAL = [NationalSpell(1, "2010", "France U18", None, 4, 1), NationalSpell(2, "2011–2012", "France U19", None, 15, 2), NationalSpell(3, "2012–2013", "France U20", None, 6, 3),
               NationalSpell(4, "2014", "France U21", None, 1, 0), NationalSpell(5, "2018", "France", None, 1, 0)]


@pytest.mark.parametrize("old,new,expected", [
    ((112, 36), (135, 44), (135, 44)),            # toutes compétitions : plus complet
    ((112, 36), (112, 36), None),                 # identique
    ((135, 44), (112, 36), None),                 # jamais moins
    ((112, 36), (135, 30), None),                 # plus de matchs mais moins de buts : on ne retire rien
    ((112, 36), (135, None), None),               # buts absents de la page étrangère : on ne perd pas ceux d'en face
    ((112, None), (135, 44), (135, 44)),
    ((112, None), (112, 44), (112, 44)),          # mêmes matchs, buts en plus
    ((None, None), (20, 3), (20, 3)),             # comblé
    ((None, 44), (60, 43), None),                 # matchs absents mais 44 buts publiés : on ne baisse pas les buts
    ((None, 0), (46, None), None),                # 0 but publié : on ne l'efface pas
    ((None, 7), (13, 6), None),
    ((None, 5), (20, 5), (20, 5)),                # mêmes buts : les matchs comblent
    ((None, 5), (20, 9), (20, 9)),                # plus de buts : accepté
    ((10, 2), (80, 2), None),                     # huit fois plus : une autre mesure, pas la même ligne
    ((0, 0), (1, 0), (1, 0)),
    ((10, 2), (12, 40), None),                    # plus de buts que de matchs : faute de saisie
    ((10, 2), (None, None), None),
])
def test_better(old, new, expected):
    assert better(old, new) == expected


def test_french_all_competition_counts_win_over_english_league_counts():
    fr, _ = parse_player_infobox(wiki("plea_fr"), "fr")
    done, _ = merge_career(EN_CAREER, {"fr": fr})
    assert done == {2: ((12, 1), "fr"), 3: ((16, 3), "fr"), 4: ((135, 44), "fr"), 5: ((236, 68), "fr"), 6: ((4, 1), "fr")}      # Lyon B : mêmes chiffres, rien à changer


def test_languages_are_tried_in_order_and_the_largest_plausible_value_stays():
    tables = {lang: parse_player_infobox(wiki(f"plea_{lang}"), lang)[0] for lang in ("fr", "de", "it", "pt")}
    done, unmatched = merge_career(EN_CAREER, tables)
    assert done[4] == ((135, 44), "fr") and done[6] == ((4, 1), "fr")                # de (2), it (3), pt (3) : plus bas, ils ne reprennent rien
    assert unmatched > 0                                                             # la ligne « Olympique Lione 2 » italienne de 2014 n'a pas d'équivalent anglais : ignorée, jamais ajoutée


def test_a_row_is_found_by_its_years_not_by_the_club_name():
    it, _ = parse_player_infobox(wiki("plea_it"), "it")                              # « Nizza » pour Nice, « Olympique Lione » pour Lyon
    de, _ = parse_player_infobox(wiki("plea_de"), "de")
    done, _ = merge_career([CareerSpell(1, 2014, 2018, "2014–2018", "Nice", None, False, 100, 30)], {"it": it, "de": de})
    assert done == {1: ((112, 36), "de")}                                            # de passe avant it (même valeur) : la première langue qui apporte garde la ligne


def test_two_english_rows_with_the_same_years_are_not_guessed():
    base = [CareerSpell(1, 2014, 2014, "2014", "Club A", None, True, 5, 0), CareerSpell(2, 2014, 2014, "2014", "Club B", None, True, 6, 0)]
    other = [CareerSpell(1, 2014, 2014, "2014", "Zzz Qqq", None, True, 9, 1)]
    assert merge_career(base, {"fr": other})[0] == {}


def test_national_rows_are_paired_by_level_and_the_spanish_total_applies_to_the_a_team():
    _, fr = parse_player_infobox(wiki("plea_fr"), "fr")
    es = [NationalSpell(1, "", "", None, 3, 1)]
    base = [NationalSpell(1, "2010", "France U18", None, 3, 0), NationalSpell(2, "2018", "France", None, 1, 0)]
    done = merge_national(base, {"fr": fr, "es": es})
    assert done == {1: ((4, 1), "fr"), 2: ((3, 1), "es")}


def test_best_table_prefers_the_most_numbered_rows_then_language_order():
    fr, de = [CareerSpell(1, 2000, 2001, "2000", "A", None, False, None, None)], [CareerSpell(1, 2000, 2001, "2000", "A", None, False, 10, 1)]
    assert best_table({"fr": fr, "de": de}) == "de" and best_table({"fr": fr}) is None and best_table({"de": de, "it": de}) == "de"


class FakeClient:
    def __init__(self, pages):
        self.pages = pages

    def get_pages(self, titles):
        return [self.pages.get(t) or Page(title=t, exists=False) for t in titles]


def page(title, name, revid=9):
    return Page(title=title, exists=True, resolved_title=title, revid=revid, wikitext=wiki(name))


@pytest.fixture
def con(monkeypatch):
    monkeypatch.setattr("openfootball.careers_i18n._club_links", lambda con, client, lang, rows: rows)          # pas de réseau : les liens étrangers restent tels quels
    c = duckdb.connect(":memory:")
    migrate(c)
    c.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (1, 'Alassane Pléa', 'en', 'Alassane Pléa'), (2, 'Sans anglais', 'it', 'Sans anglais')")
    for s in EN_CAREER:
        c.execute("INSERT INTO player_career (id, player_id, seq, start_year, end_year, years_raw, club_name, club_link, loan, apps, goals, source_lang, source_title, source_revid)"
                  " VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'en', 'Alassane Pléa', 1)", [s.seq, s.seq, s.start_year, s.end_year, s.years_raw, s.club_name, s.club_link, s.loan, s.apps, s.goals])
    for s in EN_NATIONAL:
        c.execute("INSERT INTO player_national (id, player_id, seq, years_raw, team_name, team_link, caps, goals) VALUES (?, 1, ?, ?, ?, ?, ?, ?)",
                  [s.seq, s.seq, s.years_raw, s.team_name, s.team_link, s.caps, s.goals])
    return c


def clients():
    return {"fr": FakeClient({"Alassane Pléa": page("Alassane Pléa", "plea_fr", 11)}), "de": FakeClient({"Alassane Pléa": page("Alassane Pléa", "plea_de", 12)}),
            "it": FakeClient({"Alassane Pléa": page("Alassane Pléa", "plea_it", 13), "Sans anglais": page("Sans anglais", "plea_it", 14)}), "es": FakeClient({"Alassane Pléa": page("Alassane Pléa", "plea_es", 15)})}


TITLES = {1: {"fr": "Alassane Pléa", "de": "Alassane Pléa", "it": "Alassane Pléa", "es": "Alassane Pléa"}, 2: {"it": "Sans anglais"}}


def test_import_upgrades_the_rows_and_keeps_the_provenance_per_row(con):
    r = import_careers_i18n(con, clients(), TITLES, [1], log=lambda s: None)
    assert (r.players, r.improved, r.rows_career, r.rows_national, r.created) == (1, 1, 5, 0, 0)
    assert con.execute("SELECT apps, goals, source_lang, source_title, source_revid FROM player_career WHERE player_id = 1 AND seq = 4").fetchone() == (135, 44, "fr", "Alassane Pléa", 11)
    assert con.execute("SELECT apps, goals, source_lang FROM player_career WHERE player_id = 1 AND seq = 1").fetchone() == (67, 23, "en")       # inchangée : reste anglaise
    assert con.execute("SELECT count(*) FROM player_career WHERE player_id = 1").fetchone()[0] == 6                                              # aucune ligne ajoutée
    assert con.execute("SELECT count(*) FROM player_national WHERE player_id = 1").fetchone()[0] == 5


def test_import_is_idempotent(con):
    import_careers_i18n(con, clients(), TITLES, [1], log=lambda s: None)
    before = con.execute("SELECT * FROM player_career ORDER BY id").fetchall()
    r = import_careers_i18n(con, clients(), TITLES, [1], log=lambda s: None)
    assert (r.improved, r.rows_career, r.rows_national) == (0, 0, 0) and con.execute("SELECT * FROM player_career ORDER BY id").fetchall() == before


def test_a_player_without_english_career_gets_the_best_foreign_one(con):
    r = import_careers_i18n(con, clients(), TITLES, [2], log=lambda s: None)
    assert (r.created, r.rows_career, r.rows_national) == (1, 7, 5)
    assert con.execute("SELECT club_name, apps, goals, loan, source_lang, source_title FROM player_career WHERE player_id = 2 AND seq = 5").fetchone() == ("Nizza", 112, 36, False, "it", "Sans anglais")
    assert con.execute("SELECT team_name, caps FROM player_national WHERE player_id = 2 ORDER BY seq").fetchall()[-1] == ("France", 1)


def test_a_player_without_any_readable_infobox_is_left_alone(con):
    r = import_careers_i18n(con, {"fr": FakeClient({})}, {1: {"fr": "Introuvable"}}, [1], log=lambda s: None)
    assert (r.players, r.improved) == (0, 0)


def test_foreign_languages_are_read_only_for_the_players_of_that_country(con):
    from openfootball.careers_i18n import player_langs, scope_titles

    con.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (3, 'Brésilien', 'pt', 'b'), (4, 'Suisse', 'de', 's'), (5, 'Joue en Italie', 'en', 'i'), (6, 'Japonais', 'en', 'j')")
    for code in ("PRT", "ITA", "DEU", "JPN"):
        con.execute("INSERT INTO country (code, name_en, name_fr) SELECT ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM country WHERE code = ?)", [code, code, code, code])
    con.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (1, 'Juve', 'ITA', 'Juve')")
    con.execute("INSERT INTO player_career (id, player_id, seq, club_name, club_link, loan, source_lang, source_title, source_revid) VALUES (900, 5, 1, 'Juve', 'Juve', false, 'en', 'i', 1)")
    for pid, raw in ((3, "BRA"), (4, "Suisse"), (6, "JPN")):
        con.execute("INSERT INTO season (id, start_year, label) VALUES (?, ?, ?) ON CONFLICT DO NOTHING", [pid, 2000 + pid, f"s{pid}"])
        con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (?, ?, 'c', 'c', 'JPN', 1) ON CONFLICT DO NOTHING", [pid, f"C{pid}"])
        con.execute("INSERT INTO club (id, name_en, country_code, wikipedia_title) VALUES (?, 'k', 'JPN', ?)", [10 + pid, f"k{pid}"])
        con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (?, ?, ?, ?)", [pid, 10 + pid, pid, pid])
        con.execute("INSERT INTO player_club_season (id, player_id, club_season_id, nationality_raw, confidence, source) VALUES (?, ?, ?, ?, 'attested', 'wikipedia_season')", [pid, pid, pid, raw])
    langs = player_langs(con, [1, 3, 4, 5, 6])
    assert langs[3] == {"fr", "es", "pt"}                       # brésilien : portugais
    assert langs[4] == {"fr", "es", "de"}                       # suisse : allemand
    assert langs[5] == {"fr", "es", "it"}                       # a joué à la Juventus : italien
    assert langs[6] == {"fr", "es"} and langs[1] == {"fr", "es"}   # japonais, ou sans signal : fr et es seulement
    titles = {3: {"fr": "a", "pt": "b", "it": "c"}, 6: {"fr": "a", "de": "b"}}
    assert scope_titles(con, titles) == {3: {"fr": "a", "pt": "b"}, 6: {"fr": "a"}}


def _profile(**kw):
    from openfootball.parse.infobox import Profile
    return Profile(**{"full_name": None, "birth_place": None, "height_cm": None, "image_file": None, "image_caption": None, "death_date": None, **kw})


FREE = {"Loc-Nicca (1).jpg": {"url": "u", "page": "p", "license": "CC BY-SA 4.0", "author": "A", "free": True}}


def test_profile_only_fills_what_is_missing_and_never_replaces(con):
    from openfootball.careers_i18n import fill_profile
    con.execute("INSERT INTO player_profile (player_id, full_name, birth_place, height_cm, image_file, image_url, image_free) VALUES (1, 'Nom anglais', NULL, 175, 'En.jpg', 'x', true)")
    filled, photo = fill_profile(con, 1, {"fr": _profile(full_name="Autre nom", birth_place="Lille", height_cm=180, image_file="Loc-Nicca (1).jpg")}, FREE)
    assert (filled, photo) == (True, False)                                                          # la photo anglaise libre reste
    assert con.execute("SELECT full_name, birth_place, height_cm, image_file FROM player_profile WHERE player_id = 1").fetchone() == ("Nom anglais", "Lille", 175, "En.jpg")


def test_profile_row_is_created_with_a_free_photo_only(con):
    from openfootball.careers_i18n import fill_profile
    assert fill_profile(con, 1, {"fr": _profile(image_file="Locale.jpg")}, FREE) == (False, False)    # fichier hors liste libre : rien n'est écrit
    assert con.execute("SELECT count(*) FROM player_profile WHERE player_id = 1").fetchone()[0] == 0
    assert fill_profile(con, 1, {"fr": _profile(image_file="Loc-Nicca (1).jpg", height_cm=181), "de": _profile(height_cm=180)}, FREE) == (True, True)
    assert con.execute("SELECT height_cm, image_file, image_free, image_license FROM player_profile WHERE player_id = 1").fetchone() == (181, "Loc-Nicca (1).jpg", True, "CC BY-SA 4.0")


def test_a_non_free_english_photo_is_replaced_by_a_free_foreign_one(con):
    from openfootball.careers_i18n import fill_profile
    con.execute("INSERT INTO player_profile (player_id, image_file, image_free) VALUES (1, 'NonLibre.jpg', false)")
    assert fill_profile(con, 1, {"es": _profile(image_file="Loc-Nicca (1).jpg")}, FREE) == (True, True)
    assert con.execute("SELECT image_file, image_free FROM player_profile WHERE player_id = 1").fetchone() == ("Loc-Nicca (1).jpg", True)


def test_profile_value_is_the_one_most_languages_agree_on(con):
    from openfootball.careers_i18n import fill_profile
    fill_profile(con, 1, {"fr": _profile(height_cm=180), "de": _profile(height_cm=181), "pt": _profile(height_cm=181)}, FREE)
    assert con.execute("SELECT height_cm FROM player_profile WHERE player_id = 1").fetchone()[0] == 181                  # 2 langues contre 1


def test_national_teams_created_from_a_foreign_page_are_completed_by_the_other_languages(con):
    r = import_careers_i18n(con, clients(), {2: {"it": "Sans anglais", "es": "Alassane Pléa"}}, [2], log=lambda s: None)
    assert r.created == 1
    assert con.execute("SELECT caps FROM player_national WHERE player_id = 2 AND team_name = 'France' ORDER BY seq DESC").fetchone()[0] is not None
