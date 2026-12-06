import dataclasses

import pytest

from planner.models import NationalPark, Trail


def trail_record(**changes):
    data = dict(
        trail_id="test_a", trail_group_id="test_group", park_code="test",
        name="Test Trail", region=None, distance_miles=2.5, trail_type="loop",
        difficulty="normal", duration_average_min=60, duration_pessimistic_min=90,
        duration_source="estimated", duration_source_min=None,
        duration_source_max=None, elevation_gain_ft=None, trailhead=None,
        access_status="unknown", access_notes=None, description=None,
        source_urls=["https://www.nps.gov/test"],
        source_records=[{"file": "test.html", "retrieved_at": None}],
        processing_notes=[],
    )
    data.update(changes)
    return data


def park_record(**changes):
    data = dict(park_code="test", name="Test National Park", states="MI",
                description="", source_url="https://www.nps.gov/test")
    data.update(changes)
    return data


@pytest.mark.parametrize("minutes, slots", [(0.1, 1), (30, 1), (30.000001, 2), (60, 2), (115.2, 4), (1440, 48)])
def test_time_slots(minutes, slots):
    trail = Trail.from_dict(trail_record(duration_average_min=minutes,
                                         duration_pessimistic_min=minutes))
    assert trail.get_time_slots("average") == slots
    assert trail.get_time_slots("pessimistic") == slots


def test_duration_modes():
    trail = Trail.from_dict(trail_record())
    assert trail.get_duration("average") == 60
    assert trail.get_duration("pessimistic") == 90
    assert trail.get_time_slots("pessimistic") == 3
    with pytest.raises(ValueError):
        trail.get_duration("invalid")


@pytest.mark.parametrize("status, expected", [("open", True), ("unknown", True), ("closed", False)])
def test_access_eligibility(status, expected):
    assert Trail.from_dict(trail_record(access_status=status)).is_eligible() is expected


@pytest.mark.parametrize("changes", [
    {"distance_miles": 0}, {"distance_miles": float("nan")}, {"distance_miles": True},
    {"duration_average_min": -1}, {"duration_pessimistic_min": 30},
    {"trail_id": ""}, {"trail_group_id": ""}, {"difficulty": "extreme"},
    {"trail_type": "other"}, {"access_status": "maybe"},
    {"source_urls": []}, {"source_records": []}, {"elevation_gain_ft": -1},
    {"duration_source": "official"}, {"duration_source_min": 30},
    {"duration_source": "official", "duration_source_min": 90, "duration_source_max": 60},
])
def test_invalid_trail_records(changes):
    with pytest.raises(ValueError):
        Trail.from_dict(trail_record(**changes))


def test_missing_field():
    data = trail_record()
    del data["name"]
    with pytest.raises(ValueError):
        Trail.from_dict(data)


def test_immutable_provenance():
    data = trail_record()
    trail = Trail.from_dict(data)
    data["source_records"][0]["file"] = "changed"
    data["source_urls"].append("changed")
    assert trail.source_records[0]["file"] == "test.html"
    assert len(trail.source_urls) == 1
    with pytest.raises(TypeError):
        trail.source_records[0]["file"] = "changed"
    with pytest.raises(dataclasses.FrozenInstanceError):
        trail.trail_id = "changed"


def test_park_index_eligibility_and_groups():
    park = NationalPark.from_dict(park_record())
    a = Trail.from_dict(trail_record())
    b = Trail.from_dict(trail_record(trail_id="test_b", access_status="closed"))
    park.add_trail(a)
    park.add_trail(b)
    assert park.get_trail("test_a") is a
    assert park.get_trails() == (a, b)
    assert park.get_eligible_trails() == (a,)
    assert park.get_trail_groups() == {"test_group": (a, b)}
    with pytest.raises(ValueError):
        park.add_trail(a)
    with pytest.raises(ValueError):
        park.add_trail(Trail.from_dict(trail_record(park_code="other")))
    with pytest.raises(KeyError):
        park.get_trail("missing")


@pytest.mark.parametrize("difficulty, expected_points, expected_units", [
    ("easy", 4.0, 8),
    ("normal", 6.0, 12),
    ("hard", 8.0, 16),
    ("unknown", 6.0, 12),
])
def test_exertion_weights(difficulty, expected_points, expected_units):
    trail = Trail.from_dict(trail_record(distance_miles=4, difficulty=difficulty))
    assert trail.get_exertion_points() == expected_points
    assert trail.get_exertion_units() == expected_units


@pytest.mark.parametrize("distance, difficulty, expected_points, expected_units", [
    (0.1, "easy", 0.1, 1),
    (0.499999, "easy", 0.499999, 1),
    (0.5, "easy", 0.5, 1),
    (0.500001, "easy", 0.500001, 2),
    (2.5, "normal", 3.75, 8),
    (2.7, "hard", 5.4, 11),
    (0.75, "hard", 1.5, 3),
    (1.000001, "normal", 1.5000015, 4),
])
def test_exertion_rounding(distance, difficulty, expected_points, expected_units):
    trail = Trail.from_dict(trail_record(distance_miles=distance, difficulty=difficulty))
    assert trail.get_exertion_points() == pytest.approx(expected_points)
    assert trail.get_exertion_units() == expected_units


def test_exertion_is_independent_of_optional_elevation_and_duration():
    a = Trail.from_dict(trail_record(difficulty="unknown"))
    b = Trail.from_dict(trail_record(difficulty="unknown", elevation_gain_ft=2000,
                                    duration_average_min=120, duration_pessimistic_min=180))
    assert a.get_exertion_points() == b.get_exertion_points()
    assert a.get_exertion_units() == b.get_exertion_units()


def test_exertion_rounds_each_activity_before_summing():
    a = Trail.from_dict(trail_record(distance_miles=0.6, difficulty="easy"))
    b = Trail.from_dict(trail_record(trail_id="test_b", distance_miles=0.6,
                                    difficulty="easy"))
    assert a.get_exertion_points() + b.get_exertion_points() == pytest.approx(1.2)
    assert a.get_exertion_units() + b.get_exertion_units() == 4
