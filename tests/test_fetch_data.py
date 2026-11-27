"""Offline checks for the raw-data acquisition contract."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from scripts import fetch_data


def test_validate_parks_rejects_missing_or_duplicate_codes():
    valid = {"data": [{"parkCode": code} for code in fetch_data.PARK_CODES]}
    fetch_data.validate_parks(json.dumps(valid).encode())
    valid["data"][-1] = valid["data"][0]
    with pytest.raises(ValueError):
        fetch_data.validate_parks(json.dumps(valid).encode())


def test_existing_snapshot_is_preserved(tmp_path):
    path = Path("mora/day_hiking.html")
    fetch_data.write_atomic(tmp_path / path, b"original")
    download = Mock(return_value=b"replacement")
    manifest = {}
    assert not fetch_data.save_snapshot(
        tmp_path, path, "https://www.nps.gov/example.htm", download, manifest, False
    )
    download.assert_not_called()
    assert (tmp_path / path).read_bytes() == b"original"
    assert manifest[path.as_posix()]["retrieved_at"] is None


def test_failed_refresh_preserves_existing_snapshot(tmp_path):
    path = Path("parks.json")
    fetch_data.write_atomic(tmp_path / path, b"original")
    download = Mock(side_effect=requests.Timeout("simulated failure"))
    manifest = {}
    with pytest.raises(requests.Timeout):
        fetch_data.save_snapshot(
            tmp_path, path, fetch_data.PARKS_URL, download, manifest, True
        )
    assert (tmp_path / path).read_bytes() == b"original"
    assert manifest == {}


def test_successful_refresh_preserves_response_bytes(tmp_path):
    path = Path("mora/day_hiking.html")
    original_bytes = b"<html>\n  original whitespace\n</html>"
    manifest = {}
    assert fetch_data.save_snapshot(
        tmp_path, path, "https://www.nps.gov/example.htm",
        lambda: original_bytes, manifest, True
    )
    assert (tmp_path / path).read_bytes() == original_bytes
    fetch_data.save_manifest(tmp_path, manifest)
    stored = json.loads((tmp_path / "manifest.json").read_text())
    assert stored[path.as_posix()]["retrieved_at"]
    assert stored[path.as_posix()]["source_url"] == "https://www.nps.gov/example.htm"


def test_api_key_sent_only_in_api_header():
    session = Mock()
    response = session.get.return_value
    response.status_code = 200
    response.content = json.dumps({
        "data": [{"parkCode": code} for code in fetch_data.PARK_CODES]
    }).encode()
    assert fetch_data.fetch_parks(session, "test-key") == response.content
    kwargs = session.get.call_args.kwargs
    assert kwargs["headers"] == {"X-Api-Key": "test-key"}
    assert "test-key" not in str(kwargs["params"])
    assert kwargs["allow_redirects"] is False


def test_html_rejects_non_html_response():
    session = Mock()
    response = session.get.return_value
    response.status_code = 200
    response.headers = {"Content-Type": "application/json"}
    response.content = b'{"error": "unexpected response"}'
    with pytest.raises(ValueError):
        fetch_data.fetch_html(session, "https://www.nps.gov/example.htm")
    assert "headers" not in session.get.call_args.kwargs
