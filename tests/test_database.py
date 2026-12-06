import json

import pytest

from planner.database import ParkDatabase
from planner.models import Trail
from test_models import park_record, trail_record


def write_database(tmp_path, parks, trails):
    p = tmp_path / "parks.json"
    t = tmp_path / "trails.json"
    p.write_text(json.dumps(parks), encoding="utf-8")
    t.write_text(json.dumps(trails), encoding="utf-8")
    return p, t


def test_database_load_and_queries(tmp_path):
    paths = write_database(tmp_path, [park_record(), park_record(park_code="empty", name="Empty Park")],
                           [trail_record(), trail_record(trail_id="test_b", access_status="closed")])
    db = ParkDatabase.load(*paths)
    park = db.get_park("test")
    assert len(db.list_parks()) == 2
    assert db.get_park("empty").get_trails() == ()
    assert db.search_parks(" TEST ") == (park,)
    assert db.search_parks("absent") == ()
    assert db.get_trail("test_a") is park.get_trail("test_a")
    assert len(park.get_eligible_trails()) == 1
    assert len(park.get_trail_groups()["test_group"]) == 2
    with pytest.raises(KeyError):
        db.get_park("missing")
    with pytest.raises(KeyError):
        db.get_trail("missing")
    with pytest.raises(ValueError):
        db.search_parks(" ")
    with pytest.raises(ValueError):
        park.add_trail(Trail.from_dict(trail_record(trail_id="test_c")))
    with pytest.raises(TypeError):
        db.parks["new"] = park


@pytest.mark.parametrize("parks,trails", [
    ([park_record(), park_record()], []),
    ([park_record()], [trail_record(park_code="absent")]),
    ([park_record()], [trail_record(), trail_record()]),
    ([park_record(), park_record(park_code="other")],
     [trail_record(), trail_record(park_code="other")]),
    ([park_record()], [trail_record(distance_miles=-1)]),
    ({}, []),
    ([park_record()], {}),
])
def test_invalid_database(tmp_path, parks, trails):
    with pytest.raises(ValueError):
        ParkDatabase.load(*write_database(tmp_path, parks, trails))


def test_frozen_national_database():
    db = ParkDatabase.load()
    parks = db.list_parks()
    trails = [trail for park in parks for trail in park.get_trails()]
    assert len(parks) == 63
    assert len(trails) == 439
    assert sum(bool(p.get_trails()) for p in parks) == 23
    assert sum(t.access_status == "closed" for t in trails) == 9
    assert sum(t.is_eligible() for t in trails) == 430
    assert len(db.get_park("yell").get_trails()) == 56
    assert all(db.get_trail(t.trail_id) is t for t in trails)
