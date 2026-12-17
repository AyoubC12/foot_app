from openfootball.backfill import _without_old_sections
from openfootball.parse.squad import SquadEntry, is_excluded_section
from openfootball.sources.wikipedia import WikipediaClient


def test_reserve_sections_are_not_the_first_team():
    assert is_excluded_section("Zebra Elites (Second team)") and is_excluded_section("Jong Sparta Rotterdam")
    assert not is_excluded_section("Current squad")


def test_dated_old_squad_is_dropped():
    entry = lambda section: SquadEntry(name="X", link=None, shirt_number=None, position="GK", position_raw=None, nationality=None, section=section, note=None, fmt="table")
    assert [e.section for e in _without_old_sections([entry("Squad 2011-2012"), entry("Current squad")], 2025)] == ["Current squad"]


def test_page_as_of_reads_the_last_revision_before_the_date(tmp_path):
    asked = []

    def transport(params):
        asked.append(params)
        return {"query": {"pages": [{"title": "Trabzonspor", "revisions": [{"revid": 7, "slots": {"main": {"content": "texte"}}}]}]}}

    wp = WikipediaClient(tmp_path, transport=transport, sleep=lambda s: None)
    page = wp.get_page_as_of("Trabzonspor", "2026-04-15T00:00:00Z")
    assert (page.revid, page.wikitext, page.resolved_title) == (7, "texte", "Trabzonspor")
    assert asked[0]["rvstart"] == "2026-04-15T00:00:00Z" and asked[0]["rvdir"] == "older"
    assert wp.get_page_as_of("Trabzonspor", "2026-04-15T00:00:00Z") == page and len(asked) == 1
