"""Choix de la meilleure photo : définition et cadrage, jamais de dégradation."""
import duckdb
import pytest

from openfootball import best_photo
from openfootball.best_photo import best_photos, choose, crop_factor, photo_score
from openfootball.careers import _write_profile
from openfootball.db import migrate
from openfootball.sources.wikipedia import Page


@pytest.fixture
def con():
    c = duckdb.connect(":memory:")
    migrate(c)
    c.execute("INSERT INTO player (id, name, link_lang, link_title) VALUES (1, 'Un', 'en', 'Un'), (2, 'Deux', 'en', 'Deux')")
    return c


def img(w, h, name="x"):
    return {"url": f"u/{name}", "page": f"p/{name}", "license": "CC BY-SA 4.0", "author": "A", "free": True, "width": w, "height": h}


def test_a_full_body_photo_scores_far_below_a_portrait_of_the_same_size():
    assert crop_factor(1000, 2000) < 0.2 and crop_factor(800, 1000) == 1.0 and crop_factor(3000, 2000) < 0.9
    assert photo_score(800, 1000) > 4 * photo_score(1000, 2000)


def test_more_pixels_score_higher_for_the_same_framing():
    assert photo_score(2000, 2500) > photo_score(800, 1000) > photo_score(200, 250)


@pytest.mark.parametrize("current,free,cands,expected", [
    ("Corps.jpg", None, {"Corps.jpg": img(1000, 2000), "Visage.jpg": img(800, 1000)}, "Visage.jpg"),           # le portrait remplace la photo en pied
    ("Visage.jpg", None, {"Corps.jpg": img(1000, 2000), "Visage.jpg": img(800, 1000)}, None),                  # l'actuelle est déjà la meilleure
    ("A.jpg", None, {"A.jpg": img(800, 1000), "B.jpg": img(900, 1100)}, None),                                  # écart trop faible : on ne change pas
    ("A.jpg", None, {"A.jpg": img(300, 375), "B.jpg": img(2400, 3000)}, "B.jpg"),                               # vraiment petite : une photo bien plus grande la remplace
    ("A.jpg", None, {"A.jpg": img(1000, 1330), "B.jpg": img(2000, 2000)}, None),                                # Xavi : plus de pixels ne suffisent pas (A n'est pas petite)
    ("A.jpg", None, {"A.jpg": img(300, 375), "B.jpg": img(2000, 700)}, None),                                   # petite mais l'autre est très large : moins bien cadrée, jamais
    ("A.jpg", None, {"A.jpg": img(300, 375), "B.jpg": img(500, 600)}, None),                                    # petite mais pas 4 fois plus de pixels
    (None, None, {"B.jpg": img(500, 600)}, "B.jpg"),                                                            # sans photo : la meilleure
    ("Perdue.jpg", False, {"B.jpg": img(500, 600)}, "B.jpg"),                                                   # l'actuelle n'est pas libre : remplacée
    ("Inconnue.jpg", None, {"B.jpg": img(500, 600)}, None),                                                     # non vérifiée : gardée
    ("Corps.jpg", None, {}, None),
])
def test_choose(current, free, cands, expected):
    assert choose(current, free, cands) == expected


def test_a_published_free_photo_survives_a_reread_of_the_english_infobox(con):
    con.execute("INSERT INTO player_profile (player_id, full_name, image_file, image_url, image_free) VALUES (1, 'Nom fr', 'Choisie.jpg', 'u', NULL)")
    _write_profile(con, 1, "{{Infobox football biography\n| name = X\n| image = Anglaise.jpg\n}}")
    assert con.execute("SELECT full_name, image_file FROM player_profile WHERE player_id = 1").fetchone() == ("Nom fr", "Choisie.jpg")


def test_a_photo_without_address_is_replaced_by_the_english_one(con):
    con.execute("INSERT INTO player_profile (player_id, image_file) VALUES (1, 'Ancienne.jpg')")
    _write_profile(con, 1, "{{Infobox football biography\n| name = X\n| image = Anglaise.jpg\n}}")
    assert con.execute("SELECT image_file FROM player_profile WHERE player_id = 1").fetchone()[0] == "Anglaise.jpg"


def test_best_photos_replaces_a_full_body_photo_by_a_foreign_portrait(con, monkeypatch):
    con.execute("INSERT INTO player_profile (player_id, image_file, image_url, image_free) VALUES (1, 'Corps.jpg', 'u', true), (2, 'Seul.jpg', 'u', true)")
    page = Page(title="X", exists=True, wikitext="{{Infobox Footballeur\n| image = Visage.jpg\n}}")
    monkeypatch.setattr(best_photo, "_pages", lambda wp, todo, log: [page for _ in todo])
    sizes = {"Corps.jpg": img(1000, 2000, "c"), "Visage.jpg": img(800, 1000, "v"), "Seul.jpg": img(500, 800, "s")}
    monkeypatch.setattr(best_photo, "free_sized_images", lambda wp, names: {n: sizes[n] for n in names if n in sizes})
    r = best_photos(con, {"fr": object()}, {1: {"fr": "X"}, 2: {}}, [1, 2], images=object(), log=lambda s: None)
    assert (r.players, r.contested, r.changed, r.by_crop) == (2, 1, 1, 1)
    assert con.execute("SELECT image_file, image_url, image_free FROM player_profile ORDER BY player_id").fetchall() == [("Visage.jpg", "u/v", True), ("Seul.jpg", "u", True)]


def test_dry_run_writes_nothing(con, monkeypatch):
    con.execute("INSERT INTO player_profile (player_id, image_file, image_url, image_free) VALUES (1, 'Corps.jpg', 'u', true)")
    page = Page(title="X", exists=True, wikitext="{{Infobox Footballeur\n| image = Visage.jpg\n}}")
    monkeypatch.setattr(best_photo, "_pages", lambda wp, todo, log: [page for _ in todo])
    sizes = {"Corps.jpg": img(1000, 2000), "Visage.jpg": img(800, 1000)}
    monkeypatch.setattr(best_photo, "free_sized_images", lambda wp, names: {n: sizes[n] for n in names if n in sizes})
    r = best_photos(con, {"fr": object()}, {1: {"fr": "X"}}, [1], images=object(), dry_run=True, log=lambda s: None)
    assert r.changed == 1 and con.execute("SELECT image_file FROM player_profile").fetchone()[0] == "Corps.jpg"
