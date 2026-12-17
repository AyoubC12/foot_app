from openfootball.clubstats import merge_player
from openfootball.parse.clubstats import competition_group, parse_season_stats


def test_competition_groups():
    labels = ("Premier League", "FA Cup", "EFL Cup", "UEFA Champions League", "Supercopa de España", "Copa del Rey", "Coupe de la Ligue", "Total")
    assert [competition_group(x) for x in labels] == ["League", "National cup", "League cup", "Continental", "Other", "National cup", "League cup", "Total"]


def test_italian_template():
    text = """{{Statistiche dei giocatori
| Competizione1 = Serie A
| Competizione2 = Coppa Italia
| {{Sortname|V.|Adžić|Vasilije Adžić}} {{Sommastat|10|1|0|0 |0|0|0|0}}
| {{Sortname|M.|Perin|Mattia Perin}} {{Sommastat|9|-9|0|0 |1|-3|0|0}}
}}"""
    got = {(s.name, s.group): (s.apps, s.goals) for s in parse_season_stats(text)}
    assert got == {("Vasilije Adžić", "League"): (10, 1), ("Mattia Perin", "League"): (9, None), ("Mattia Perin", "National cup"): (1, None)}


def test_one_table_per_measure():
    text = """===Appearances===
{|class="wikitable"
!No.!!Player!!Premier League!!FA Cup!!Total
|-
|1||[[Robert Sánchez]]||35||5+1||40+1
|-
|2||[[Cole Palmer]]||31+3||2||33+3
|}
===Goalscorers===
{|class="wikitable"
!Rank!!Player!!Premier League!!FA Cup!!Total
|-
|1||[[Cole Palmer]]||15||1||16
|}"""
    got = {(s.name, s.group): (s.apps, s.goals) for s in parse_season_stats(text)}
    assert got == {("Robert Sánchez", "League"): (35, 0), ("Robert Sánchez", "National cup"): (6, 0),
                   ("Cole Palmer", "League"): (34, 15), ("Cole Palmer", "National cup"): (2, 1)}


def _row(season, link, qid, group, apps, goals, assists=None):
    return {"club": link, "club_link": link, "qid": qid, "season": season, "division": None, "competition_group": group, "apps": apps, "goals": goals, "assists": assists}


def _block(season, link, qid, **groups):
    return {"season": season, "club": link, "club_link": link, "qid": qid, "division": "Serie A", "groups": groups}


def test_consolidation_fills_and_advances_but_never_lowers():
    ours = [_row("2025–26", "A", "Q1", "League", 20, 5), _row("2025–26", "A", "Q1", "Cup", 3, 1, 2)]
    got = merge_player(ours, [_block("2025–26", "A bis", "Q1", League=(24, 6, 4), **{"National cup": (1, 0, 0), "League cup": (2, 0, 0)})])
    assert [(r["competition_group"], r["apps"], r["goals"], r["assists"]) for r in got] == [("League", 24, 6, 4), ("Cup", 3, 1, 2)]


def test_consolidation_adds_a_missing_season_in_order():
    ours = [_row("2023–24", "A", "Q1", "League", 20, 5), _row("2025–26", "B", "Q2", "League", 10, 1)]
    got = merge_player(ours, [_block("2024–25", "A bis", "Q1", League=(30, 7, 3))])
    assert [(r["season"], r["club"]) for r in got] == [("2023–24", "A"), ("2024–25", "A"), ("2025–26", "B")]
    assert merge_player([_row("2024–25", "?", None, "League", 30, 7)], [_block("2024–25", "A", "Q1", League=(31, 7, None))]) == [_row("2024–25", "?", None, "League", 30, 7)]


def test_consolidation_ignores_a_page_row_impossible_with_the_rest_of_the_season():
    ours = [_row("2024–25", "A", "Q1", "League", 0, 0), _row("2024–25", "B", "Q2", "League", 31, 3)]
    assert merge_player(ours, [_block("2024–25", "A", "Q1", League=(29, 1, None))]) == ours
