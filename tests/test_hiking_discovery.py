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
