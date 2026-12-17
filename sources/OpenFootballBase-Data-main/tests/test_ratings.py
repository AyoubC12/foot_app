from openfootball.db import connect, migrate
from openfootball.ratings import compute_ratings


def _base():
    con = connect(":memory:")
    migrate(con)
    for i, name in ((1, "Gardien A"), (2, "Attaquant B"), (3, "Sans stats C")):
        con.execute("INSERT INTO player (id, name) VALUES (?, ?)", [i, name])
    for pid, goals in ((1, 40), (2, 40)):                      # même nombre de matchs et de buts, une seule fois gardien
        con.execute("INSERT INTO player_stat_club (player_id, seq, club, season, competition_group, apps, goals) VALUES (?, 1, 'X', '2010–11', 'League', 100, ?)", [pid, goals])
    return con


def test_chaque_joueur_a_une_carte_meme_sans_stats():
    con = _base()
    assert compute_ratings(con, log=lambda m: None) == 3
    rows = {r[0]: r[1:] for r in con.execute("SELECT player_id, tier, rating FROM player_rating").fetchall()}
    assert set(rows) == {1, 2, 3}
    assert rows[3][0] == "bleu" and 45 <= rows[3][1] <= 59


def test_notes_dans_la_fourchette_du_niveau():
    con = _base()
    compute_ratings(con, log=lambda m: None)
    for tier, rating in con.execute("SELECT tier, rating FROM player_rating").fetchall():
        assert 45 <= rating <= 99
