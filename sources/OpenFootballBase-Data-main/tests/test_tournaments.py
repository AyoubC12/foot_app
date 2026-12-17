"""Pages d'une Coupe du monde ou d'un Euro (openfootball/tournaments.py)."""
from datetime import date

import duckdb

from openfootball.db import migrate
from openfootball.tournaments import apply_edition, parse_page

ROWS = "\n".join(f"|-\n|CM ||'''{n}''' ||[[Player {n}]]" for n in range(1, 12))
PAGE = ("==Matches==\n===Brazil vs Scotland===\n{{#invoke:Football box|main\n|date={{Start date|1998|6|10|df=y}}\n|team1={{fb-rt|BRA}}\n"
        "|score={{score link|X#y|2–1|Page du match}}\n|team2={{fb|SCO}}\n|goals1=\n*[[César Sampaio]] {{goal|5}}\n*[[Tom Boyd]] {{goal|74|o.g.}}\n"
        "|goals2=\n*[[John Collins]] {{goal|38|pen.}}\n|stadium=[[Stade de France]]\n|attendance=80,000\n}}\n"
        "{|\n" + ROWS + " || {{yel|45}}\n|-\n|colspan=3|'''Substitutions:'''\n|-\n|MF ||'''18''' ||[[Leonardo]] || || {{subon|46}}\n|-\n|FW ||'''19''' ||[[Banc]]\n|}\n"
        "{|\n" + ROWS + "\n|}")


def test_match_complet_puis_rejoue_sans_doublon():
    game, = parse_page(PAGE, "1998 FIFA World Cup Group A")
    assert (game.home, game.away, game.box.ft, game.box.day, game.group) == ("BRA", "SCO", (2, 1), date(1998, 6, 10), "Group A")
    assert len([x for x in game.lineups if x[0] == "home"]) == 12 and ("home", "Leonardo", "sub", "46", False) in game.lineups
    con = duckdb.connect(":memory:")
    migrate(con)
    assert apply_edition(con, "OF:worldcup", 1998, [game]) == (0, 1)
    assert apply_edition(con, "OF:worldcup", 1998, [game]) == (1, 0)
    assert con.execute("SELECT count(*) FROM match_goal").fetchone() == (3,)
    assert con.execute("SELECT count(*) FROM match_lineup").fetchone() == (23,)
    assert con.execute("SELECT attendance, ground, group_name FROM match").fetchone() == (80000, "Stade de France", "Group A")


def test_edition_logos_read_from_the_infobox_and_kept_when_a_page_stops_answering(tmp_path):
    from openfootball.db import connect, migrate
    from openfootball.enrich import enrich_edition_logos

    class Wiki:
        answers = True

        def _call(self, params):
            if params["prop"] == "imageinfo":
                return {"query": {"pages": [{"title": "File:WC1998.png", "imageinfo": [
                    {"thumburl": "https://upload.example/wc1998.png?x=1", "extmetadata": {"NonFree": {"value": "true"}}}]}]}}
            pages = [{"title": "1998 FIFA World Cup", "revisions": [{"slots": {"main": {"content": "{{Infobox\n| image = WC1998.png <!-- keep this one -->\n}}"}}}]}]
            return {"query": {"pages": pages if self.answers else []}}

    con = connect(tmp_path / "t.duckdb")
    migrate(con)
    wiki = Wiki()
    assert enrich_edition_logos(con, wiki, log=lambda _: None) == 1
    wiki.answers = False
    enrich_edition_logos(con, wiki, log=lambda _: None)
    assert con.execute("SELECT * FROM tournament_edition").fetchall() == [
        ("OF:worldcup", "1998", "1998 FIFA World Cup", "https://upload.example/wc1998.png", "non-free")]
