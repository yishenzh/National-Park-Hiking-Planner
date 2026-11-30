"""Offline checks for the raw-data acquisition contract."""

import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests

from scripts import download_utils as fetch_data
from scripts.config import PARKS_URL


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
            tmp_path, path, PARKS_URL, download, manifest, True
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


def test_html_rejects_non_html_response():
    session = Mock()
    response = session.get.return_value
    response.status_code = 200
    response.headers = {"Content-Type": "application/json"}
    response.content = b'{"error": "unexpected response"}'
    with pytest.raises(ValueError):
        fetch_data.fetch_html(session, "https://www.nps.gov/example.htm")
    assert "headers" not in session.get.call_args.kwargs
