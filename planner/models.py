"""Domain models for complete, independently selectable hiking activities."""

from dataclasses import dataclass, field
from decimal import Decimal
from math import ceil, isfinite
from types import MappingProxyType
from typing import Mapping


# Relative difficulty weights, not physiological energy expenditure.
EXERTION_WEIGHTS = MappingProxyType({
    "easy": Decimal("1.0"),
    "normal": Decimal("1.5"),
    "hard": Decimal("2.0"),
    "unknown": Decimal("1.5"),
})
EXERTION_UNIT = Decimal("0.5")


def _text(value, name, *, optional=False, empty=False):
    if optional and value is None:
        return
    if not isinstance(value, str) or (not empty and not value.strip()):
        raise ValueError(f"{name} must be a valid string")


def _number(value, name, *, optional=False, zero=False):
    if optional and value is None:
        return
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not isfinite(value) or value < 0 or (not zero and value == 0)):
        raise ValueError(f"{name} must be a finite {'nonnegative' if zero else 'positive'} number")


def _strings(values, name, *, nonempty=False):
    if not isinstance(values, (list, tuple)) or (nonempty and not values):
        raise ValueError(f"{name} must be a sequence of strings")
    for value in values:
        _text(value, name)
    return tuple(values)


@dataclass(frozen=True)
class Trail:
    """A complete hiking activity with validated costs and source provenance.

    IDs, route type, distance and duration are immutable. Unknown access is
    eligible for planning, but is not a statement that the trail is open.
    """

    trail_id: str
    trail_group_id: str
    park_code: str
    name: str
    region: str | None
    distance_miles: float
    trail_type: str
    difficulty: str
    duration_average_min: float
    duration_pessimistic_min: float
    duration_source: str
    duration_source_min: float | None
    duration_source_max: float | None
    elevation_gain_ft: float | None
    trailhead: str | None
    access_status: str
    access_notes: str | None
    description: str | None
    source_urls: tuple[str, ...]
    source_records: tuple[Mapping, ...]
    processing_notes: tuple[str, ...]

    def __post_init__(self):
        for name in ("trail_id", "trail_group_id", "park_code", "name"):
            _text(getattr(self, name), name)
        for name in ("region", "trailhead", "access_notes", "description"):
            _text(getattr(self, name), name, optional=True, empty=True)
        for name, choices in (
            ("trail_type", ("out_and_back", "loop", "unknown")),
            ("difficulty", ("easy", "normal", "hard", "unknown")),
            ("access_status", ("open", "closed", "unknown")),
            ("duration_source", ("official", "estimated")),
        ):
            if getattr(self, name) not in choices:
                raise ValueError(f"Invalid {name}: {getattr(self, name)!r}")
        for name in ("distance_miles", "duration_average_min", "duration_pessimistic_min"):
            _number(getattr(self, name), name)
        if self.duration_pessimistic_min < self.duration_average_min:
            raise ValueError("Pessimistic duration must not be less than average")
        _number(self.elevation_gain_ft, "elevation_gain_ft", optional=True, zero=True)
        if self.duration_source == "official":
            _number(self.duration_source_min, "duration_source_min")
            _number(self.duration_source_max, "duration_source_max")
            if self.duration_source_min > self.duration_source_max:
                raise ValueError("Official duration bounds are reversed")
        elif self.duration_source_min is not None or self.duration_source_max is not None:
            raise ValueError("Estimated durations must not have official bounds")
        object.__setattr__(self, "source_urls", _strings(self.source_urls, "source_urls", nonempty=True))
        object.__setattr__(self, "processing_notes", _strings(self.processing_notes, "processing_notes"))
        if not isinstance(self.source_records, (list, tuple)) or not self.source_records:
            raise ValueError("source_records must contain provenance objects")
        records = []
        for record in self.source_records:
            if not isinstance(record, Mapping):
                raise ValueError("Invalid source record")
            _text(record.get("file"), "source_records.file")
            # The accepted schema contains only string or null evidence values.
            if any(not isinstance(k, str) or (v is not None and not isinstance(v, str))
                   for k, v in record.items()):
                raise ValueError("Invalid source record evidence")
            records.append(MappingProxyType(dict(record)))
        object.__setattr__(self, "source_records", tuple(records))

    @classmethod
    def from_dict(cls, data):
        """Load the standardized JSON contract; reject missing or extra fields."""
        if not isinstance(data, dict):
            raise ValueError("Trail record must be an object")
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError(f"Invalid trail fields: {exc}") from exc

    def get_duration(self, mode="average"):
        """Return minutes in the requested duration mode."""
        if mode == "average":
            return self.duration_average_min
        if mode == "pessimistic":
            return self.duration_pessimistic_min
        raise ValueError("Duration mode must be average or pessimistic")

    def get_time_slots(self, mode="average"):
        """Round each activity up to complete 30-minute slots."""
        return ceil(self.get_duration(mode) / 30)

    def _exertion_points(self):
        # Use the decimal representation of the source mileage so that
        # floating-point error does not add a unit at an exact boundary.
        return Decimal(str(self.distance_miles)) * EXERTION_WEIGHTS[self.difficulty]

    def get_exertion_points(self):
        """Return the unrounded relative exertion cost in points."""
        return float(self._exertion_points())

    def get_exertion_units(self):
        """Round each activity up to an integer number of 0.5-point units."""
        return ceil(self._exertion_points() / EXERTION_UNIT)

    def is_eligible(self):
        """Exclude known closed activities; unknown remains eligible with warning."""
        return self.access_status != "closed"


@dataclass(frozen=True)
class NationalPark:
    """Park metadata and a trail-ID index; a loaded database seals membership."""

    park_code: str
    name: str
    states: str
    description: str
    source_url: str
    _trails: dict[str, Trail] = field(default_factory=dict, init=False, repr=False, compare=False)
    _sealed: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self):
        for name in ("park_code", "name", "source_url"):
            _text(getattr(self, name), name)
        for name in ("states", "description"):
            _text(getattr(self, name), name, empty=True)

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Park record must be an object")
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError(f"Invalid park fields: {exc}") from exc

    @property
    def trails(self):
        """Read-only view of the trail-ID index."""
        return MappingProxyType(self._trails)

    def add_trail(self, trail):
        """Attach a unique activity of this park before database sealing."""
        if self._sealed:
            raise ValueError("Cannot change membership of a loaded park")
        if not isinstance(trail, Trail) or trail.park_code != self.park_code:
            raise ValueError("Trail belongs to a different park")
        if trail.trail_id in self._trails:
            raise ValueError(f"Duplicate trail ID: {trail.trail_id}")
        self._trails[trail.trail_id] = trail

    def _seal(self):
        object.__setattr__(self, "_sealed", True)

    def get_trail(self, trail_id):
        """Return a trail or raise KeyError."""
        return self._trails[trail_id]

    def get_trails(self):
        return tuple(self._trails.values())

    def get_eligible_trails(self):
        return tuple(t for t in self._trails.values() if t.is_eligible())

    def get_trail_groups(self):
        """Group all activities by mutual-exclusion ID; filter separately."""
        groups = {}
        for trail in self._trails.values():
            groups.setdefault(trail.trail_group_id, []).append(trail)
        return {key: tuple(values) for key, values in groups.items()}
