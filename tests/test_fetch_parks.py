"""Offline tests for nationwide catalog membership and pagination."""

import json
from unittest.mock import Mock

import pytest

from scripts import fetch_parks as national


ROSTER = b"""
<html><h4><button>National Monuments (1)</button></h4>
<p><a href="/cabr/index.htm">Cabrillo National Monument</a></p>
<h4><button>National Parks (4)</button></h4>
<p><a href="/acad/index.htm">Acadia National Park</a></p>
<p><a href="/seki/index.htm">Kings Canyon National Park</a></p>
<p><a href="/seki/index.htm">Sequoia National Park</a></p>
<p><a href="https://www.nps.gov/redw/index.htm">Redwood National Park</a></p>
<h4><button>National Preserves (1)</button></h4>
<p><a href="/bicy/index.htm">Big Cypress National Preserve</a></p></html>
"""


def record(code, name):
    return {"parkCode": code, "fullName": name, "states": "XX",
            "description": "", "url": f"https://www.nps.gov/{code}/index.htm"}


def page(start, total, records):
    return json.dumps({"start": str(start), "total": str(total), "data": records}).encode()


def source_pages():
    return {
        "parks_pages/start_000000.json": page(0, 4, [
            record("acad", "Acadia National Park"),
            record("cabr", "Cabrillo National Monument"),
        ]),
        "parks_pages/start_000002.json": page(2, 4, [
            record("seki", "Sequoia & Kings Canyon National Parks"),
            record("redw", "Redwood National and State Parks"),
        ]),
    }


def test_roster_uses_only_national_parks_and_preserves_shared_codes():
    entries = national.parse_roster(ROSTER)
    assert len(entries) == 4
    assert [entry["park_code"] for entry in entries] == ["acad", "seki", "seki", "redw"]


def test_roster_rejects_truncated_section():
    with pytest.raises(ValueError, match="count mismatch"):
        national.parse_roster(ROSTER.replace(b"National Parks (4)", b"National Parks (5)"))


def test_catalog_joins_membership_not_designation_or_hardcoded_count():
    catalog, report = national.make_catalog(national.parse_roster(ROSTER), source_pages())
    assert [park["park_code"] for park in catalog] == ["acad", "redw", "seki"]
    assert report["official_national_parks"] == 4
    assert report["catalog_records"] == 3
    assert len(report["shared_administrative_codes"]["seki"]) == 2
    assert report["missing_api_codes"] == []
    assert set(catalog[0]) == {"park_code", "name", "states", "description", "source_url"}


def test_missing_roster_code_is_not_silently_dropped():
    pages = source_pages()
    pages["parks_pages/start_000002.json"] = page(2, 4, [
        record("seki", "Sequoia & Kings Canyon National Parks"),
        record("bicy", "Big Cypress National Preserve"),
    ])
    with pytest.raises(ValueError, match="redw"):
        national.make_catalog(national.parse_roster(ROSTER), pages)


def test_incomplete_and_repeated_api_pages_fail():
    pages = source_pages()
    with pytest.raises(ValueError, match="Incomplete"):
        national.make_catalog(national.parse_roster(ROSTER), {
            "parks_pages/start_000000.json": pages["parks_pages/start_000000.json"],
        })
    pages["parks_pages/start_000002.json"] = page(2, 4, [
        record("acad", "Acadia National Park"), record("redw", "Redwood"),
    ])
    with pytest.raises(ValueError, match="Duplicate"):
        national.make_catalog(national.parse_roster(ROSTER), pages)


def test_pagination_uses_actual_page_length_and_header_only_key():
    session = Mock()
    contents = list(source_pages().values())
    responses = [Mock(status_code=200, content=content) for content in contents]
    session.get.side_effect = responses
    pages = national.collect_pages(session, "test-secret")
    assert list(pages) == ["parks_pages/start_000000.json", "parks_pages/start_000002.json"]
    calls = session.get.call_args_list
    assert [call.kwargs["params"]["start"] for call in calls] == [0, 2]
    for call in calls:
        assert call.kwargs["headers"] == {"X-Api-Key": "test-secret"}
        assert "test-secret" not in str(call.kwargs["params"])
        assert call.kwargs["allow_redirects"] is False


def test_changed_api_total_fails():
    session = Mock()
    session.get.side_effect = [
        Mock(status_code=200, content=page(0, 3, [record("acad", "Acadia")])),
        Mock(status_code=200, content=page(1, 4, [record("redw", "Redwood")])),
    ]
    with pytest.raises(ValueError, match="total changed"):
        national.collect_pages(session, "test-secret")


def test_offline_replay_uses_raw_snapshots_without_requests(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    (raw / "parks" / "parks_pages").mkdir(parents=True)
    (raw / "parks" / "national_park_system.html").write_bytes(ROSTER)
    pages = source_pages()
    for path, content in pages.items():
        (raw / "parks" / path).write_bytes(content)
    manifest = {"parks/" + path: {} for path in ["national_park_system.html", *pages]}
    (raw / "manifest.json").write_text(json.dumps(manifest))
    session = Mock(side_effect=AssertionError("Offline replay must not use network"))
    monkeypatch.setattr(national.requests, "Session", session)
    assert national.run(tmp_path) == 0
    assert len(json.loads((tmp_path / "processed" / "parks.json").read_text())) == 3
    session.assert_not_called()
