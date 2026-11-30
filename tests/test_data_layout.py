"""Integration checks for the migrated layout and frozen pilot."""
import json
from pathlib import Path

from scripts.config import RAW_DIR, PILOT_DIR
from scripts.preprocess_data import build
from scripts.inspect_data import inspect, summarize


def test_migrated_pilot_reproduces_frozen_activities():
    catalog = json.loads((PILOT_DIR / "parks.json").read_text(encoding="utf-8"))
    old = json.loads((PILOT_DIR / "trails.json").read_text(encoding="utf-8"))
    parks, trails, report = build(RAW_DIR, catalog)
    assert len(parks) == 5
    assert report["source_records"] == 192
    assert len(report["excluded_source_records"]) == 16
    assert len(trails) == len(old) == 198
    # The only expected changes are physical source-file prefixes.
    for trail in trails:
        for source in trail["source_records"]:
            source["file"] = source["file"].removeprefix("hiking/")
    assert trails == old


def test_national_inspection_can_include_additional_park(tmp_path):
    source = "hiking/acad/details/test.htm"
    path = tmp_path / source
    path.parent.mkdir(parents=True)
    path.write_text('<h1>Test Trail</h1><div class="ThingsToDo__Metadata"><div class="ArticleTextGroup"><h3>Length</h3><p>2 miles roundtrip</p></div></div>')
    (tmp_path / "manifest.json").write_text(json.dumps({source: {"source_url": "https://www.nps.gov/thingstodo/test.htm"}}))
    rows, warnings = inspect(tmp_path, {"acad"})
    assert not warnings
    assert rows[0]["source_file"] == source
    assert summarize(rows, ["acad", "arch"])["arch"]["records"] == 0
    catalog = [{"park_code": code, "name": code, "states": "", "description": "", "source_url": "https://www.nps.gov/" + code} for code in ("acad", "arch")]
    parks, trails, report = build(tmp_path, catalog)
    assert len(parks) == 2
    assert len(trails) == 1
    assert trails[0]["park_code"] == "acad"
    assert trails[0]["source_records"][0]["file"] == source
