"""Section « Career statistics » : cellules fusionnées, en-têtes sur deux niveaux, notes {{efn}}, tirets."""
from openfootball.parse.stats import parse_club_stats, parse_national_stats

CLUB = """==Career statistics==
===Club===
{| class="wikitable"
|+ Appearances and goals by club, season and competition
!rowspan=2|Club
!rowspan=2|Season
!colspan=3|League
!colspan=2|National cup
!colspan=2|Continental
!colspan=2|Total
|-
!Division||Apps||Goals||Apps||Goals||Apps||Goals||Apps||Goals
|-
|[[Sporting CP]]
|[[2002–03 Sporting CP season|2002–03]]
|[[Primeira Liga]]
|25||3||3||2||3{{efn|One in [[UEFA Champions League]]}}||0||31||5
|-
|rowspan=2|[[Real Madrid CF|Real Madrid]]
|[[2010–11 Real Madrid CF season|2010–11]]
|La Liga
|34||40{{efn|Does not include one goal.|name=goal}}
||8||7||colspan="2"|—||54||53
|-
|2011–12
|La Liga
|38||46||5||3||colspan=2|—||43||49
|-
!colspan="3"|Career total
!97!!86!!16!!12!!3!!0!!128!!107
|}
===International===
{| class="wikitable"
|+ Appearances and goals by national team and year
|-
! National team !! Year !! Apps !! Goals
|-
|rowspan="2"|[[France national football team|France]]
| 2008 || 1 || 0
|-
| 2009 || 7 || 2
|-
! colspan=2 | Total !! 8 !! 2
|}
==Honours==
"""


def test_club_stats():
    s = parse_club_stats(CLUB)
    assert [(x.club, x.season, x.group, x.apps, x.goals) for x in s] == [
        ("Sporting CP", "2002–03", "League", 25, 3), ("Sporting CP", "2002–03", "National cup", 3, 2), ("Sporting CP", "2002–03", "Continental", 3, 0),
        ("Real Madrid", "2010–11", "League", 34, 40), ("Real Madrid", "2010–11", "National cup", 8, 7),
        ("Real Madrid", "2011–12", "League", 38, 46), ("Real Madrid", "2011–12", "National cup", 5, 3)]
    assert s[3].club_link == "Real Madrid CF" and s[0].division == "Primeira Liga"


def test_national_stats():
    s = parse_national_stats(CLUB)
    assert [(x.team, x.year, x.group, x.apps, x.goals) for x in s] == [("France", "2008", "Total", 1, 0), ("France", "2009", "Total", 7, 2)]


def test_import_stats_is_idempotent():
    import duckdb
    from openfootball.db import migrate
    from openfootball.sources.wikipedia import Page
    from openfootball.stats import import_stats

    class Fake:
        def get_pages(self, titles):
            return [Page(title=t, exists=True, resolved_title=t, revid=7, wikitext=CLUB if t == "A" else "") for t in titles]

    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (1, 'A', 'en', 'A'), (2, 'B', 'en', 'B')")
    for _ in range(2):                                           # relancer remplace les lignes, n'en ajoute pas
        assert import_stats(con, Fake(), [(1, "A"), (2, "B")], log=lambda _: None) == (2, 1, 9)
    assert con.execute("SELECT count(*) FROM player_stat_club WHERE player_id = 1").fetchone()[0] == 7
    assert con.execute("SELECT count(*) FROM player_stat_national WHERE player_id = 1").fetchone()[0] == 2
    assert con.execute("SELECT club_rows, national_rows FROM player_stat_source WHERE player_id = 2").fetchone() == (0, 0)


def test_les_mentions_suivantes_prennent_le_lien_du_club():
    import duckdb
    from openfootball.db import migrate
    from openfootball.stats import link_later_mentions

    con = duckdb.connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (1, 'A', 'en', 'A'), (2, 'B', 'en', 'B')")
    con.executemany("INSERT INTO player_stat_club (player_id, seq, club, club_link, season, competition_group) VALUES (?, ?, ?, ?, '2020', 'League')",
                    [(1, 1, "Girona (loan)", "Girona FC"), (1, 2, "Girona", None), (2, 1, "Girona", None),          # un autre joueur ne prête pas son lien
                     (1, 3, "Nacional", "Club Nacional"), (1, 4, "Nacional", "C.D. Nacional"), (1, 5, "Nacional", None)])  # deux liens : on ne choisit pas
    assert link_later_mentions(con) == 1
    assert con.execute("SELECT club_link FROM player_stat_club WHERE seq = 2").fetchone()[0] == "Girona FC"
    assert link_later_mentions(con) == 0


def test_tableaux_italien_espagnol_et_francais():
    it = """==Statistiche==
{| class="wikitable"
|-
!rowspan="2"|Stagione
!rowspan="2"|Squadra
!colspan="3"|Campionato
!colspan="3"|Coppe continentali
!colspan="2"|Totale
|-
!Comp
!Pres
!Reti
!Comp
!Pres
!Reti
!Pres
!Reti
|-
|| gen.-giu. 2023 || [[Genoa Cricket and Football Club|Genoa]] || B || 4 || 1 || - || - || - || 4 || 1
|-
!colspan=2 | Totale carriera || || 4 || 1 || || - || - || 4 || 1
|}"""
    assert [(r.season, r.club, r.group, r.apps, r.goals) for r in parse_club_stats(it, "it")] == [("2022–23", "Genoa", "League", 4, 1)]
    es = """==Estadísticas==
{| class="wikitable"
|-
!rowspan=2|Club
!rowspan=2|Temporada
!colspan=2|Liga
!colspan=2|Copas<br>internacionales
|-
!Part.
!Goles
!Part.
!Goles
|-
|[[K. A. A. Gante]]<br>{{small|{{BEL}}}}
|2018-19
|23||5||4||0
|}"""
    assert [(r.club, r.group, r.apps) for r in parse_club_stats(es, "es")] == [("K. A. A. Gante", "League", 23), ("K. A. A. Gante", "Continental", 4)]
    fr = """==Statistiques==
{{Fstats début}}
{{Fstats|2022-2023|[[Olympique lyonnais]]{{équipe réserve}}|France|National 2|20|8|pch=1|-|-}}
{{Fstats|2023-2024|Pau FC|France|Ligue 2|32|9|2|0|mse=3|bse=1}}
{{Fstats total|52|17|2|0}}
{{Fstats fin}}"""
    assert [(r.club, r.club_link, r.group, r.apps, r.assists) for r in parse_club_stats(fr, "fr")] == [
        ("Olympique lyonnais II", None, "League", 20, 1), ("Pau FC", "Pau FC", "League", 32, None), ("Pau FC", "Pau FC", "National cup", 2, None)]


def test_fusion_des_tableaux():
    from openfootball.parse.stats import ClubStat
    from openfootball.stats import merge_tables

    def row(season, club, apps, group="League", assists=None, goals=0):
        return ClubStat(club, club, season, None, group, apps, goals, assists)

    qids = {"Genoa": "Q1", "Genoa CFC": "Q1", "Pisa": "Q2", "Lille": "Q3"}
    en = [row("2024–25", "Genoa", 30), row("2024–25", "Genoa", 2, "National cup"), row("2024–25", "Genoa", 1, "League cup"), row("2025–26", "Genoa", 10)]
    it = [row("2023–24", "Pisa", 20),                                    # saison absente de l'anglais : ajoutée
          row("2024–25", "Genoa CFC", 30, assists=4), row("2024–25", "Genoa CFC", 3, "National cup"),   # même total découpé autrement : pas de double compte
          row("2025–26", "Genoa CFC", 14)]                               # plus à jour : remplace
    rows, used = merge_tables({"en": en, "it": it}, None, qids)
    assert [(r.season, r.club, r.group, r.apps, r.assists) for r in rows] == [
        ("2023–24", "Pisa", "League", 20, None), ("2024–25", "Genoa", "League", 30, 4), ("2024–25", "Genoa", "National cup", 2, None),
        ("2024–25", "Genoa", "League cup", 1, None), ("2025–26", "Genoa", "League", 14, None)]
    assert used == {"it": 3, "en": 3}          # deux lignes reprises, une passe prêtée

    extra = [row("2025–26", "Lille", 5), row("2025", "Genoa CFC", 9), row("2025–26", "Genoa II", 3), row("2025–26", "Inconnu", 7)]
    rows, _ = merge_tables({"en": en, "es": extra}, None, qids)          # saison déjà couverte : rien n'y est ajouté (même club, autre nom ?)
    assert [(r.club, r.apps) for r in rows if r.season.startswith("2025")] == [("Genoa", 10)]

    wrong = [row("2024–25", "Genoa", 30), row("2024–25", "Genoa", 17), row("2022–23", "Pisa", 5), row("2022–23", "Pisa", 5)]          # saison fausse, ligne recopiée
    rows, _ = merge_tables({"en": en, "it": wrong}, None, qids)
    assert [(r.season, r.apps) for r in rows if r.group == "League"] == [("2022–23", 5), ("2024–25", 30), ("2025–26", 10)]

    poorer = [row("2025–26", "Genoa", 12, goals=0), row("2024–25", "Genoa", 40)]          # plus de matchs mais des coupes en moins : rien n'est retiré
    rows, _ = merge_tables({"en": en, "es": poorer}, None, qids)
    assert [(r.season, r.group, r.apps) for r in rows if r.season == "2024–25"] == [("2024–25", "League", 30), ("2024–25", "National cup", 2), ("2024–25", "League cup", 1)]

    rows, used = merge_tables({"en": en, "es": [row("2024–25", "Genoa", 30, assists=5)]}, None, qids)          # la page qui prête ses passes est citée
    assert rows[0].assists == 5 and used == {"en": 4, "es": 1}

    youth = [row("2012–13", "Pisa", 26)]
    assert merge_tables({"en": en, "it": youth}, None, qids, 2020)[0] == en          # avant les débuts seniors : matchs de formation
    assert merge_tables({"it": youth + [row("2020–21", "Pisa", 90)]}, None, qids, 2020)[0] == [row("2020–21", "Pisa", 90)]
    assert merge_tables({"en": en, "it": it}, 30, qids)[0] == en       # la fusion dépasse la carrière : on revient à la base
    assert merge_tables({"it": [row("2025–26", "Pisa", 300)]}, 40, qids) == ([], {})          # bien au-dessus de la carrière
    assert merge_tables({"it": [row("2020–21", "Pisa", 58)]}, 187, qids) == ([], {})          # sans page anglaise : trop partiel
    both, _ = merge_tables({"it": [row("2020–21", "Pisa", 90)], "es": [row("2021–22", "Genoa", 80)]}, 187, qids)
    assert [r.apps for r in both] == [90, 80]                            # deux pages partielles qui se complètent

    split = [row("2014–15", "Pisa (loan)", 15), ClubStat("Pisa", None, "2014–15", None, "League", 17, 0, None)]          # prêt puis transfert, club lié une fois
    assert [r.apps for r in merge_tables({"en": split, "it": [row("2014–15", "Pisa", 32)]}, None, qids)[0]] == [15, 17]

    keeper = [row("2022–23", "Pisa", 34, goals=29)]                      # page d'un gardien : buts encaissés
    assert merge_tables({"en": en, "es": keeper}, None, qids, career_goals=0)[0] == en
    assert merge_tables({"en": en, "fr": [row("2021–21", "Pisa", 32)]}, None, qids)[0] == en          # saison mal écrite

    base = [row("2013", "Pisa", 37, goals=20), row("2013–14", "Pisa", 29, goals=15)]
    late = [row("2013–14", "Pisa", 37, goals=20), row("2014–15", "Pisa", 29, goals=15)]          # page décalée d'une saison
    assert merge_tables({"en": base, "fr": late}, None, qids, career_clubs=[("Pisa", "Pisa", 66)])[0] == base
    same = [row("2020–21", "Pisa", 34, goals=0)]                                                  # deux saisons identiques, sans carrière pour borner
    assert len(merge_tables({"en": same, "it": same + [row("2021–22", "Pisa", 34, goals=0)]}, None, qids)[0]) == 2

    spread = [row("2013–14", "Pisa", 4), row("2014–15", "Pisa", 34)]                              # total du club sur une seule saison
    assert merge_tables({"en": spread, "it": [row("2013–14", "Pisa", 38)]}, None, qids, career_clubs=[("Pisa", "Pisa", 38)])[0] == spread


def test_championnat_d_etat_n_efface_pas_le_championnat():
    page = """==Career statistics==
{| class="wikitable"
!rowspan="2"|Club
!rowspan="2"|Season
!colspan="2"|League
!colspan="2"|State league
|-
!Apps!!Goals!!Apps!!Goals
|-
|[[CR Flamengo|Flamengo]]
|2022
|29||1||13||0
|-
|[[Wolves]]
|2023–24
|34||2||colspan="2"|—
|}"""
    assert [(r.season, r.group, r.apps) for r in parse_club_stats(page)] == [("2022", "League", 29), ("2022", "State league", 13), ("2023–24", "League", 34)]
    fr = """==Statistiques==
{{Fstats|2022-2023|[[Wolves]]|Angleterre|PL|11|1}}
=== En sélection ===
{{Fstats|2022-2023|Brésil|Brésil|-|1|0}}"""
    assert [r.club for r in parse_club_stats(fr, "fr")] == ["Wolves"]


def test_section_sous_un_autre_titre():
    from openfootball.parse.stats import _section
    page = "==Club career==\ntext\n==Statistics==\n===Club===\n{|\n|a\n|}\n==References==\nx"
    assert "===Club===" in _section(page) and "References" not in _section(page)
    both = "==Statistics==\nautre\n==Career statistics==\nbon\n==Honours==\nz"
    assert _section(both).strip() == "bon"                                # « Career statistics » l'emporte


def test_balise_ref_avec_barre_dans_le_nom():
    from openfootball.parse.squad import clean
    text = 'a<ref name="14/15"/>b\n{|\n|x\n|}\nc<ref>note</ref>d<ref name=y>z</ref>'
    assert clean(text) == "ab\n{|\n|x\n|}\ncd"


def test_annee_de_saison_du_palmares():
    from openfootball.honours import season_start
    assert season_start("2003–04 Ligue 1") == 2003 and season_start("2019 Campeonato Brasileiro Série A") == 2019
    assert season_start("1970–71 European Cup") == 1970 and season_start("Ligue 1") is None


def test_vainqueur_dans_l_infobox_de_la_saison():
    from openfootball.honours import infobox_winner
    page = "{{Infobox football league season\n|season = 2024–25\n|champions = [[Paris Saint-Germain FC|Paris Saint-Germain]]<br>13th title\n|relegated = x\n}}"
    assert infobox_winner(page) == ("Paris Saint-Germain FC", "Paris Saint-Germain")
    assert infobox_winner("{{Infobox\n|winners = {{fbaicon|ESP}} [[Real Madrid CF|Real Madrid]]\n}}") == ("Real Madrid CF", "Real Madrid")
    assert infobox_winner("{{Infobox\n|season = 2025–26\n}}") is None


def test_classement_du_ballon_d_or():
    from openfootball.awards import parse_ranking
    page = ("{| class=\"wikitable\"\n! Rank !! Player !! Club(s) !! Points\n|-\n| 1 || {{flagicon|ARG}} [[Lionel Messi]] || {{fbaicon|ESP}} [[FC Barcelona|Barcelona]] || 686\n"
            "|-\n| 2 || {{sortname|Virgil|van Dijk}} || {{fbaicon|ENG}} [[Liverpool F.C.|Liverpool]] || 679\n|-\n| 3rd || [[Cristiano Ronaldo]] || [[Juventus FC|Juventus]]<br>[[X]] || 476\n|}")
    got = parse_ranking(page)
    assert [(r["rank"], r["player"], r["club_link"], r["points"]) for r in got] == [
        (1, "Lionel Messi", "FC Barcelona", 686), (2, "Virgil van Dijk", "Liverpool F.C.", 679), (3, "Cristiano Ronaldo", "Juventus FC", 476)]
    assert parse_ranking("{|\n! A !! B\n|-\n| x || y\n|}") == []


def test_titres_en_selection():
    from openfootball.nationals import champion, players, team_section
    assert champion("{{Infobox\n|champion = France|champion-flagvar=1974\n}}") == "France"
    assert champion("{{Infobox\n|champion = FRA\n}}") == "France"
    assert champion("{{Infobox\n|champions = [[Argentina national football team|Argentina]]\n}}") == "Argentina"
    page = ("==Group A==\n===Brazil===\n{{nat fs start}}\n{{nat fs player|no=1|pos=GK|name=[[Taffarel]]}}\n{{nat fs end}}\n"
            "===France===\n{{nat fs start}}\n{{nat fs player|no=6|pos=MF|name=[[Patrick Vieira]]|age=22}}\n{{nat fs g player|no=10|pos=MF|name=[[Zinedine Zidane]]}}\n{{nat fs end}}\n"
            "===Italy===\n{{nat fs player|no=1|name=[[Buffon]]}}\n")
    got = players(team_section(page, "France"))
    assert [(g["name"], g["no"], g["pos"]) for g in got] == [("Patrick Vieira", 6, "MF"), ("Zinedine Zidane", 10, "MF")]


def test_equipe_victorieuse_sous_son_nom():
    from openfootball.nationals import champion
    for code, name in (("FRG", "West Germany"), ("TCH", "Czechoslovakia"), ("NED", "Netherlands"), ("US", "United States")):
        assert champion("{{Infobox\n|champion = %s\n}}" % code) == name


def test_titre_vacant_retire_du_palmares():
    import duckdb
    from openfootball.honours import drop_vacant
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE competition (id INTEGER, code VARCHAR)")
    con.execute("CREATE TABLE competition_winner (competition_id INTEGER, season_start INTEGER, winner_qid VARCHAR)")
    con.execute("INSERT INTO competition VALUES (1, 'FRA-L1'), (2, 'ITA-SA')")
    con.execute("INSERT INTO competition_winner VALUES (1, 1992, 'Q132885'), (1, 1993, 'Q1'), (2, 2004, 'Q1'), (2, 2005, 'Q2')")
    assert drop_vacant(con, log=lambda _: None) == 2
    assert con.execute("SELECT competition_id, season_start FROM competition_winner ORDER BY 1, 2").fetchall() == [(1, 1993), (2, 2005)]


def test_cellule_saison_avec_entete_colle_ne_decale_pas_les_colonnes():
    """`|!colspan="2"|[[2010 …|2010]]` (source de Nukri Revishvili) : la saison ne doit pas être lue comme un nombre de matches."""
    wikitext = """==Career statistics==
{| class="wikitable"
!rowspan=2|Club!!rowspan=2|Season!!colspan=2|League!!colspan=2|Cup!!colspan=2|Total
|-
!Apps!!Goals!!Apps!!Goals!!Apps!!Goals
|-
| rowspan="2" |[[FC Anzhi Makhachkala|Anzhi Makhachkala]]
|!colspan="2"|[[2010 Russian Premier League|2010]]
|14||0||0||0||14||0
|-
|!colspan="2"|[[2011–12 Russian Premier League|2011–12]]
|26||2||3||0||29||2
|}"""
    rows = parse_club_stats(wikitext)
    league = [(r.season, r.apps, r.goals) for r in rows if r.group == "League"]
    assert league == [("2010", 14, 0), ("2011–12", 26, 2)]


def test_buts_impossibles_vides():
    from openfootball.stats import implausible_goals
    assert implausible_goals(11, 100) and implausible_goals(1, 44)
    assert not implausible_goals(10, 30) and not implausible_goals(2, 6) and not implausible_goals(None, 40) and not implausible_goals(5, None)


def test_entetes_inverses_ou_au_singulier():
    page = """==Career statistics==
{| class="wikitable"
!rowspan="2"|Club
!rowspan="2"|Season
!colspan="3"|League
!colspan="2"|Cup
|-
!Division!!Goals!!Apps!!App!!Goal
|-
|[[Boca Juniors]]
|2021
|Primera
|27||0||2||1
|}"""
    assert [(r.group, r.apps, r.goals) for r in parse_club_stats(page)] == [("League", 27, 0), ("Cup", 2, 1)]

    stray = """==Career statistics==
{| class="wikitable"
! rowspan=2 | Season || ! rowspan=2 | Club || ! colspan=2 | League
|-
! App !! Goals
|-
|2005–06||[[FC Nitra|Nitra]]||25||1
|}"""
    assert [(r.club, r.apps, r.goals) for r in parse_club_stats(stray)] == [("Nitra", 25, 1)]


def test_buts_contredits_par_la_carriere_sont_vides():
    import duckdb
    from openfootball.db import migrate
    from openfootball.stats import clean_contradicted_goals
    con = duckdb.connect()
    migrate(con)
    con.execute("INSERT INTO player (id, name) VALUES (1, 'Gardien'), (2, 'Buteur')")
    con.execute("INSERT INTO player_career (id, player_id, seq, club_name, apps, goals, source_lang, source_title) VALUES (1, 1, 1, 'A', 300, 0, 'en', 'a'), (2, 2, 1, 'A', 100, 30, 'en', 'b')")
    con.execute("INSERT INTO player_stat_club (player_id, seq, club, season, competition_group, apps, goals) VALUES (1, 1, 'A', '2015–16', 'League', 22, 12), (2, 1, 'A', '2015–16', 'League', 30, 40)")
    assert clean_contradicted_goals(con) == 1
    assert con.execute("SELECT goals FROM player_stat_club ORDER BY player_id").fetchall() == [(None,), (40,)]
