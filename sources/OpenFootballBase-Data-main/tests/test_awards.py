from openfootball.awards import parse_ranking

OLD = """{| class="wikitable"
!Rank
!Name
!Club(s)
!Nationality
!Points
|-
| 1 || [[Franz Beckenbauer]] ||align="left"| {{fbaicon|West Germany}} [[FC Bayern Munich|Bayern Munich]] || {{flag|West Germany}} || 81
|-
|rowspan="2"| 2 || [[Gerd Müller]] ||align="left"| {{fbaicon|West Germany}} [[FC Bayern Munich|Bayern Munich]] || {{flag|West Germany}} ||rowspan="2"| 79
|-
| [[Günter Netzer]] ||align="left"| {{fbaicon|West Germany}} [[Borussia Mönchengladbach]] || {{flag|West Germany}}
|}"""


def test_edition_ancienne_colonne_name_et_egalite():
    rows = parse_ranking(OLD)
    assert [(r["rank"], r["player"], r["points"]) for r in rows] == [(1, "Franz Beckenbauer", 81), (2, "Gerd Müller", 79), (2, "Günter Netzer", 79)]
    assert rows[0]["club_link"] == "FC Bayern Munich"


from openfootball.awards import award_tables, parse_team_sections, parse_world_xi

WINNERS = """{| class="wikitable"
|-
!Season
!Player
!Club
|-
|[[1973–74 in English football|1973–74]] || {{sortname|Norman|Hunter}} || [[Leeds United A.F.C.|Leeds United]]
|-
|[[1999–2000]] || {{sortname|Roy|Keane}} || [[Manchester United F.C.|Manchester United]]
|}"""


def test_lauréats_saison_annee_de_fin_et_rang_un():
    rows = award_tables(WINNERS)[0]
    assert [(r["year"], r["rank"], r["player"]) for r in rows] == [(1974, 1, "Norman Hunter"), (2000, 1, "Roy Keane")]


def test_modele_non_referme_n_avale_pas_la_ligne():
    wt = """{| class="wikitable"
|-
!Year
!
!Player
!Club
|-
| [[2014–15 in English football|2014–15]] || {{sort|ENG|{{flagicon|ENG}}}} || {{sortname|Eden|Hazard}} || [[Chelsea F.C.|Chelsea]]
|-
| [[2015–16 in English football|2015–16]] || {{sort|{{flagicon|ALG}}|| align="left" | {{sortname|Riyad|Mahrez}} || align="left" |[[Leicester City F.C.|Leicester City]]
|}"""
    assert [(r["year"], r["player"]) for r in award_tables(wt)[0]] == [(2015, "Eden Hazard"), (2016, "Riyad Mahrez")]


TOTY = """== Team of the Year 2001 ==
{| class="wikitable"
! Player
! Team(s)
! Appearance
|-
| {{flagicon|ESP}} [[Santiago Cañizares]]
| {{fbaicon|ESP}} [[Valencia CF|Valencia]]
| 1st
|-
| {{flagicon|ROU}} [[Cosmin Contra]]
| {{fbaicon|ESP}} [[Deportivo Alavés|Alavés]] <br> {{fbaicon|ITA}} [[AC Milan|Milan]]
| 1st
|}"""


def test_onze_uefa_une_section_par_annee():
    rows = parse_team_sections(TOTY)
    assert [(r["year"], r["rank"], r["player"], r["club"]) for r in rows] == [(2001, 1, "Santiago Cañizares", "Valencia"), (2001, 2, "Cosmin Contra", "Alavés")]


XI = """== FIFPRO Men's World 11 ==
{| class="wikitable"
!Year
!Goalkeeper (club)
!Defenders (clubs)
!Midfielders (clubs)
!Forwards (clubs)
|-
|2005
||{{flagicon|BRA}} [[Dida (footballer, born 1973)|Dida]] ''([[AC Milan|Milan]])''
|{{flagicon|ITA}} [[Paolo Maldini]] ''([[AC Milan|Milan]])''<br />{{flagicon|ENG}} [[John Terry]] ''([[Chelsea F.C.|Chelsea]])''
|{{flagicon|FRA}} [[Zinedine Zidane]] ''([[Real Madrid CF|Real Madrid]])''
|{{flagicon|BRA}} [[Ronaldinho]] ''([[FC Barcelona|Barcelona]])''
|}"""


def test_onze_fifpro_lecture_case_par_case():
    rows = parse_world_xi(XI)
    assert [(r["year"], r["rank"], r["player"], r["club"]) for r in rows] == [
        (2005, 1, "Dida", "Milan"), (2005, 2, "Paolo Maldini", "Milan"), (2005, 3, "John Terry", "Chelsea"),
        (2005, 4, "Zinedine Zidane", "Real Madrid"), (2005, 5, "Ronaldinho", "Barcelona")]
