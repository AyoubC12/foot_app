from datetime import date

from openfootball.teams import parse_current_squad, parse_honours, parse_infobox, team_name


def test_only_senior_mens_teams_are_kept():
    assert team_name("Chile national football team") == "Chile"
    assert team_name("United States men's national soccer team") == "United States"
    for other in ("France national under-21 football team", "France women's national football team", "England national football B team"):
        assert team_name(other) is None, other


def test_infobox_reads_fifa_ranking_not_elo():
    rows = ["<tr><th>Nickname</th><td>La Roja<br>(The Red One)</td></tr>", "<tr><th>FIFA ranking</th></tr>",
            "<tr><th>Current</th><td>51<sup>[1]</sup> (25 November 2026)</td></tr>", "<tr><th>Highest</th><td>3 (April 2016)</td></tr>",
            "<tr><th>Elo ranking</th></tr>", "<tr><th>Current</th><td>20</td></tr>", "<tr><th>Copa América</th></tr>",
            "<tr><th>Appearances</th><td>41 (first in 1916)</td></tr>", "<tr><th>Best result</th><td>Champions (2015, 2016)</td></tr>"]
    box = parse_infobox('<table class="infobox vcard">' + "".join(rows) + "</table>", None)
    assert box["nickname"] == "La Roja (The Red One)"
    assert (box["rank"], box["rank_date"], box["rank_high"]) == (51, "25 November 2026", 3)
    assert box["records"] == [["Copa América", "41 (first in 1916)", "Champions (2015, 2016)"]]


def test_honours_leave_friendly_cups_out():
    text = """==Honours==
===Continental===
* '''[[Copa América]]'''
** {{gold1}} '''Champions (2)''': [[2015 Copa América|2015]], [[Copa América Centenario|2016]]
** {{silver2}} Runners-up (1): [[1955 South American Championship|1955]]
===Friendly===
* '''[[Copa del Pacífico]]'''
** Winners (1): 1965
==See also==
"""
    assert parse_honours(text) == [{"competition": "Copa América", "place": 1, "years": "2015, 2016"}, {"competition": "Copa América", "place": 2, "years": "1955"}]


def test_current_squad_with_its_date_and_sortname_players():
    text = """==Players==
===Current squad===
''Caps and goals updated as of November 17, 2026.''
{{nat fs g player|no=1|pos=GK|name={{sortname|Matt|Freese}}|age={{birth date and age|1998|9|2}}|caps=20|goals=0|club=[[New York City FC]]}}
===Recent call-ups===
{{nat fs r player|pos=GK|name=[[Someone Else]]}}
"""
    as_of, players = parse_current_squad(text)
    assert as_of == date(2026, 11, 17)
    assert [(p["name"], p["link"], p["born"], p["caps"], p["club"]) for p in players] == [("Matt Freese", "Matt Freese", date(1998, 9, 2), 20, "New York City FC")]
