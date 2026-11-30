"""Offline inspection tests based on the observed raw-page structures."""
import json

from scripts.inspect_data import (
    detail_record, inspect, parse, section_records, summarize, table_records, write_reports,
)


def evidence(row, field):
    return row["fields"][field]


def test_detail_uses_duration_metadata_and_preserves_distance_clue():
    html = """
    <h1>Cascade Lake Trail</h1>
    <div class="ThingsToDo__Metadata">
      <div class="ArticleTextGroup"><p>Trail passes through open meadows.</p>
        <p><b>Trailhead:</b> 1 mile north of the junction.</p></div>
      <div class="InfoAccordian__Item">
        <div class="InfoAccordian__Item__Title">Duration</div>
        <div class="InfoAccordian__Item__Value">2-3 Hours</div>
        <div class="InfoAccordian__Item__Description">This is a 4.4-mile there-and-back trail.</div>
      </div>
      <div class="InfoAccordian__Item">
        <div class="InfoAccordian__Item__Title">Activity</div>
        <div class="InfoAccordian__Item__Description">Easy hike</div>
      </div>
    </div>
    <footer>100 miles away</footer>
    """
    row = detail_record("yell", "yell/details/cascade.htm", "https://www.nps.gov/example",
                        parse(html), {}, "canyon")
    assert evidence(row, "duration") == {"status": "explicit", "evidence": "2-3 Hours"}
    assert evidence(row, "distance")["status"] == "candidate"
    assert "4.4-mile" in evidence(row, "distance")["evidence"]
    assert "100 miles" not in evidence(row, "distance")["evidence"]
    assert evidence(row, "difficulty")["status"] == "candidate"
    assert evidence(row, "trailhead")["status"] == "explicit"


def test_detail_prefers_labeled_length_over_narrative():
    html = """
    <h1>Goldmine Loop</h1><div class="ThingsToDo__Metadata">
    <div class="ArticleTextGroup"><p>Park 1 mile away.</p>
    <h3>Length</h3><p>4 miles roundtrip</p></div></div>
    """
    row = detail_record("grsm", "grsm/details/goldmine.htm", "", parse(html), {}, "")
    assert evidence(row, "distance") == {"status": "explicit", "evidence": "Length: 4 miles roundtrip"}
    assert evidence(row, "trail_type")["status"] == "explicit"


def test_listing_category_and_duration_are_preserved():
    html = '<h1>Trail</h1><div class="ThingsToDo__Metadata"></div>'
    row = detail_record("zion", "zion/details/trail.htm", "", parse(html),
                        {"_difficulty": "easy", "Duration": "30-120 Minutes"}, "zion_canyon")
    assert evidence(row, "difficulty")["status"] == "explicit"
    assert evidence(row, "duration")["evidence"] == "30-120 Minutes"
    assert "distance" not in row["fields"]


def test_rainier_table_skips_alternate_access_row():
    html = """
    <h2>Sunrise Area</h2><table><tr><th>Trail</th><th>Description</th><th>Trailhead</th>
    <th>Distance</th><th>Est. Hiking Time</th></tr>
    <tr><td>Naches Peak Loop</td><td>Meadows</td><td>Tipsoo Lake</td>
    <td>3.5 mi roundtrip</td><td>2 hrs</td></tr>
    <tr><td>Alternate trailhead</td><td>1 mi</td><td>45 min</td></tr></table>
    """
    [row] = table_records("mora", "mora/day_hiking.html", "", parse(html))
    assert evidence(row, "region")["evidence"] == "Sunrise Area"
    assert evidence(row, "distance")["evidence"] == "3.5 mi roundtrip"
    assert "difficulty" not in row["fields"]


def test_yosemite_sections_keep_qualitative_elevation():
    html = """
    <div class="ArticleTextGroup"><h3>Wawona Meadow Loop</h3>
    <p><strong>Time</strong> 2–3 hours<br>
    <strong>Distance</strong> 3.5 miles loop<br>
    <strong>Elevation gain</strong> mostly flat<br>
    <strong>Starting point</strong> Wawona Hotel</p><p>Walk across the meadow.</p>
    </div>
    """
    [row] = section_records("yose", "yose/wawona.html", "", parse(html))
    assert evidence(row, "distance")["status"] == "explicit"
    assert "mostly flat" in evidence(row, "elevation")["evidence"]
    assert "2–3 hours" in evidence(row, "duration")["evidence"]


def test_zion_sections_keep_one_way_without_doubling():
    html = """
    <div class="ArticleTextGroup"><h3>Trail Descriptions</h3>
    <h4>Connector Trail</h4><strong>Distance (one way):</strong> 5.1 miles<br>
    <strong>Estimated Hiking Time:</strong> 2 hours one way<br>
    <strong>Elevation Change:</strong> 500 feet<br></div>
    """
    [row] = section_records("zion", "zion/kolob_terrace.html", "", parse(html))
    assert "5.1 miles" in evidence(row, "distance")["evidence"]
    assert "one way" in evidence(row, "trail_type")["evidence"]
    assert evidence(row, "duration")["status"] == "explicit"


def test_summary_and_reports_distinguish_missing_from_candidate(tmp_path):
    raw = tmp_path / "raw"
    (raw / "grsm" / "details").mkdir(parents=True)
    path = "grsm/details/test.htm"
    (raw / path).write_text('<h1>Test</h1><div class="ThingsToDo__Metadata">'
                            '<div class="ArticleTextGroup">A 2 mile loop.</div></div>')
    (raw / "manifest.json").write_text(json.dumps({path: {"source_url": "https://www.nps.gov/test"}}))
    rows, warnings = inspect(raw)
    assert not warnings
    assert summarize(rows)["grsm"]["fields"]["distance"] == {"explicit": 0, "candidate": 1, "missing": 0}
    assert summarize(rows)["grsm"]["fields"]["duration"]["missing"] == 1
    output = tmp_path / "inspection"
    write_reports(output, rows, warnings)
    assert (output / "records.csv").exists()
    assert json.loads((output / "coverage.json").read_text())["parks"]["grsm"]["records"] == 1


def test_nested_layout_table_does_not_duplicate_hike_rows():
    html = """
    <table><tr><td><h2>Sunrise Area</h2>
      <table><thead><tr><th>Trail</th><th>Description</th><th>Trailhead</th>
      <th>Distance</th><th>Est. Hiking Time</th></tr></thead>
      <tbody><tr><td>Naches Peak Loop</td><td>Meadows</td><td>Tipsoo Lake</td>
      <td>3.5 mi roundtrip</td><td>2 hrs</td></tr></tbody></table>
    </td></tr></table>
    """
    [row] = table_records("mora", "mora/day_hiking.html", "", parse(html))
    assert evidence(row, "name")["evidence"] == "Naches Peak Loop"
    assert evidence(row, "region")["evidence"] == "Sunrise Area"
