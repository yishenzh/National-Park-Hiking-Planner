"""Fast benchmark harness tests; never run the full timed experiment in pytest."""

import csv
import json

import pytest

from scripts import benchmark
from planner import HikingPlanner, ParkDatabase


def test_synthetic_prefix():
    small = benchmark.synthetic_park(8).get_trails()
    large = benchmark.synthetic_park(28).get_trails()
    assert small == large[:8]
    assert len({t.trail_group_id for t in large}) == 28


def test_case_design():
    cases = list(benchmark.make_cases(ParkDatabase.load()))
    assert len(cases) == 24
    assert [len(c.park.get_trails()) for c in cases if c.experiment == "A"] == [8, 12, 16, 20, 24, 28]
    assert len([c for c in cases if c.experiment == "B"]) == 8
    assert len([c for c in cases if c.experiment == "C"]) == 10


def test_completed_comparison():
    case = benchmark.Case("A", "small", benchmark.synthetic_park(5), 240, 10)
    rows, summaries = benchmark.run_case(case, repeats=2)
    assert len(rows) == 6
    assert len(summaries) == 3
    assert all(s["completed"] == 2 and s["timeouts"] == 0 for s in summaries)
    assert summaries[0]["matches_dp"] and summaries[2]["matches_dp"]
    assert all(r["elapsed_ms"] >= 0 for r in rows)
    assert all(r["fitting_activities"] <= 5 for r in rows)


def test_watchdog_reporting(monkeypatch):
    def timeout(*args):
        raise TimeoutError("test watchdog")
    monkeypatch.setattr(HikingPlanner, "_brute_force", staticmethod(timeout))
    case = benchmark.Case("A", "small", benchmark.synthetic_park(3), 240, 10)
    rows, summaries = benchmark.run_case(case, repeats=2)
    brute = summaries[2]
    assert brute["completed"] == 0 and brute["timeouts"] == 2
    assert brute["median_completed_ms"] is None
    assert brute["median_timeout_elapsed_ms"] is not None
    assert brute["matches_dp"] is None
    assert all(r["trail_ids"] is None for r in rows if r["status"] == "timeout")


def test_exact_disagreement_rejected(monkeypatch):
    original = HikingPlanner._brute_force
    def wrong(groups, T, E, objective, timeout_seconds):
        return original((), T, E, objective, timeout_seconds)
    monkeypatch.setattr(HikingPlanner, "_brute_force", staticmethod(wrong))
    case = benchmark.Case("A", "small", benchmark.synthetic_park(3), 240, 10)
    with pytest.raises(AssertionError, match="Exact solver mismatch"):
        benchmark.run_case(case, repeats=1)


def test_csv_and_main(tmp_path, monkeypatch):
    case = benchmark.Case("A", "small", benchmark.synthetic_park(3), 240, 10)
    monkeypatch.setattr(benchmark, "make_cases", lambda *args: iter([case]))
    benchmark.main(["--experiment", "A", "--repeats", "1", "--output-dir", str(tmp_path)])
    with (tmp_path / "summary.csv").open(newline="") as stream:
        summary = list(csv.DictReader(stream))
    assert len(summary) == 3
    assert summary[2]["matches_dp"] == "True"
    assert len(json.loads(summary[0]["trail_ids"])) > 0
    assert (tmp_path / "trials.csv").is_file()
    assert json.loads((tmp_path / "metadata.json").read_text())["seed"] == 507


@pytest.mark.parametrize("args", [
    ["--repeats", "0"], ["--timeout", "0"], ["--timeout", "nan"],
])
def test_invalid_cli_arguments(args):
    with pytest.raises(SystemExit) as exc:
        benchmark.main(args)
    assert exc.value.code == 2
