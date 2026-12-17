"""Coupes et effectifs historiques (openfootball/history.py)."""
from datetime import date

import duckdb

from openfootball.db import migrate
from openfootball.history import games_of, parse_squads, season_title, write_season
from openfootball.sources.wikipedia import Page


def test_titres_des_saisons():
    assert [season_title("UEFA-CL", 1970), season_title("UEFA-CL", 1999), season_title("UEFA-EL", 2008), season_title("ENG-FAC", 1999)] == [
        "1970–71 European Cup", "1999–2000 UEFA Champions League", "2008–09 UEFA Cup", "1999–2000 FA Cup"]


def test_saison_de_coupe_ecrite_une_fois():
    box = ("{{football box|date=18 August 1970|team1=[[PFC Levski Sofia|Levski]] {{flagicon|BUL}}|score=3–1|team2={{flagicon|AUT}} [[FK Austria Wien|Austria Wien]]"
           "|goals1=[[Mitkov]] {{goal|17||60||80}}|goals2=[[Parits]] {{goal|70}}}}")
    games = games_of([Page(title="x", exists=True, wikitext="==Quarter-finals==\n" + box)], 1970)
    assert (games[0].home, games[0].box.ft, games[0].box.day) == ("PFC Levski Sofia|Levski", (3, 1), date(1970, 8, 18))
    con = duckdb.connect(":memory:")
    migrate(con)
    assert write_season(con, "UEFA-CL", "1970/71", games, {}) == 1 and write_season(con, "UEFA-CL", "1970/71", games, {}) == 1
    assert con.execute("SELECT count(*), any_value(round), any_value(home_name) FROM match").fetchone() == (1, "Quarter-finals", "Levski")
    assert con.execute("SELECT count(*) FROM match_goal").fetchone() == (4,)
    con.execute("UPDATE match SET source_ref = 'football.json'")
    assert write_season(con, "UEFA-CL", "1970/71", games, {}) == 0          # une autre source n'est jamais remplacée


def test_ligne_d_effectif():
    row, = parse_squads("==Group A==\n===Brazil===\n{{nat fs g player|no=8|pos=MF|name=[[Dunga]]|other=[[Captain (association football)|captain]]"
                        "|age={{birth date and age2|df=y|1998|6|10|1963|10|31}}|caps=84|goals=6|club=[[Júbilo Iwata]]|clubnat=JPN}}")
    assert (row["team"], row["number"], row["name"], row["born"], row["caps"], row["club"], row["captain"]) == ("Brazil", 8, "Dunga", date(1963, 10, 31), 84, "Júbilo Iwata", True)
