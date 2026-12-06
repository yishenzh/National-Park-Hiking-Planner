"""Load the accepted local database without network access."""

import json
from pathlib import Path
from types import MappingProxyType

from .models import NationalPark, Trail


DEFAULT_DATA = Path(__file__).resolve().parents[1] / "data" / "processed"


def _load_records(path):
    with Path(path).open(encoding="utf-8") as stream:
        records = json.load(stream)
    if not isinstance(records, list):
        raise ValueError(f"Expected JSON array in {path}")
    return records


class ParkDatabase:
    """Indexed snapshot of parks and activities.

    Every activity references exactly one known park; trail IDs are globally
    unique. Parks with no activities remain present. Membership is sealed
    after construction so the local and global indexes cannot diverge.
    """

    def __init__(self, parks):
        self._parks = {}
        self._trails = {}
        for park in parks:
            if not isinstance(park, NationalPark):
                raise ValueError("Expected NationalPark objects")
            if park.park_code in self._parks:
                raise ValueError(f"Duplicate park code: {park.park_code}")
            self._parks[park.park_code] = park
            for trail in park.get_trails():
                if trail.trail_id in self._trails:
                    raise ValueError(f"Duplicate trail ID: {trail.trail_id}")
                self._trails[trail.trail_id] = trail
        for park in self._parks.values():
            park._seal()

    @classmethod
    def load(cls, parks_path=DEFAULT_DATA / "parks.json",
             trails_path=DEFAULT_DATA / "trails.json"):
        """Construct a new database, rejecting invalid data rather than skipping it."""
        parks = {}
        for record in _load_records(parks_path):
            park = NationalPark.from_dict(record)
            if park.park_code in parks:
                raise ValueError(f"Duplicate park code: {park.park_code}")
            parks[park.park_code] = park
        for record in _load_records(trails_path):
            trail = Trail.from_dict(record)
            if trail.park_code not in parks:
                raise ValueError(f"Unknown park code: {trail.park_code}")
            parks[trail.park_code].add_trail(trail)
        return cls(parks.values())

    @property
    def parks(self):
        return MappingProxyType(self._parks)

    def get_park(self, park_code):
        return self._parks[park_code]

    def list_parks(self):
        return tuple(self._parks.values())

    def search_parks(self, keyword):
        """Case-insensitive substring search on official park names."""
        if not isinstance(keyword, str) or not keyword.strip():
            raise ValueError("Search keyword must be nonempty")
        keyword = keyword.strip().casefold()
        return tuple(p for p in self._parks.values() if keyword in p.name.casefold())

    def get_trail(self, trail_id):
        return self._trails[trail_id]
