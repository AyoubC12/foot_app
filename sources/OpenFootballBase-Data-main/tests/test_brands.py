import duckdb
import pytest

from openfootball.brands import ERAS, import_brands
from openfootball.db import migrate


class FakeWikipedia:
    def __init__(self, missing: set[str] = frozenset()):
        self.missing = missing

    def _call(self, params):
        pages = []
        for title in params["titles"].split("|"):
            name = title.split(":", 1)[1]
            pages.append({"title": title} if name in self.missing else {"title": title, "imageinfo": [{"thumburl": f"https://example.org/{name}?x=1"}]})
        return {"query": {"pages": pages}}


def test_eras_follow_each_other():
    for code, eras in ERAS.items():
        years = [start for start, _, _ in eras]
        assert years == sorted(set(years)), code
        assert years[0] == 2000, code


def test_import_closes_each_era_on_the_next():
    con = duckdb.connect()
    migrate(con)
    import_brands(con, lambda lang: FakeWikipedia(), log=lambda *_: None)
    rows = con.execute("SELECT from_year, to_year, name, logo_url FROM competition_brand WHERE code = 'ENG-PL' ORDER BY from_year").fetchall()
    assert rows[3][:3] == (2007, 2015, "Barclays Premier League")
    assert rows[-1][:3] == (2016, None, None)
    assert rows[-1][3] == "https://example.org/Premier League Logo.svg"


def test_a_missing_file_writes_nothing():
    con = duckdb.connect()
    migrate(con)
    import_brands(con, lambda lang: FakeWikipedia(), log=lambda *_: None)
    before = con.execute("SELECT count(*) FROM competition_brand").fetchone()
    with pytest.raises(SystemExit):
        import_brands(con, lambda lang: FakeWikipedia({"Liga BBVA.svg"}), log=lambda *_: None)
    assert con.execute("SELECT count(*) FROM competition_brand").fetchone() == before
