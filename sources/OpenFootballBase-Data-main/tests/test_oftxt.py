"""Lecture des fichiers Football.TXT et import « ajouter et compléter, jamais écraser »."""
from datetime import date

import pytest

from openfootball.db import connect, migrate
from openfootball.matches import Goal, Match, write_matches
from openfootball.oftxt import _is_copy, code_of, fill_matches, parse_txt, target, usable

MIDDLE = """= English Premier League 2009/10

▪ Regular Season - 1
Sat Aug 15
  15:00  Aston Villa              0-2 (0-1)  Wigan Athletic
         Blackburn Rovers 0-2 (0-1) Manchester City  @ Ewood Park
         Bolton Wanderers         3-0      Sunderland AFC           [awarded]
         Portsmouth FC            -  Fulham FC             [cancelled]
"""

STEPPED = """▪ 1. Spieltag
Fri Aug 23 2024
  20:30  Borussia M v Bayer 04        1-2 (0-1)  @ Borussia Park
            (0-1  Granit Xhaka 12'
             1-1  N. Elvedi 59' (og)
             1-2  F. Wirtz 90+0' (p))
         Dynamo v Berlin   3-2 pen (1-1, 1-1, 0-1)
"""


def test_score_au_milieu_statuts_et_nom_de_tour():
    a, b, c, d = parse_txt(MIDDLE, 2009, "x", split=True)
    assert (a.home, a.away, a.ft, a.ht, a.day, a.kickoff, a.round) == ("Aston Villa", "Wigan Athletic", (0, 2), (0, 1), date(2009, 8, 15), "15:00", "Matchday 1")
    assert (b.away, b.ground) == ("Manchester City", "Ewood Park")
    assert (c.ft, d.ft, d.away) == ((3, 0), None, "Fulham FC")


def test_un_resultat_attribue_garde_son_score():
    line = "         Gor Mahia 3-0 KCB  [awarded; abandoned at 1-0 in 68']"
    assert parse_txt("▪ Matchday 1\nSat Aug 15\n" + line, 2022, "x")[0].ft == (3, 0)


def test_buteurs_au_score_courant_et_tirs_au_but_avec_trois_scores():
    a, b = parse_txt(STEPPED, 2024, "x", split=True)
    assert (a.round, a.goals) == ("Matchday 1", [Goal("away", "Granit Xhaka", "12"), Goal("home", "N. Elvedi", "59", "own_goal"), Goal("away", "F. Wirtz", "90+0", "penalty")])
    assert (b.et, b.ft, b.ht, b.pen, b.goals) == ((1, 1), (1, 1), (0, 1), (3, 2), [])


def test_chaque_fichier_a_sa_competition():
    assert target("england", "2009-10/1-premierleague.txt") == ("en.1", "2009/10", 2009, 0)
    assert target("europe", "france/2014-15_fr1.txt") == ("fr.1", "2014/15", 2014, 0)
    assert target("deutschland", "openliga/2024-25_de.cup.txt") == ("de.cup", "2024/25", 2024, 1)
    assert target("world.more", "2021/br.1.txt") == ("br.1", "2021", 2021, 2)
    assert target("england", "2025-26/1-premierleague-full.txt") is None and target("england", "2023-24/squads/arsenal.txt") is None
    assert (code_of("uefa.cl.q"), code_of("de.3")) == ("UEFA-CL", "OF:de.3")


def test_une_saison_incomplete_n_est_pas_importee():
    played = [Match("A", "B", day=date(2021, 1, 1), ft=(1, 0)), Match("B", "A", day=date(2021, 2, 1), ft=(1, 0))]
    unplayed = [Match("A", "B", day=date(2021, 3, 1))]
    today = date(2026, 12, 1)
    assert usable(played + unplayed, "", "fr.1", "2020/21", today) is None                # trop de résultats manquants
    assert usable(played + unplayed, "", "fr.cup", "2020/21", today) == played           # une coupe garde ce qui est joué
    later = [Match("A", "B", day=date(2026, 12, 20))]
    assert usable(played + later, "", "fr.1", "2026/27", today) == played + later        # saison en cours : le calendrier à venir reste


@pytest.fixture
def con(tmp_path):
    c = connect(tmp_path / "t.duckdb")
    migrate(c)
    return c


def test_complete_sans_ecraser_et_ne_prend_les_buteurs_que_complets(con):
    write_matches(con, "OF:x", "2024/25", [Match("A", "B", day=date(2024, 8, 1), kickoff="20:00", ft=(2, 0), source_ref="s"),
                                           Match("C", "D", day=date(2024, 8, 1), ft=(1, 0), source_ref="s")])
    other = [Match("A", "B", day=date(2024, 8, 1), kickoff="18:00", ft=(2, 0), ht=(1, 0), ground="G", goals=[Goal("home", "X", "1"), Goal("home", "Y", "2")]),
             Match("C", "D", day=date(2024, 8, 1), ft=(4, 4), ground="H", goals=[Goal("home", "Z", "1")])]
    done = fill_matches(con, "OF:x", "2024/25", other)
    assert (done["ht"], done["ground"], done["goals"], done["conflict"], done["kickoff"]) == (1, 1, 1, 1, 0)
    assert con.execute("SELECT kickoff, ht_home, ground FROM match ORDER BY home_name").fetchall() == [("20:00", 1, "G"), (None, None, None)]
    assert con.execute("SELECT count(*) FROM match_goal").fetchone() == (2,)
    assert fill_matches(con, "OF:x", "2024/25", other)["goals"] == 0                      # rejouer ne duplique rien


def test_juillet_apres_juin_reste_la_fin_de_saison():
    for head in ("Sat Jan 25 2020\n  A v B 1-0\n", "Sat Jan 25\n  A v B 1-0\n"):      # fichier daté, puis fichier sans année
        text = "Sat Aug 10 2019\n  A v B 1-0\n" if "2020" in head else "Sat Aug 10\n  A v B 1-0\n"
        text += head + "Sun Jun 28\n  A v B 1-0\nSat Jul 18\n  A v B 1-0\n"
        assert [m.day for m in parse_txt(text, 2019, "x", split=True)][-1] == date(2020, 7, 18)


def test_un_fichier_d_une_autre_saison_ou_recopie_est_ecarte(con):
    text = "= Belgium First Division A 2020/21\nSat Aug 8 2020\n  Club Brugge KV v Sporting Charleroi 0-1\n"
    played = parse_txt(text, 2021, "x", split=True)
    assert usable(played, text, "be.1", "2021/22", date(2026, 1, 1)) is None
    write_matches(con, "BEL-PL", "2020/21", played)
    assert _is_copy(con, "OF:be.2", "2020/21", played) and not _is_copy(con, "BEL-PL", "2020/21", played)


def test_des_matchs_ajoutes_ne_prennent_pas_le_club_d_une_equipe_deja_la(con):
    con.execute("INSERT INTO country VALUES ('ITA', 'Italy', 'Italie')")
    con.execute("INSERT INTO competition (id, code, name_en, name_fr, country_code, level) VALUES (90, 'ITA-SA', 'Serie A', 'Serie A', 'ITA', 1)")
    con.execute("INSERT INTO season (id, start_year, label) VALUES (90, 2025, '2025/26')")
    con.execute("INSERT INTO club (id, name_en, wikipedia_title, country_code, name_local) VALUES (1, 'Inter Milan', 'Inter Milan', 'ITA', 'Inter')")
    con.execute("INSERT INTO club_season (id, club_id, season_id, competition_id) VALUES (90, 1, 90, 90)")
    write_matches(con, "UEFA-CL", "2025/26", [Match("Inter Milan", "Ajax", day=date(2025, 9, 17), ft=(1, 0))])
    write_matches(con, "UEFA-CL", "2025/26", [Match("Inter Club d'Escaldes", "KuPS", day=date(2025, 7, 8), ft=(0, 1))], replace=False)
    assert con.execute("SELECT home_club_id FROM match WHERE home_name = 'Inter Club d''Escaldes'").fetchone() == (None,)


def test_since_ne_lit_que_les_saisons_demandees(con, monkeypatch):
    import openfootball.oftxt as of

    asked = []

    class Client:
        def get(self, url, fresh=False):
            asked.append(url)
            return None

    monkeypatch.setattr(of, "_tree", lambda client, repo: ["africa/2019-20_ng1.txt", "africa/2026-27_ng1.txt"])
    of.import_txt_repos(con, Client(), repos=["world"], since=2026, log_fn=lambda s: None)
    assert [u.rsplit("/", 1)[1] for u in asked] == ["2026-27_ng1.txt"]
    asked.clear()
    of.import_txt_repos(con, Client(), repos=["world"], log_fn=lambda s: None)
    assert len(asked) == 2
