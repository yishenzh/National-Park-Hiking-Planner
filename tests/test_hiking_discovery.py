"""Offline checks of bounded national hiking discovery."""
import json
from unittest.mock import Mock

import pytest

from scripts import hiking_discovery as hd
from scripts import fetch_hiking as fh


def test_official_url_normalizes_and_rejects_external_links():
    assert hd.official_url("https://home.nps.gov/acad/planyourvisit/hiking.htm?x=1#top") == (
        "https://www.nps.gov/acad/planyourvisit/hiking.htm")
    for url in ("https://example.com/acad/hiking.htm", "https://www.nps.gov.evil.test/acad/hiking.htm",
                "https://www.nps.gov:8443/acad/hiking.htm", "/acad/map.pdf", "mailto:x@example.com"):
        assert hd.official_url(url) is None


def test_link_discovery_filters_park_scope_and_non_hiking_activities():
    html = """<a href="/acad/planyourvisit/hiking.htm"><span>Hiking</span></a>
    <a href="/acad/planyourvisit/thingstodo.htm">Things To Do</a>
    <a href="/arch/planyourvisit/hiking.htm">Other park hiking</a>
    <a href="/thingstodo/acad-kayaking.htm">Kayaking</a>
    <a href="/thingstodo/acad-walk.htm">Walk the path</a>
    <a href="/acad/planyourvisit/hiking-safety.htm">Hiking Safety</a>"""
    links = hd.discover_links(html, "https://www.nps.gov/acad/index.htm", "acad")
    assert dict(links) == {
        "https://www.nps.gov/acad/planyourvisit/hiking.htm": "guide",
        "https://www.nps.gov/acad/planyourvisit/thingstodo.htm": "gateway",
        "https://www.nps.gov/thingstodo/acad-walk.htm": "detail",
    }


def test_hiking_context_retains_named_activity_without_keyword():
    html = '<a href="/thingstodo/cadillac-summit.htm">Cadillac Summit</a>'
    url = "https://www.nps.gov/acad/planyourvisit/hiking.htm"
    assert hd.discover_links(html, url, "acad") == []
    assert hd.discover_links(html, url, "acad", True) == [
        ("https://www.nps.gov/thingstodo/cadillac-summit.htm", "detail")]


def test_external_redirect_is_rejected_before_request(monkeypatch):
    monkeypatch.setattr(hd.time, "sleep", lambda _: None)
    session = Mock()
    session.get.return_value = Mock(status_code=302, headers={"Location": "https://example.org/hike.htm"})
    with pytest.raises(ValueError, match="Redirect"):
        hd.bounded_fetch(session, "https://www.nps.gov/acad/index.htm", park="acad")
    session.get.assert_called_once()


def fixtures(monkeypatch):
    home = "https://www.nps.gov/acad/index.htm"
    guide = "https://www.nps.gov/acad/planyourvisit/hiking.htm"
    detail = "https://www.nps.gov/thingstodo/test-hike.htm"
    pages = {home: f'<html><a href="{guide}">Hiking</a></html>',
             guide: f'<html><a href="{home}">Home</a><a href="{detail}">Hike</a></html>',
             detail: "<html><h1>Hike</h1></html>"}
    download = Mock(side_effect=lambda session, url, *args: pages[url].encode())
    monkeypatch.setattr(hd, "bounded_fetch", download)
    return home, guide, detail, download


def test_discovery_acquires_and_reuses_snapshots(tmp_path, monkeypatch):
    home, guide, detail, download = fixtures(monkeypatch)
    manifest = {}
    result = hd.discover_park(Mock(), tmp_path, manifest, "acad", home,
                              fh.discover_listing_queries, fh.listing_links)
    assert result["status"] == "candidates_acquired"
    assert result["guide_pages"] == [guide]
    assert result["detail_snapshots"] == [detail]
    assert "hiking/acad/candidate_details/test-hike.htm" in manifest
    assert download.call_count == 3
    result = hd.discover_park(Mock(), tmp_path, manifest, "acad", home,
                              fh.discover_listing_queries, fh.listing_links)
    assert result["status"] == "candidates_acquired"
    assert download.call_count == 3


def test_discover_only_and_page_cap(tmp_path, monkeypatch):
    home, guide, detail, download = fixtures(monkeypatch)
    manifest = {}
    result = hd.discover_park(Mock(), tmp_path, manifest, "acad", home,
                              fh.discover_listing_queries, fh.listing_links, max_pages=1)
    assert result["status"] == "partial"
    assert result["limits"]["queued_pages_remaining"] == 1
    result = hd.discover_park(Mock(), tmp_path, manifest, "acad", home,
                              fh.discover_listing_queries, fh.listing_links, discover_only=True)
    assert result["status"] == "discovered"
    assert result["detail_attempts"] == 0
    assert result["detail_candidates"] == [{"url": detail, "discovered_from": guide}]
    assert download.call_count == 2


def test_run_reports_all_catalog_codes_and_preserves_selected_report(tmp_path, monkeypatch):
    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "parks.json").write_text(json.dumps([
        {"park_code": "acad", "source_url": "https://www.nps.gov/acad/index.htm"},
        {"park_code": "arch", "source_url": "https://www.nps.gov/arch/index.htm"},
    ]))
    mock = Mock(side_effect=[{"status": "candidates_acquired"}, {"status": "no_candidates_found"},
                             {"status": "discovered"}])
    monkeypatch.setattr(fh, "discover_park", mock)
    assert fh.run(raw_dir=tmp_path / "raw") == 1
    report = tmp_path / "reports" / "hiking_acquisition.json"
    original = report.read_bytes()
    assert json.loads(original)["processed_park_codes"] == 2
    assert fh.run(raw_dir=tmp_path / "raw", parks=["acad"], discover_only=True) == 0
    assert report.read_bytes() == original
    assert (tmp_path / "reports" / "hiking_acquisition_selected.json").exists()


def test_invalid_park_code_rejected(tmp_path):
    processed = tmp_path / "processed"
    processed.mkdir()
    (processed / "parks.json").write_text('[{"park_code":"acad"}]')
    with pytest.raises(ValueError, match="Unknown park codes"):
        fh.run(raw_dir=tmp_path / "raw", parks=["other"])


# The live Arches guide revealed a filter-based Place listing rather than
# the pilot's explicit page-ID list. Preserve its actual query structure.
ARCH_QUERY = '/solr/?q=*&fl=Title,Abstract,Subtype,Parks,Organizations,Image_URL,Image_Alt_Text,PageURL&defType=edismax&sort=Title asc&start=0&fq=Category:"Articles" AND Type:"Place" AND (Tags_Item:"easy trail" OR Tags_Item:"moderate trail") AND Sites_Codes_Item:"arch" AND -Allow_Listing_Display:false&rows=10'


def listing_html(*queries):
    return "<html>" + " ".join("searchURLReady: " + json.dumps(q) for q in queries) + "</html>"


def test_arches_query_and_independent_unsupported_listing():
    from urllib.parse import parse_qs, urlsplit
    bad = ARCH_QUERY.replace('Sites_Codes_Item:"arch"', 'Sites_Codes_Item:"acad"')
    good, rejected = list(hd.listing_specs(listing_html(ARCH_QUERY, bad), "arch"))
    pairs, expected, error = good
    assert expected is None and error is None
    params = parse_qs(urlsplit(hd.listing_page_url(pairs, 50)).query)
    assert params["q"] == ["*"]
    assert params["start"] == ["50"]
    assert params["rows"] == ["50"]
    assert 'Type:"Place"' in params["fq"][0]
    assert 'Sites_Codes_Item:"arch"' in params["fq"][0]
    assert rejected[2]


def test_pagination_and_place_candidates(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    home = "https://www.nps.gov/arch/index.htm"
    guide = "https://www.nps.gov/arch/planyourvisit/hiking.htm"
    monkeypatch.setattr(hd, "LISTING_PAGE_SIZE", 2)

    def download(session, url, *args):
        if url == home:
            return f'<html><a href="{guide}">Hiking</a></html>'.encode()
        if url == guide:
            return listing_html(ARCH_QUERY).encode()
        if "/solr/?" in url:
            start = int(parse_qs(urlsplit(url).query)["start"][0])
            docs = [{"PageURL": f"/places/arch-trail-{n}.htm"} for n in range(start, min(start+2, 3))]
            return json.dumps({"response":{"numFound":3,"start":start,"docs":docs}}).encode()
        return b"<html><h1>Trail</h1></html>"

    monkeypatch.setattr(hd, "bounded_fetch", download)
    manifest = {}
    result = hd.discover_park(Mock(), tmp_path, manifest, "arch", home,
                              fh.discover_listing_queries, fh.listing_links)
    assert result["status"] == "candidates_acquired"
    assert result["listing_attempts"] == 2
    assert result["listings"][0]["docs_read"] == 3
    assert result["listings"][0]["complete"]
    assert len(result["detail_snapshots"]) == 3
    assert "hiking/arch/candidate_details/places--arch-trail-0.htm" in manifest


def test_rejects_wrong_page_offset_and_external_result():
    bad = {"response":{"numFound":2,"start":1,"docs":[{"PageURL":"/places/a.htm"}]}}
    with pytest.raises(ValueError, match="Inconsistent"):
        hd.parse_listing_page(json.dumps(bad), 0, "arch")
    bad["response"]["start"] = 0
    bad["response"]["docs"] = [{"PageURL":"https://example.com/places/a.htm"},
                               {"PageURL":"/places/b.htm"}]
    total, count, urls, rejected = hd.parse_listing_page(json.dumps(bad), 0, "arch")
    assert (total, count) == (2, 2)
    assert urls == ["https://www.nps.gov/places/b.htm"]
    assert len(rejected) == 1


def test_narrow_gateway_and_safety_filter():
    html = """<a href="/arch/learn/historyculture/index.htm">History</a>
    <a href="/arch/getinvolved/index.htm">Get Involved</a>
    <a href="/arch/planyourvisit/index.htm">Plan Your Visit</a>
    <a href="/arch/planyourvisit/safety.htm">Hiking Tips</a>
    <a href="/arch/planyourvisit/fiery-furnace-permit.htm">Hike permits</a>
    <a href="/arch/planyourvisit/fiery-furnace-hike.htm">Fiery Furnace Hike</a>"""
    assert dict(hd.discover_links(html, "https://www.nps.gov/arch/index.htm", "arch")) == {
        "https://www.nps.gov/arch/planyourvisit/index.htm": "gateway",
        "https://www.nps.gov/arch/planyourvisit/fiery-furnace-hike.htm": "guide",
    }


def test_listing_limit_reports_incomplete(tmp_path, monkeypatch):
    home = "https://www.nps.gov/arch/index.htm"
    guide = "https://www.nps.gov/arch/planyourvisit/hiking.htm"
    monkeypatch.setattr(hd, "LISTING_PAGE_SIZE", 1)

    def download(session, url, *args):
        if url == home:
            return f'<html><a href="{guide}">Hiking</a></html>'.encode()
        if url == guide:
            return listing_html(ARCH_QUERY).encode()
        return b'{"response":{"numFound":2,"start":0,"docs":[{"PageURL":"/places/a.htm"}]}}'

    monkeypatch.setattr(hd, "bounded_fetch", download)
    result = hd.discover_park(Mock(), tmp_path, {}, "arch", home,
                              fh.discover_listing_queries, fh.listing_links,
                              discover_only=True, max_listings=1)
    assert result["status"] == "partial"
    assert result["limits"]["listings_skipped"] == 1
    assert not result["listings"][0]["complete"]

def test_acadia_encoded_things2do_gateway():
    # Actual filename and HTML-encoded href from Acadia's Plan Your Visit page.
    html = '<a href="&#x2f;acad&#x2f;planyourvisit&#x2f;things2do.htm">Things To Do</a>'
    assert hd.discover_links(html, "https://www.nps.gov/acad/planyourvisit/index.htm", "acad") == [
        ("https://www.nps.gov/acad/planyourvisit/things2do.htm", "gateway")]
