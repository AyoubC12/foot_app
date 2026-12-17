"""Équipe de France (openfootball/selection.py)."""
from datetime import date

from openfootball.selection import gatherings, lineup, parse_callup, parse_matches, playing_time

ELEVEN = ", ".join(f"[[Joueur {n}]]" for n in range(1, 11))
SHEET = ("{{Feuille de match\n|titre=Match amical\n|date={{date|29|février|2012}}\n|équipe 1={{GER football}}\n|équipe 2='''{{FRA football}}'''\n"
         "|score={{vert|1 – 2}}\n|score tab=\n|buts 1=[[Cacau]] {{but|90}}\n|buts 2={{but|21}} [[Olivier Giroud|Giroud]]<br/>{{but|69}} [[Florent Malouda|Malouda]] ([[Franck Ribéry|Ribéry]] {{passe décisive}})\n"
         "|effectif 2=[[Hugo Lloris|Lloris]] {{cap}} - " + ELEVEN + " ([[Remplaçant (football)|R.]], {{73e}})\n}}")


def test_match_sheet_gives_score_scorers_and_players():
    match, = parse_matches(SHEET, "page")
    assert (match.day, match.opponent_flag, match.at_home, match.goals_for, match.goals_against) == (date(2012, 2, 29), "de", False, 2, 1)
    assert [g[1] for g in match.goals if g[0] == "for"] == ["Olivier Giroud", "Florent Malouda"]
    assert sum(p.started for p in match.players) == 11 and len(match.players) == 12
    assert match.players[0].captain and (match.players[-1].started, match.players[-1].minute) == (False, "73")


def test_incomplete_lineup_and_scorers_are_not_written():
    match, = parse_matches(SHEET.replace(ELEVEN, "[[Seul]]").replace("{{but|69}}", ""), "page")
    assert not match.players and not [g for g in match.goals if g[0] == "for"]
    assert lineup("") == []


def test_playing_time_table_one_column_per_match():
    page = "== Les joueurs ==\n{|\n|Joueurs\n|A\n|B\n|-\n|[[Fabien Barthez]]\n|90 {{cap}}\n|\n|-\n|[[Ulrich Ramé]]\n|r45 [[Fichier:Petit carton jaune.png]]\n|90\n|-\n|[[Autre]]\n|\n|12 {{subon}}\n|}"
    first, second = playing_time(page, 2)
    assert [(p.title, p.started, p.minute) for p in first] == [("Fabien Barthez", True, "90"), ("Ulrich Ramé", False, "45")]
    assert [(p.title, p.started) for p in second] == [("Ulrich Ramé", True), ("Autre", False)]


def test_callup_list_and_gatherings():
    player, = parse_callup("{{Feff sélection joueur|num=1|prénom=Brice|nom=Samba|dab=football, 1994|pos=G|sél=2|but=0|club={{FRA-d}} [[Racing Club de Lens|RC Lens]]}}")
    assert (player["title"], player["name"], player["position"], player["caps"], player["club"]) == ("Brice Samba (football, 1994)", "Brice Samba", "GK", 2, "RC Lens")
    assert [len(g) for g in gatherings([date(2026, 9, 28), date(2026, 9, 25), date(2026, 10, 2), date(2026, 11, 12)])] == [3, 1]


def test_selectors_replace_the_table_and_a_silent_wikidata_changes_nothing():
    import duckdb

    from openfootball.db import migrate
    from openfootball.selection import import_selectors

    class Wikidata:
        rows: list = []
        queries: list = []

        def query(self, sparql):
            self.queries.append(sparql)
            return self.rows

    wd, con = Wikidata(), duckdb.connect(":memory:")
    migrate(con)
    wd.rows = [{"club": "http://www.wikidata.org/entity/Q47774", "coach": "http://www.wikidata.org/entity/Q508711", "coachLabel": "Didier Deschamps", "start": "2012-07-08T00:00:00Z", "end": "2026-07-19T00:00:00Z"},
               {"club": "http://www.wikidata.org/entity/Q47774", "coach": "http://www.wikidata.org/entity/Q1835", "coachLabel": "Zinedine Zidane", "start": "2026-07-28T00:00:00Z"}]
    assert import_selectors(con, wd, today=date(2026, 12, 1)) == 2
    assert con.execute("SELECT coach_name, end_date FROM selection_coach ORDER BY start_date DESC").fetchall() == [("Zinedine Zidane", None), ("Didier Deschamps", date(2026, 7, 19))]
    assert wd.queries[0].startswith("# 2026-12-01")
    wd.rows = []
    assert import_selectors(con, wd, today=date(2026, 12, 2), log=lambda *_: None) == 0
    assert con.execute("SELECT count(*) FROM selection_coach").fetchone() == (2,)
