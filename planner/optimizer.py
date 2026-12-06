"""Grouped two-resource optimization with deterministic lexicographic ranking."""

from bisect import bisect_left
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import isfinite
from time import monotonic

from .models import NationalPark, Trail


def _budget(value, name, maximum=None):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not isfinite(value) or value < 0
            or (maximum is not None and value > maximum)):
        raise ValueError(f"Invalid {name}")
    return Decimal(str(value))


def _micromiles(trail):
    value = Decimal(str(trail.distance_miles)) * 1_000_000
    if value != value.to_integral_value():
        raise ValueError("Planner distances must have at most six decimal places")
    return int(value)


@dataclass(frozen=True)
class HikingPlan:
    """A feasible selection, not an ordered itinerary or live safety advisory."""

    park_code: str
    trails: tuple[Trail, ...]
    time_budget_min: float
    exertion_budget_points: float
    duration_mode: str
    objective: str
    algorithm: str

    @property
    def trail_ids(self):
        return tuple(t.trail_id for t in self.trails)

    @property
    def trail_count(self):
        return len(self.trails)

    @property
    def total_distance_miles(self):
        return sum(_micromiles(t) for t in self.trails) / 1_000_000

    @property
    def total_time_slots(self):
        return sum(t.get_time_slots(self.duration_mode) for t in self.trails)

    @property
    def total_time_min(self):
        return self.total_time_slots * 30

    @property
    def estimated_time_min(self):
        return sum(t.get_duration(self.duration_mode) for t in self.trails)

    @property
    def total_exertion_units(self):
        return sum(t.get_exertion_units() for t in self.trails)

    @property
    def total_exertion_points(self):
        return self.total_exertion_units / 2

    @property
    def raw_exertion_points(self):
        return sum(t.get_exertion_points() for t in self.trails)

    @property
    def unknown_access_trails(self):
        return tuple(t for t in self.trails if t.access_status == "unknown")


@dataclass(frozen=True)
class _Item:
    trail_id: str
    group: str
    time: int
    exertion: int
    distance: int


@dataclass(frozen=True)
class _State:
    ids: tuple[str, ...] = ()
    distance: int = 0
    time: int = 0
    exertion: int = 0

    def add(self, item):
        pos = bisect_left(self.ids, item.trail_id)
        return _State(self.ids[:pos] + (item.trail_id,) + self.ids[pos:],
                      self.distance + item.distance, self.time + item.time,
                      self.exertion + item.exertion)

    def rank(self, objective):
        # Smaller tuple is better; all five priorities are strict.
        count = len(self.ids)
        primary = (-count, -self.distance) if objective == "count" else (-self.distance, -count)
        return (*primary, self.time, self.exertion, self.ids)


class HikingPlanner:
    """Optimize one park under additive time and relative exertion budgets.

    DP and exhaustive search are exact under the accepted discrete model.
    Greedy is a feasible heuristic, not an exact solver.
    """

    def __init__(self, park):
        if not isinstance(park, NationalPark):
            raise ValueError("Expected NationalPark")
        self.park = park

    def recommend(self, time_budget_min, exertion_budget_points,
                  duration_mode="average", objective="count", algorithm="dp",
                  *, timeout_seconds=5.0):
        """Return a HikingPlan. Exhaustive search raises TimeoutError if unfinished.

        Time input is minutes (0 through 1440), exertion input is points (>=0).
        timeout_seconds applies only to brute_force, and must be positive.
        """
        time_budget = _budget(time_budget_min, "time budget", 1440)
        exertion_budget = _budget(exertion_budget_points, "exertion budget")
        if duration_mode not in ("average", "pessimistic"):
            raise ValueError("Invalid duration mode")
        if objective not in ("count", "distance"):
            raise ValueError("Invalid objective")
        if algorithm not in ("dp", "greedy", "brute_force"):
            raise ValueError("Invalid algorithm")
        if algorithm == "brute_force":
            _budget(timeout_seconds, "timeout")
            if timeout_seconds == 0:
                raise ValueError("Timeout must be positive")
        T = int(time_budget / 30)
        E = int(exertion_budget * 2)

        groups = {}
        for trail in self.park.get_eligible_trails():
            item = _Item(trail.trail_id, trail.trail_group_id,
                         trail.get_time_slots(duration_mode),
                         trail.get_exertion_units(), _micromiles(trail))
            if item.time <= T and item.exertion <= E:
                groups.setdefault(item.group, []).append(item)
        groups = tuple(tuple(sorted(items, key=lambda i: i.trail_id))
                       for _, items in sorted(groups.items()))

        if algorithm == "dp":
            best = self._dp(groups, T, E, objective)
        elif algorithm == "greedy":
            best = self._greedy(groups, T, E, objective)
        else:
            best = self._brute_force(groups, T, E, objective, timeout_seconds)

        return HikingPlan(self.park.park_code,
                          tuple(self.park.get_trail(i) for i in best.ids),
                          time_budget_min, exertion_budget_points,
                          duration_mode, objective, algorithm)

    @staticmethod
    def _dp(groups, T, E, objective):
        # Exact used-cost states. Each group reads only the previous layer,
        # so variants of the same group cannot be combined.
        previous = {(0, 0): _State()}
        for group in groups:
            current = previous.copy()
            for state in previous.values():
                for item in group:
                    if state.time + item.time > T or state.exertion + item.exertion > E:
                        continue
                    candidate = state.add(item)
                    key = (candidate.time, candidate.exertion)
                    incumbent = current.get(key)
                    if incumbent is None or candidate.rank(objective) < incumbent.rank(objective):
                        current[key] = candidate
            previous = current
        return min(previous.values(), key=lambda state: state.rank(objective))

    @staticmethod
    def _greedy(groups, T, E, objective):
        if not groups:
            return _State()
        # Primary value divided by normalized combined resource cost.
        # Fractions make the density ordering exact.
        def rank(item):
            value = 1 if objective == "count" else item.distance
            cost = Fraction(item.time, T) + Fraction(item.exertion, E)
            density = Fraction(value) / cost
            return (-density, *_State().add(item).rank(objective))

        best = _State()
        used = set()
        for item in sorted((i for group in groups for i in group), key=rank):
            if (item.group not in used and best.time + item.time <= T
                    and best.exertion + item.exertion <= E):
                best = best.add(item)
                used.add(item.group)
        return best

    @staticmethod
    def _brute_force(groups, T, E, objective, timeout_seconds):
        # Cooperative monotonic-clock watchdog. Never return an unfinished
        # search as exact. Iterative DFS avoids Python recursion limits.
        deadline = monotonic() + timeout_seconds
        best = _State()
        stack = [(0, best)]
        while stack:
            if monotonic() >= deadline:
                raise TimeoutError("Exhaustive search exceeded its time limit")
            index, state = stack.pop()
            if index == len(groups):
                if state.rank(objective) < best.rank(objective):
                    best = state
                continue
            stack.append((index + 1, state))
            for item in groups[index]:
                if monotonic() >= deadline:
                    raise TimeoutError("Exhaustive search exceeded its time limit")
                if state.time + item.time <= T and state.exertion + item.exertion <= E:
                    stack.append((index + 1, state.add(item)))
        if monotonic() >= deadline:
            raise TimeoutError("Exhaustive search exceeded its time limit")
        return best
