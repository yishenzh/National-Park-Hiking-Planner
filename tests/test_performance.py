"""Functional checks for the performance contract, not wall-clock assertions."""

import json

import pytest

from planner import ParkDatabase
from scripts import benchmark, verify_performance as performance


def test_frozen_comparison_inputs_match_original_generator():
    inputs = benchmark.load_inputs()
    frozen = benchmark._synthetic_park(inputs["comparison"]["synthetic_trails"])
    assert frozen.get_trails() == benchmark.synthetic_park(28).get_trails()
    cases = list(benchmark.make_cases(ParkDatabase.load()))
    assert len(cases) == 24
    for case in cases:
        if case.park.park_code == "synthetic":
            assert case.park.get_trails() == frozen.get_trails()[:len(case.park.get_trails())]


def test_frozen_dataset_fingerprint_and_budget_grid():
    db = ParkDatabase.load()
    inputs = benchmark.load_inputs()
    benchmark.verify_snapshot(db, inputs)
    assert inputs["dp_budget"]["limit_seconds"] == 1.0
    assert inputs["dp_budget"]["repeats"] == 3
    cases = list(performance.make_cases(db, inputs))
    assert len(cases) == 736
    assert len({c.name for c in cases}) == 736
    assert {c.park.park_code for c in cases} == {p.park_code for p in db.list_parks() if p.get_trails()}
    assert {(c.duration_mode, c.objective) for c in cases} == {
        ("average", "count"), ("average", "distance"),
        ("pessimistic", "count"), ("pessimistic", "distance")}
    assert {(c.time_budget, c.exertion_budget) for c in cases} == {
        (120, 4), (360, 4), (360, 10), (360, 20),
        (720, 10), (720, 32), (1440, 32), (1440, 100)}


def test_changed_snapshot_is_rejected(monkeypatch):
    db = ParkDatabase.load()
    inputs = benchmark.load_inputs()
    monkeypatch.setattr(benchmark, "sha256_lf", lambda _: "wrong")
    with pytest.raises(ValueError, match="dataset has changed"):
        benchmark.verify_snapshot(db, inputs)


def test_budget_boundary_and_violation():
    case = benchmark.Case("DP_budget", "tiny", benchmark.synthetic_park(3), 360, 10)
    ticks = iter((0, 1, 1, 2.125))
    rows = performance.measure_case(case, 2, 1, clock=lambda: next(ticks))
    assert [r["within_budget"] for r in rows] == [True, False]
    assert rows[0]["trail_ids"] == rows[1]["trail_ids"]
    summary = performance.summarize(rows, 1, 2, 1)
    assert not summary["passed"]
    assert summary["max_ms"] == 1125
    assert summary["violations"] == 1


def test_incomplete_run_rejected():
    with pytest.raises(ValueError, match="Incomplete"):
        performance.summarize([], 1, 3, 1)


@pytest.mark.parametrize("passed", [True, False])
def test_budget_command_keeps_evidence_and_exit_status(tmp_path, monkeypatch, passed):
    case = benchmark.Case("DP_budget", "tiny", benchmark.synthetic_park(3), 360, 10)
    monkeypatch.setattr(performance, "make_cases", lambda *args: [case])
    original = performance.measure_case
    def measured(case, repeats, limit):
        times = iter([0, 0.05, 0, 0.05, 0, 0.05 if passed else 1.25])
        return original(case, repeats, limit, clock=lambda: next(times))
    monkeypatch.setattr(performance, "measure_case", measured)
    assert performance.main(["--output-dir", str(tmp_path)]) == (0 if passed else 1)
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["passed"] == passed
    assert summary["trials"] == 3
    assert summary["input_sha256_lf"]
    assert (tmp_path / "trials.csv").is_file()
