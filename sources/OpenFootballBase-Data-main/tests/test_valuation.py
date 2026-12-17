from datetime import date

from openfootball.db import connect, migrate
from openfootball.ratings import compute_ratings
from openfootball.valuation import compute_values, parse_uefa_ranking

PAGE = """===Current ranking===
As of 8 December 2026, the coefficients are as follows:
{| class="wikitable"
! Ranking
|-
! 2027
|-
|1 ||1
|{{flagicon|ENG}} [[England]] <ref>x</ref>
|23.000
|17.375
|'''109.241'''<!--comment 99.999-->
|-
|2 ||2
|{{flagicon|ITA}} [[Italy]]
|20.000
|93.874
|}
"""


def test_classement_uefa_lit_le_total_de_chaque_association():
    assert parse_uefa_ranking(PAGE) == [("ENG", 109.241), ("ITA", 93.874)]


def _base():
    con = connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO uefa_country_coefficient VALUES ('ENG', 1, 100.0, 'x'), ('MLT', 2, 4.0, 'x')")
    con.execute("INSERT INTO country (code, name_en, name_fr) VALUES ('ENG', 'England', 'Angleterre'), ('MLT', 'Malta', 'Malte')")
    con.execute("INSERT INTO club (id, name_en, wikipedia_title, country_code) VALUES (1, 'Grand', 'Grand FC', 'ENG'), (2, 'Petit', 'Petit FC', 'MLT')")
    for pid, club, born in ((1, "Grand FC", "2000-01-01"), (2, "Petit FC", "2000-01-01"), (3, "Grand FC", "1988-01-01")):
        con.execute("INSERT INTO player (id, name) VALUES (?, ?)", [pid, f"Joueur {pid}"])
        con.execute("INSERT INTO player_birth (player_id, birth_date, precision) VALUES (?, ?, 3)", [pid, born])
        con.execute("INSERT INTO player_stat_club (player_id, seq, club, club_link, season, competition_group, apps, goals) VALUES (?, 1, 'X', ?, '2026–27', 'League', 20, 5)", [pid, club])
    return con


def test_meme_profil_vaut_plus_dans_un_grand_championnat_et_quand_on_est_jeune():
    con = _base()
    compute_ratings(con, log=lambda m: None)
    assert compute_values(con, today=date(2026, 12, 9), log=lambda m: None) == 3
    assert {r[0] for r in con.execute("SELECT season FROM player_value").fetchall()} == {'2026–27'}
    v = dict(con.execute("SELECT player_id, score FROM player_value").fetchall())
    assert v[1] > v[2]                      # même âge et mêmes stats : le championnat fort pèse
    assert v[1] > v[3]                      # même club et mêmes stats : le plus jeune vaut plus
    assert all(0 <= i <= 100 for (i,) in con.execute("SELECT value_index FROM player_value").fetchall())


def test_un_prix_de_transfert_rapproche_la_valeur_du_joueur_puis_s_estompe():
    import math
    from openfootball.valuation import _anchor_on_fees
    con = connect(":memory:")
    migrate(con)
    con.execute("INSERT INTO player (id, name) VALUES (1, 'A'), (2, 'B')")
    for pid in (1, 2):
        for y in range(2018, 2024):
            con.execute("INSERT INTO player_value (player_id, season, value_index, score, value_eur) VALUES (?, ?, 50, ?, 10000000)",
                        [pid, f"{y}–{str(y + 1)[2:]}", math.log(1e7)])
    # joueur 1 : transféré 30 M€ l'été 2020 (« 2020/21 »), le modèle disait 10 M€ à la fin de 2019–20 ; joueur 2 : prix non communiqué
    con.execute("""INSERT INTO transfer (id, season, transfer_window, country, kind, player_name, player_id, fee_kind, fee_eur, source_title)
                   VALUES (1, '2020/21', 'summer', 'ENG', 'transfer', 'A', 1, 'fee', 30000000, 'x'), (2, '2020/21', 'summer', 'ENG', 'transfer', 'B', 2, 'undisclosed', NULL, 'x')""")
    _anchor_on_fees(con)
    v = {s: e for s, e in con.execute("SELECT season, value_eur FROM player_value WHERE player_id = 1").fetchall()}
    assert v["2019–20"] > 14_000_000 > v["2018–19"] > 9_000_000     # la saison du transfert monte le plus (poids 0,38 : 10 M€ x 3^0,38 = 15 M€), la plus lointaine à peine
    assert v["2020–21"] > v["2021–22"] > v["2023–24"]                  # l'effet décroît
    assert all(e == 10_000_000 for (e,) in con.execute("SELECT value_eur FROM player_value WHERE player_id = 2").fetchall())
