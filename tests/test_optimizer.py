"""Discriminating tests for the exact and heuristic solvers."""

from itertools import product
import random

import pytest

from planner import HikingPlanner, NationalPark, ParkDatabase, Trail
from test_models import park_record, trail_record


def make_park(rows):
    park = NationalPark.from_dict(park_record())
    for row in rows:
        name, group, distance, minutes, difficulty, access = row
        park.add_trail(Trail.from_dict(trail_record(
            trail_id=name, trail_group_id=group, distance_miles=distance,
            duration_average_min=minutes, duration_pessimistic_min=minutes * 2,
            difficulty=difficulty, access_status=access)))
    return park


def row(name, distance=1, minutes=30, group=None, difficulty="easy", access="unknown"):
    return (name, group or name, distance, minutes, difficulty, access)


@pytest.mark.parametrize("algorithm", ["dp", "greedy", "brute_force"])
def test_feasible_grouped_plan(algorithm):
    park = make_park([row("a_short"), row("a_long", 2, 60, "a_short"),
                      row("b"), row("closed", 10, access="closed")])
    plan = HikingPlanner(park).recommend(90, 4, objective="distance", algorithm=algorithm)
    assert plan.trail_count >= 1
    assert plan.total_time_min <= 90
    assert plan.total_exertion_points <= 4
    assert len({t.trail_group_id for t in plan.trails}) == plan.trail_count
    assert all(t.is_eligible() for t in plan.trails)
    assert plan.unknown_access_trails == plan.trails


@pytest.mark.parametrize("objective,expected", [("count", ("b", "c")), ("distance", ("a",))])
@pytest.mark.parametrize("algorithm", ["dp", "brute_force"])
def test_objectives_differ(objective, expected, algorithm):
    park = make_park([row("a", 4, 60), row("b", 1), row("c", 1)])
    assert HikingPlanner(park).recommend(60, 4, objective=objective, algorithm=algorithm).trail_ids == expected


@pytest.mark.parametrize("objective,rows,minutes,points,expected", [
    ("count", [row("a", 1), row("b", 2)], 30, 2, ("b",)),
    ("distance", [row("a", 2, 60), row("b"), row("c")], 60, 2, ("b", "c")),
    ("count", [row("a", 2, 60), row("b", 2, 30)], 60, 2, ("b",)),
    ("distance", [row("a", 2, difficulty="hard"), row("b", 2)], 30, 4, ("b",)),
    ("count", [row("z"), row("a")], 30, 1, ("a",)),
    ("distance", [row("z"), row("a")], 30, 1, ("a",)),
])
@pytest.mark.parametrize("algorithm", ["dp", "brute_force"])
def test_lexicographic_priorities_and_order(objective, rows, minutes, points, expected, algorithm):
    for ordering in (rows, list(reversed(rows))):
        plan = HikingPlanner(make_park(ordering)).recommend(
            minutes, points, objective=objective, algorithm=algorithm)
        assert plan.trail_ids == expected


@pytest.mark.parametrize("algorithm", ["dp", "greedy", "brute_force"])
def test_budget_flooring_and_modes(algorithm):
    park = make_park([row("a", 0.6, 31)])
    planner = HikingPlanner(park)
    assert planner.recommend(59.99, 1, algorithm=algorithm).trail_ids == ()
    assert planner.recommend(60, 0.99, algorithm=algorithm).trail_ids == ()
    assert planner.recommend(60, 1, algorithm=algorithm).trail_ids == ("a",)
    assert planner.recommend(60, 1, duration_mode="pessimistic", algorithm=algorithm).trail_ids == ()
    plan = planner.recommend(90, 1, duration_mode="pessimistic", algorithm=algorithm)
    assert plan.trail_ids == ("a",)
    assert plan.total_time_slots == 3
    assert plan.total_time_min == 90
    assert plan.estimated_time_min == 62
    assert plan.total_exertion_units == 2
    assert plan.raw_exertion_points == pytest.approx(0.6)


@pytest.mark.parametrize("algorithm", ["dp", "greedy", "brute_force"])
def test_empty_and_zero_budget(algorithm):
    assert HikingPlanner(make_park([])).recommend(60, 10, algorithm=algorithm).trail_ids == ()
    planner = HikingPlanner(make_park([row("a")]))
    assert planner.recommend(0, 10, algorithm=algorithm).trail_ids == ()
    assert planner.recommend(60, 0, algorithm=algorithm).trail_ids == ()


@pytest.mark.parametrize("kwargs", [
    {"time_budget_min": -1}, {"time_budget_min": 1440.1},
    {"time_budget_min": float("nan")}, {"time_budget_min": True},
    {"exertion_budget_points": -1}, {"exertion_budget_points": float("inf")},
    {"duration_mode": "other"}, {"objective": "other"}, {"algorithm": "other"},
    {"algorithm": "brute_force", "timeout_seconds": 0},
    {"algorithm": "brute_force", "timeout_seconds": -1},
    {"algorithm": "brute_force", "timeout_seconds": float("nan")},
])
def test_invalid_inputs(kwargs):
    args = dict(time_budget_min=60, exertion_budget_points=2)
    args.update(kwargs)
    with pytest.raises(ValueError):
        HikingPlanner(make_park([row("a")])).recommend(**args)


def test_watchdog(monkeypatch):
    # Deterministic fake monotonic clock rather than flaky wall-time assertion.
    ticks = iter([0.0, 0.0, 0.0, 2.0])
    monkeypatch.setattr("planner.optimizer.monotonic", lambda: next(ticks))
    with pytest.raises(TimeoutError, match="time limit"):
        HikingPlanner(make_park([row("a"), row("b")])).recommend(
            60, 2, algorithm="brute_force", timeout_seconds=1)


def test_greedy_counterexample():
    # A has best distance density but prevents selecting the better B+C pair.
    park = make_park([row("a", 3, 30), row("b", 2, 30), row("c", 2, 30)])
    planner = HikingPlanner(park)
    greedy = planner.recommend(60, 4, objective="distance", algorithm="greedy")
    exact = planner.recommend(60, 4, objective="distance")
    assert greedy.trail_ids == ("a",)
    assert exact.trail_ids == ("b", "c")
    assert greedy.total_distance_miles < exact.total_distance_miles


def test_exact_decimal_distance_tie():
    park = make_park([row("a", 0.1), row("b", 0.2), row("c", 0.3, 60)])
    for algorithm in ("dp", "brute_force"):
        plan = HikingPlanner(park).recommend(60, 1, objective="distance", algorithm=algorithm)
        assert plan.trail_ids == ("a", "b")


@pytest.mark.parametrize("objective,duration_mode", list(product(
    ("count", "distance"), ("average", "pessimistic"))))
def test_dp_matches_exhaustive_and_independent_subset_oracle(objective, duration_mode):
    rng = random.Random(507)
    for _ in range(30):
        rows = [row(f"t{i}", rng.randint(1, 12) / 4, rng.randint(1, 5) * 30,
                    f"g{rng.randrange(4)}", rng.choice(["easy", "normal", "hard", "unknown"]),
                    rng.choice(["unknown", "open", "closed"])) for i in range(8)]
        park = make_park(rows)
        T, E = rng.randint(0, 10), rng.randint(0, 20)
        planner = HikingPlanner(park)
        dp = planner.recommend(T * 30, E / 2, duration_mode, objective)
        brute = planner.recommend(T * 30, E / 2, duration_mode, objective, "brute_force")
        # Independently enumerate binary subsets, without solver state/rank helpers.
        candidates = []
        trails = park.get_trails()
        for mask in range(1 << len(trails)):
            chosen = [t for i, t in enumerate(trails) if mask & (1 << i)]
            if any(t.access_status == "closed" for t in chosen):
                continue
            if len({t.trail_group_id for t in chosen}) != len(chosen):
                continue
            time = sum(t.get_time_slots(duration_mode) for t in chosen)
            exertion = sum(t.get_exertion_units() for t in chosen)
            if time > T or exertion > E:
                continue
            distance = sum(round(t.distance_miles * 1_000_000) for t in chosen)
            ids = tuple(sorted(t.trail_id for t in chosen))
            primary = (-len(chosen), -distance) if objective == "count" else (-distance, -len(chosen))
            candidates.append((*primary, time, exertion, ids))
        expected = min(candidates)[-1]
        assert dp.trail_ids == brute.trail_ids == expected


@pytest.mark.parametrize("objective", ["count", "distance"])
def test_real_park_plan(objective):
    park = ParkDatabase.load().get_park("yell")
    planner = HikingPlanner(park)
    plan = planner.recommend(360, 10, objective=objective)
    assert plan.trail_count > 0
    assert plan.total_time_min <= 360
    assert plan.total_exertion_points <= 10
    assert len({t.trail_group_id for t in plan.trails}) == plan.trail_count
    assert all(t.park_code == "yell" and t.is_eligible() for t in plan.trails)
