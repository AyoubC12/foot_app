import json

import duckdb
import pytest

from openfootball.backfill import run_backfill
from openfootball.db import migrate
from openfootball.export import export_all, verify_continuity
from openfootball.scopes import load_scopes
from openfootball.store import freeze
from test_backfill import FakeWiki, FakeWikidata, setup_pages


@pytest.fixture
def con():
    c = duckdb.connect(":memory:")
    migrate(c)
    run_backfill(c, load_scopes(["FRA-L1"]), 2023, wp=FakeWiki(setup_pages(missing_en={"Club 3"})),
                 lang_clients={"it": FakeWiki({}), "fr": FakeWiki({})}, wd=FakeWikidata({}),
                 qid_lookup=lambda ts: {t: None for t in ts}, log=lambda s: None)
    c.execute("INSERT INTO known_gap SELECT cs.id, 'page absente', now() FROM club_season cs "
              "JOIN club c ON c.id = cs.club_id WHERE c.wikipedia_title = 'Club 3'")
    return c


def test_export_writes_parquet_and_manifest(con, tmp_path):
    m = export_all(con, tmp_path)
    assert json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8")) == m
    season = m["seasons"]["2023/24"]
    assert season["status"] == "backfill" and season["content_hash"] is None
    assert season["coverage"] == {"club_seasons": 18, "with_squad": 17, "known_gaps": 1}
    squad = season["files"]["squad"]
    assert squad["rows"] == 17 * 14
    assert squad["path"].startswith("squad/2023-24.") and squad["path"].endswith(".parquet")
    assert squad["path"].split(".")[-2] == squad["sha256"][:8]             # le nom suit le contenu
    rows = duckdb.sql(f"SELECT club, player, position, confidence FROM read_parquet('{tmp_path / squad['path']}') "
                      "WHERE club = 'Club 0' AND shirt_number = 1").fetchall()
    assert rows == [("Club 0", "Club 0 1", "GK", "attested")]
    gap = duckdb.sql(f"SELECT season, club, reason FROM read_parquet('{tmp_path / m['tables']['known_gap']['path']}')").fetchall()
    assert gap == [("2023/24", "Club 3", "page absente")]


def test_export_never_publishes_a_building_as_the_city_of_a_club(con, tmp_path):
    con.execute("UPDATE club SET city = 'domaine de Luchin'")
    export_all(con, tmp_path / "a")
    path = next((tmp_path / "a" / "club").glob("*.parquet"))
    assert con.execute("SELECT count(city) FROM read_parquet(?)", [str(path)]).fetchone() == (0,)


def test_export_is_stable_for_unchanged_data(con, tmp_path):
    a = export_all(con, tmp_path / "a")
    b = export_all(con, tmp_path / "b")
    assert a["seasons"]["2023/24"]["files"]["squad"]["path"] == b["seasons"]["2023/24"]["files"]["squad"]["path"]


def test_continuity_guard_blocks_changed_frozen_season(con, tmp_path):
    freeze(con, 1)
    previous = export_all(con, tmp_path / "prev")
    assert previous["seasons"]["2023/24"]["status"] == "frozen"
    assert verify_continuity(previous, previous) == []
    assert verify_continuity(previous, None) == []

    tampered = json.loads(json.dumps(previous))
    tampered["seasons"]["2023/24"]["content_hash"] = "0" * 64
    assert "empreinte modifiée" in verify_continuity(tampered, previous)[0]

    missing = json.loads(json.dumps(previous))
    del missing["seasons"]["2023/24"]
    assert "absente" in verify_continuity(missing, previous)[0]

    reopened = json.loads(json.dumps(previous))
    reopened["seasons"]["2023/24"]["status"] = "open"
    assert "plus figée" in verify_continuity(reopened, previous)[0]


def test_unfrozen_seasons_may_change_between_releases(con, tmp_path):
    previous = export_all(con, tmp_path / "prev")
    new = json.loads(json.dumps(previous))
    new["seasons"]["2023/24"]["content_hash"] = "changed"
    assert verify_continuity(new, previous) == []


def test_pack_archive_contains_manifest_and_every_listed_file(con, tmp_path):
    import tarfile
    from openfootball.export import pack
    m = export_all(con, tmp_path / "out")
    archive = pack(tmp_path / "out", tmp_path / "release" / "openfootballbase-data.tar.gz")
    with tarfile.open(archive) as tar:
        names = set(tar.getnames())
    listed = {f["path"] for s in m["seasons"].values() for f in s["files"].values()} | {t["path"] for t in m["tables"].values()}
    assert "manifest.json" in names and listed <= names


def test_pack_is_reproducible(con, tmp_path):
    from openfootball.export import pack
    export_all(con, tmp_path / "out")
    a = pack(tmp_path / "out", tmp_path / "a.tar.gz").read_bytes()
    b = pack(tmp_path / "out", tmp_path / "b.tar.gz").read_bytes()
    assert a == b


def test_release_ships_a_data_dictionary_covering_every_exported_column(con, tmp_path):
    import tarfile
    from openfootball.export import pack
    m = export_all(con, tmp_path)
    doc = (tmp_path / "SCHEMA.fr.md").read_text(encoding="utf-8")
    en = (tmp_path / "SCHEMA.md").read_text(encoding="utf-8")
    assert "undocumented" not in en and "# OpenFootballBase — data dictionary" in en
    assert m["docs"] == {"schema": "SCHEMA.md", "schema_fr": "SCHEMA.fr.md"}
    assert "non documentée" not in doc, [l for l in doc.splitlines() if "non documentée" in l]     # une colonne sans description
    assert "### `squad`" in doc and "| `player_qid` | VARCHAR |" in doc and "club_season" in doc
    with tarfile.open(pack(tmp_path, tmp_path / "x.tar.gz")) as tar:
        assert {"SCHEMA.md", "SCHEMA.fr.md"} <= set(tar.getnames())


def test_both_data_dictionaries_describe_the_same_tables_and_columns():
    from openfootball.schema_doc import TABLES
    from openfootball.schema_doc_en import TABLES_EN
    assert TABLES.keys() == TABLES_EN.keys()
    for name, (_role, _key, cols) in TABLES.items():
        assert cols.keys() == TABLES_EN[name][2].keys(), name


def test_restore_rebuilds_a_database_that_exports_the_same_release(con, tmp_path):
    from openfootball.restore import compare_with_release, restore_database
    export_all(con, tmp_path / "release")
    counts = restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)
    assert counts["club_season"] == 18 and counts["player_club_season"] == 17 * 14
    assert compare_with_release(tmp_path / "restored.duckdb", tmp_path / "release") == []
    with pytest.raises(FileExistsError):
        restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)


def test_restore_keeps_the_birth_date_of_a_player_only_loaned_out(con, tmp_path):
    from openfootball.restore import compare_with_release, restore_database
    pid = con.execute("SELECT max(id) + 1 FROM player").fetchone()[0]
    con.execute("INSERT INTO player (id, name, wikidata_qid) VALUES (?, 'Loaned Only', 'Q999')", [pid])
    con.execute("INSERT INTO player_wikidata VALUES (?, 'Q999')", [pid])
    con.execute("INSERT INTO player_birth (player_id, birth_date, precision) VALUES (?, DATE '2000-01-15', 11)", [pid])
    con.execute("""INSERT INTO player_club_season (id, player_id, club_season_id, stint, confidence, source, source_section)
                   SELECT max(id) + 1, ?, min(club_season_id), 'loan_out', 'attested', 'wikipedia_season', 'Squad' FROM player_club_season""", [pid])
    export_all(con, tmp_path / "release")
    restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)
    assert compare_with_release(tmp_path / "restored.duckdb", tmp_path / "release") == []


def test_restore_keeps_ratings_and_values(con, tmp_path):
    """Un passage qui ne recalcule pas les cartes et les valeurs (le quotidien) ne doit pas les perdre : la base restaurée les republie."""
    from openfootball.restore import compare_with_release, restore_database
    ids = [r[0] for r in con.execute("SELECT id FROM player ORDER BY id LIMIT 3").fetchall()]
    for i, pid in enumerate(ids):
        con.execute("INSERT INTO player_rating (player_id, tier, rating, position) VALUES (?, 'or', ?, 'MF')", [pid, 80 + i])
        con.execute("INSERT INTO player_value (player_id, season, value_index, value_eur) VALUES (?, '2023\u201324', ?, ?)", [pid, 50 + i, 1e6 * (i + 1)])
    export_all(con, tmp_path / "release")
    restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)
    assert compare_with_release(tmp_path / "restored.duckdb", tmp_path / "release") == []
    r = duckdb.connect(str(tmp_path / "restored.duckdb"), read_only=True)
    assert r.execute("SELECT count(*), sum(rating) FROM player_rating").fetchone() == (3, 80 + 81 + 82)
    assert r.execute("SELECT count(*) FROM player_value").fetchone()[0] == 3


def test_restore_reports_the_ratings_lost_to_unidentified_namesakes(con, tmp_path):
    """Deux homonymes sans QID n'ont qu'une clé (`name:` + nom) : la note du second est ignorée, et la restauration le dit."""
    from openfootball.restore import restore_database
    pid, name = con.execute("SELECT id, name FROM player ORDER BY id LIMIT 1").fetchone()
    twin = con.execute("SELECT max(id) + 1 FROM player").fetchone()[0]
    con.execute("INSERT INTO player (id, name) VALUES (?, ?)", [twin, name])
    for p, rating in ((pid, 80), (twin, 70)):
        con.execute("INSERT INTO player_rating (player_id, tier, rating) VALUES (?, 'or', ?)", [p, rating])
    export_all(con, tmp_path / "release")
    lines: list[str] = []
    restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lines.append)
    assert any("player_rating : 1 ligne(s) ignorée(s)" in l for l in lines), lines
    r = duckdb.connect(str(tmp_path / "restored.duckdb"), read_only=True)
    assert r.execute("SELECT rating FROM player_rating").fetchall() == [(80,)]     # la meilleure note reste


def test_restore_keeps_the_transfer_lists(con, tmp_path):
    """Les transferts des listes Wikipédia survivent à une restauration : joueur retrouvé par son QID, clubs par leur titre, prix intacts."""
    from openfootball.restore import compare_with_release, restore_database
    pid, name = con.execute("SELECT id, name FROM player ORDER BY id LIMIT 1").fetchone()
    con.execute("INSERT INTO player_wikidata VALUES (?, 'Q4242')", [pid])
    club = con.execute("SELECT id, wikipedia_title FROM club ORDER BY id LIMIT 1").fetchone()
    con.execute("""INSERT INTO transfer (id, season, transfer_window, country, kind, moved_on, player_name, player_link, player_id, from_club, from_link,
                   to_club, to_link, to_club_id, fee_text, fee_kind, fee_amount, fee_currency, fee_eur, source_title)
                   VALUES (1, '2023/24', 'summer', 'ENG', 'transfer', DATE '2023-07-01', ?, ?, ?, 'Elsewhere', NULL, 'Dest', ?, ?, '\u00a312m', 'fee', 12000000, 'GBP', 14000000, 'List of English football transfers summer 2023'),
                          (2, '2023/24', 'summer', 'FRA', 'loan', NULL, 'Unknown Player', NULL, NULL, 'A', NULL, 'B', NULL, NULL, NULL, 'loan', NULL, NULL, NULL, 'List of French football transfers summer 2023')""",
                [name, name, pid, club[1], club[0]])
    export_all(con, tmp_path / "release")
    restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)
    assert compare_with_release(tmp_path / "restored.duckdb", tmp_path / "release") == []
    r = duckdb.connect(str(tmp_path / "restored.duckdb"), read_only=True)
    got = r.execute("SELECT player_id IS NOT NULL, to_club_id IS NOT NULL, fee_eur, moved_on FROM transfer WHERE country = 'ENG'").fetchone()
    assert got == (True, True, 14000000, __import__("datetime").date(2023, 7, 1))
    assert r.execute("SELECT count(*) FROM transfer").fetchone()[0] == 2


def test_restore_keeps_a_transfer_matched_by_name_without_links(con, tmp_path):
    """Un joueur sans QID et un club rapprochés par leur nom (aucun lien dans la liste) gardent leurs identifiants à la restauration."""
    from openfootball.restore import restore_database
    pid, name = con.execute("SELECT id, name FROM player WHERE id NOT IN (SELECT player_id FROM player_wikidata) ORDER BY id LIMIT 1").fetchone()
    club = con.execute("SELECT id, wikipedia_title FROM club WHERE wikipedia_title IS NOT NULL ORDER BY id LIMIT 1").fetchone()
    con.execute("""INSERT INTO transfer (id, season, transfer_window, country, kind, player_name, player_id, from_club, to_club, to_club_id, fee_kind, source_title)
                   VALUES (1, '2023/24', 'summer', 'FRA', 'transfer', 'Another spelling', ?, 'X', 'Y', ?, 'free', 'List of French football transfers summer 2023')""", [pid, club[0]])
    export_all(con, tmp_path / "release")
    restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)
    r = duckdb.connect(str(tmp_path / "restored.duckdb"), read_only=True)
    assert r.execute("SELECT player_id, to_club_id FROM transfer").fetchone() == (pid, club[0])


def test_restore_refuses_a_release_whose_file_was_altered(con, tmp_path):
    from openfootball.restore import restore_database
    export_all(con, tmp_path / "release")
    victim = next((tmp_path / "release" / "squad").glob("*.parquet"))
    victim.write_bytes(victim.read_bytes() + b"x")
    with pytest.raises(RuntimeError, match="altérée"):
        restore_database(tmp_path / "release", tmp_path / "restored.duckdb", log=lambda s: None)
    assert not (tmp_path / "restored.duckdb").exists()
