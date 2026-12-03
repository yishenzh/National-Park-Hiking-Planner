"""Offline tests for the accepted normalization and provenance rules."""

import json

import pytest

from scripts.preprocess_data import (
    access, build, difficulty, duration_values, estimate_duration, merge,
    normalize, parse_distance, parse_duration, Route, routes_for, validate,
)


def row(park="yell", name="Test Trail", candidates=(), **fields):
    values = {"park_code": park, "name": name, "source_url": "https://www.nps.gov/test", **fields}
    return {"source_file": f"{park}/test.html", "fields": {
        key: {"status": "candidate" if key in candidates else "explicit", "evidence": value}
        for key, value in values.items()
    }}


def test_imperial_distance_wins_and_yards_convert():
    assert parse_distance("5.8 miles / 1.6 km") == 5.8
    assert parse_distance("300 yds (275 m)") == pytest.approx(300 / 1760)
    assert parse_distance("2 mi or 5 mi") is None
    assert parse_distance(".5-mile") == 0.5


def test_roundtrip_and_loop_are_not_doubled():
    for text, kind in [("3.5 mi roundtrip", "out_and_back"), ("3.5 mi loop", "loop")]:
        [route] = routes_for(row("mora", distance=text))
        assert route.miles == 3.5
        assert route.kind == kind


def test_one_way_distance_and_time_are_interpreted_independently():
    r = row("zion", distance="Distance (one way): 5.1 miles", duration="2 hours one way")
    [route] = routes_for(r)
    assert route.miles == 10.2
    assert duration_values(route, r, "normal")[:3] == (240, 240, "official")
    r = row("zion", distance="Distance (one way): 5.1 miles", duration="4-6 hours roundtrip")
    [route] = routes_for(r)
    assert duration_values(route, r, "normal")[:3] == (300, 360, "official")


def test_average_pessimistic_and_single_time():
    assert parse_duration("Time 1.5–2 hours") == (90, 120)
    assert duration_values(Route("", 4, "loop"), row(duration="2–3 hours"), "normal") == (
        150, 180, "official", 120, 180)
    assert duration_values(Route("", 4, "loop"), row(duration="45 min"), "normal") == (
        45, 45, "official", 45, 45)


def test_unknown_difficulty_is_preserved_but_uses_normal_speed():
    r = row("mora", distance="5 miles round trip")
    [route] = routes_for(r)
    trail = normalize(r, route)
    assert trail["difficulty"] == "unknown"
    assert trail["duration_source"] == "estimated"
    assert trail["duration_average_min"] == 120
    assert trail["duration_pessimistic_min"] == 200
    assert trail["duration_source_min"] is None
    assert estimate_duration(5, "unknown") == estimate_duration(5, "normal")


def test_narrative_grade_is_not_difficulty_rating():
    assert difficulty(row(candidates=("difficulty",), difficulty="A moderate grade leads to the overlook.")) == "unknown"
    assert difficulty(row(difficulty="Easy to Moderate")) == "normal"
    assert difficulty(row(difficulty="Moderate to Strenuous")) == "hard"


def test_yellowstone_ignores_trailhead_distance():
    r = row(candidates=("distance",), distance="Trailhead: 1 mile north. | This is a 4.4-mile there-and-back trail that begins and ends at the same trailhead.")
    [route] = routes_for(r)
    assert route.miles == 4.4
    assert routes_for(row(candidates=("distance",), distance="Trailhead: 1 mile north.")) == []


def test_complete_loop_with_different_entrances_at_same_parking_lot():
    r = row("yell", "Mud Volcano Trail", candidates=("distance",),
            distance="This is a 0.6-mile (1 km) loop trail of boardwalks and pavement that begins and ends at the same parking lot, though at different trailheads.")
    [route] = routes_for(r)
    assert route.miles == 0.6
    assert route.kind == "loop"


def test_different_start_and_end_locations_remain_one_way():
    r = row("yell", candidates=("distance",),
            distance="This is a 2-mile trail that begins and ends at different trailheads.")
    [route] = routes_for(r)
    assert route.miles == 4
    assert route.kind == "out_and_back"


def test_variants_have_unique_ids_but_share_group():
    r = row("yose", "Mirror Lake Loop", distance="2 mi / 3.2 km (lake & back) 5 mi / 8 km (entire loop)")
    variants = [normalize(r, route) for route in routes_for(r)]
    assert [t["distance_miles"] for t in variants] == [2, 5]
    assert len({t["trail_id"] for t in variants}) == 2
    assert len({t["trail_group_id"] for t in variants}) == 1
    validate(variants, {"yose"})


def test_east_rim_time_is_already_roundtrip():
    r = row("zion", "East Rim Trail")
    a, b = [normalize(r, route) for route in routes_for(r)]
    assert (a["distance_miles"], a["duration_average_min"]) == (11.8, 360)
    assert (b["distance_miles"], b["duration_average_min"], b["duration_pessimistic_min"]) == (21.2, 660, 840)


def test_partial_angels_landing_distance_is_not_a_complete_hike():
    r = row("zion", "Angels Landing", candidates=("distance",),
            distance="This duration only accounts for the 0.5 mi Angels Landing Trail.",
            duration="1-2 hours")
    assert routes_for(r) == []


def test_duplicate_sources_merge_and_preserve_provenance():
    a = row("zion", "Canyon Overlook", duration="1-2 hours", difficulty="moderate")
    b = row("zion", "Canyon Overlook Trail", distance="1 mi roundtrip",
            elevation="Elevation Gain: 163 ft", source_url="https://www.nps.gov/other")
    x = normalize(a, routes_for(a)[0])
    y = normalize(b, routes_for(b)[0])
    assert x["trail_id"] == y["trail_id"]
    result = merge(x, y)
    assert result["difficulty"] == "normal"
    assert result["elevation_gain_ft"] == 163
    assert len(result["source_urls"]) == 2
    assert len(result["source_records"]) == 2


def test_access_is_not_assumed_open():
    r = row("mora", description="Hike to the lake.")
    assert access(r, Route("", 1, "loop"))[0] == "unknown"
    r = row("mora", description="This trail is open to hikers.")
    assert access(r, Route("", 1, "loop"))[0] == "open"
    r = row("mora", description="The road is closed in winter.")
    assert access(r, Route("", 1, "loop"))[0] == "unknown"
    r = row("grsm", "Hike to Laurel Falls")
    assert access(r, Route("", 2.6, "out_and_back"))[0] == "closed"


def test_invalid_duration_is_rejected():
    r = row("mora", distance="3 miles roundtrip", duration="2 hours")
    trail = normalize(r, routes_for(r)[0])
    trail["duration_pessimistic_min"] = 30
    with pytest.raises(ValueError):
        validate([trail], {"mora"})


def test_build_excludes_unusable_distance_and_keeps_valid_activity(tmp_path, monkeypatch):
    from scripts import preprocess_data

    parks = [{"parkCode": code, "fullName": code, "states": "XX",
              "description": "", "url": "https://www.nps.gov/" + code}
             for code in preprocess_data.PARKS]
    (tmp_path / "parks.json").write_text(json.dumps({"data": parks}))
    (tmp_path / "manifest.json").write_text("{}")
    valid = row("mora", distance="1 mile roundtrip")
    invalid = row("mora", "Missing Trail")
    monkeypatch.setattr(preprocess_data, "inspect", lambda path, codes: ([valid, invalid], []))
    p, trails, report = build(tmp_path)
    assert len(p) == 5
    assert len(trails) == 1
    assert report["source_records"] == 2
    assert report["excluded_source_records"][0]["name"] == "Missing Trail"


def national_row(name="Test Trail", **fields):
    r = row("arch", name, **fields)
    r["national_source"] = "place"
    return r


def test_national_roundtrip_shape_can_be_unknown():
    r = national_row(distance="Roundtrip Distance: 0.6 mi (1 km)", duration="Time: 15-30 min")
    trail = normalize(r, routes_for(r)[0])
    assert trail["distance_miles"] == .6
    assert trail["trail_type"] == "unknown"
    assert trail["duration_average_min"] == 22.5
    assert trail["duration_pessimistic_min"] == 30


def test_national_loop_title_preserves_complete_distance():
    r = national_row("Bald Peak Loop", distance="Distance: 2.7 miles round trip", duration="1-2 Hours")
    trail = normalize(r, routes_for(r)[0])
    assert (trail["trail_type"], trail["distance_miles"], trail["duration_average_min"]) == ("loop", 2.7, 90)


def test_national_rejects_ambiguous_or_unscoped_distances():
    for d in ("Distance: 2-3 miles round trip", "Distance: 2 miles or 3 miles round trip",
              "Distance: 2 miles round trip | Distance: 3 miles round trip",
              "Distance: 2 miles round trip partial segment"):
        assert routes_for(national_row(distance=d)) == []
    assert routes_for(national_row(candidates=("distance",), distance="The parking lot is 2 miles away.")) == []


def test_national_one_way_uses_scoped_time():
    r = national_row(distance="Distance: 2 miles one way", description="Return by the same trail.",
                     duration="1 hour one way")
    t = normalize(r, routes_for(r)[0])
    assert (t["distance_miles"], t["trail_type"], t["duration_average_min"]) == (4, "out_and_back", 120)
    r = national_row(distance="Distance: 2 miles one way", description="Return by the same trail.",
                     duration="1 hour")
    assert normalize(r, routes_for(r)[0])["duration_source"] == "estimated"


def test_national_optional_fields_and_duration_remain_conservative():
    r = national_row(distance="Distance: 3 miles round trip", elevation="Elevation Change: 30 ft",
                     trailhead="A connector trail leads to another trailhead.", candidates=("trailhead",),
                     duration="1 hour one way", description="The trail is closed for repairs.")
    trail = normalize(r, routes_for(r)[0])
    assert trail["elevation_gain_ft"] is None
    assert trail["trailhead"] is None
    assert trail["duration_source"] == "estimated"
    assert trail["access_status"] == "closed"
    r = national_row(distance="Distance: 3 miles loop", elevation="Elevation Gain: 100 ft")
    assert normalize(r, routes_for(r)[0])["elevation_gain_ft"] == 100


def test_national_matching_routes_merge_but_conflicts_remain_grouped():
    from scripts.preprocess_data import add_national_trail
    by_id = {}
    for distance, url in [("2 miles round trip", "https://www.nps.gov/a"),
                          ("2 miles round trip", "https://www.nps.gov/b"),
                          ("3 miles round trip", "https://www.nps.gov/c")]:
        r = national_row(distance=distance, source_url=url)
        add_national_trail(by_id, normalize(r, routes_for(r)[0]))
    assert len(by_id) == 2
    assert len({t["trail_group_id"] for t in by_id.values()}) == 1
    assert len(next(iter(by_id.values()))["source_urls"]) == 2



def test_national_unspecified_direction_defaults_to_one_way():
    r = national_row(distance="Distance: 3 miles", duration="Time: 1 hour",
                     elevation="Elevation Gain: 100 ft")
    t = normalize(r, routes_for(r)[0])
    assert (t["distance_miles"], t["trail_type"]) == (6, "out_and_back")
    assert t["duration_source"] == "estimated"
    assert t["elevation_gain_ft"] is None
    assert "assumed" in t["processing_notes"][0]


def test_national_separate_route_type_prevents_double_counting():
    for fields in ({"trail_type": "Loop"}, {"trail_type": "Round trip"}):
        r = national_row(distance="Distance: 3 miles", **fields)
        assert routes_for(r)[0].miles == 3
    assert routes_for(national_row("Lake Loop", distance="Distance: 3 miles"))[0].miles == 3


def test_national_one_way_return_assumption_has_explicit_exceptions():
    assert routes_for(national_row(distance="Distance: 2 miles one way"))[0].miles == 4
    assert routes_for(national_row(distance="Distance: 2 miles one way",
                                  description="Return is prohibited.")) == []


def test_national_candidate_mileage_must_describe_the_hike():
    r = national_row(candidates=("distance",), distance="This is a 2-mile trail.")
    assert routes_for(r)[0].miles == 4
    r = national_row(candidates=("distance",), distance="2 miles round trip")
    assert routes_for(r)[0].miles == 2
    assert routes_for(national_row(candidates=("distance",),
                                   distance="Drive 2 miles to the trailhead.")) == []
    assert routes_for(national_row(distance="Distance: 1/2 mile")) == []


def test_national_network_total_is_not_a_hike():
    assert routes_for(national_row("Hike Schoodic Peninsula Trails",
                                  distance="Distance: 7.5 miles (for whole network)")) == []


def test_national_multiday_duration_is_excluded():
    r = national_row("Under-the-Rim Trail", distance="Distance: 22.9 miles",
                     description="Approximate Time: 2-3 days")
    assert routes_for(r) == []
    r = national_row(distance="Distance: 2 miles")
    r["source_duration_label"] = "2-3 Days"
    assert routes_for(r) == []


def test_national_matching_roundtrip_description_prevents_doubling():
    r = national_row("Hike to Lexington Arch", distance="Distance: 5.6 miles / 9.0 kilometers",
                     description="The new trailhead makes for a ~5.6 mile round trip hike.",
                     duration="2-4 Hours")
    t = normalize(r, routes_for(r)[0])
    assert t["distance_miles"] == 5.6
    assert t["duration_average_min"] == 180
    assert "corroborated" in t["processing_notes"][0]


def test_national_unrelated_roundtrip_does_not_override_distance():
    r = national_row(distance="Distance: 3 miles",
                     description="A nearby trail is 2 miles round trip.")
    assert routes_for(r)[0].miles == 6


def test_national_repeated_same_distance_labels_are_not_conflicts():
    r = national_row(distance="Distance: 0.8 miles | Length: 0.8 mi roundtrip")
    assert routes_for(r)[0].miles == .8


@pytest.mark.parametrize("park, filename, expected", [
    ("acad", "hike-schoodic.htm", None),
    ("brca", "mossy-cave-trail.htm", .8),
    ("brca", "figure-8-combination.htm", 6.4),
    ("brca", "under-the-rim-trail.htm", None),
    ("grba", "hike-to-lexington-arch.htm", 5.6),
])
def test_national_reviewed_snapshot_regression(park, filename, expected):
    from scripts.config import RAW_DIR
    from scripts.inspect_data import parse, national_detail_records
    path = f"hiking/{park}/candidate_details/{filename}"
    root = parse((RAW_DIR / path).read_text(encoding="utf-8"))
    [r] = national_detail_records(park, path, "https://www.nps.gov/test", root)
    routes = routes_for(r)
    if expected is None:
        assert routes == []
    else:
        assert len(routes) == 1
        assert routes[0].miles == pytest.approx(expected)


@pytest.mark.parametrize("distance, miles", [
    ("Distance: 1-mile circuit hike", 1.0),
    ("Distance: 6.5-mile circuit hike", 6.5),
])
def test_national_circuit_is_a_complete_loop(distance, miles):
    r = national_row(distance=distance, duration="2 Hours")
    t = normalize(r, routes_for(r)[0])
    assert (t["distance_miles"], t["trail_type"]) == (miles, "loop")
    assert t["duration_source"] == "official"


def test_national_named_loop_corroboration_is_activity_specific():
    r = national_row("Hike the Serviceberry Trail", distance="Distance: 3.2 miles",
                     description="The 3.2 mile Serviceberry Loop is a wonderful loop trail.")
    [route] = routes_for(r)
    assert (route.miles, route.kind) == (3.2, "loop")
    r = national_row("Hike the Serviceberry Trail", distance="Distance: 3.2 miles",
                     description="The nearby 3.2 mile Other Loop is another option.")
    assert routes_for(r)[0].miles == 6.4


def test_national_generic_guide_heading_is_not_an_activity():
    r = national_row("Description", distance="Distance: 17.4 miles to Glacier Meadows")
    r["national_source"] = "guide_section"
    assert routes_for(r) == []
    r = national_row("Brooks Falls Trail", distance="Distance: 1.2 mi")
    r["national_source"] = "guide_section"
    assert routes_for(r)[0].miles == 2.4


def test_national_minimum_overnight_duration_is_excluded():
    r = national_row(distance="Distance: 18.8 miles",
                     description="Duration: Minimum of one night, two days.")
    assert routes_for(r) == []
    r = national_row(distance="Distance: 2 miles round trip",
                     description="Overnight stays require a permit.")
    assert routes_for(r)[0].miles == 2


@pytest.mark.parametrize("park, filename, expected", [
    ("shen", "blackrock-summit.htm", 1.0),
    ("grba", "hike-the-serviceberry-trail.htm", 3.2),
    ("gumo", "gumo_pinesprings2mckittrickcyn.htm", None),
])
def test_national_second_reviewed_snapshot_regression(park, filename, expected):
    from scripts.config import RAW_DIR
    from scripts.inspect_data import parse, national_detail_records
    path = f"hiking/{park}/candidate_details/{filename}"
    root = parse((RAW_DIR / path).read_text(encoding="utf-8"))
    [r] = national_detail_records(park, path, "https://www.nps.gov/test", root)
    routes = routes_for(r)
    if expected is None:
        assert routes == []
    else:
        assert len(routes) == 1
        assert routes[0].miles == pytest.approx(expected)
        assert routes[0].kind == "loop"


def test_national_hoh_guide_does_not_create_description_activity():
    from scripts.config import RAW_DIR
    from scripts.inspect_data import parse, national_guide_records
    path = "hiking/olym/discovery/hoh-river-trail-e150b84d2c64.html"
    root = parse((RAW_DIR / path).read_text(encoding="utf-8"))
    rows = national_guide_records("olym", path, "https://www.nps.gov/test", root)
    descriptions = [r for r in rows if r["fields"]["name"]["evidence"] == "Description"]
    assert descriptions
    assert all(not routes_for(r) for r in descriptions)
