"""Check the one-second DP latency budget on the frozen park dataset."""

import argparse
import json
import os
import platform
from pathlib import Path
from statistics import median
from time import perf_counter

from planner import HikingPlanner, ParkDatabase
from scripts.benchmark import (Case, INPUTS_PATH, case_fields, load_inputs,
                               rank, sha256_lf, verify_plan, verify_snapshot,
                               write_csv)
from scripts.config import REPORTS_DIR


def make_cases(db, inputs):
    """Expand the explicit fixed grid; each case selects exactly one park."""
    budget = inputs["dp_budget"]
    for code in inputs["dataset_scope"]["park_codes_with_activities"]:
        for resource in budget["resource_budgets"]:
            minutes = resource["time_budget_min"]
            points = resource["exertion_budget_points"]
            for mode in budget["duration_modes"]:
                for objective in budget["objectives"]:
                    name = f"{code}_{minutes}min_{points}pt_{mode}_{objective}"
                    yield Case("DP_budget", name, db.get_park(code),
                               minutes, points, objective, mode)


def measure_case(case, repeats, limit_seconds, clock=perf_counter):
    """Time recommendation only; check feasibility and repeatability afterwards."""
    fields = case_fields(case)
    planner = HikingPlanner(case.park)
    reference = None
    trials = []
    for trial in range(1, repeats + 1):
        start = clock()
        plan = planner.recommend(case.time_budget, case.exertion_budget,
                                 case.duration_mode, case.objective, "dp")
        elapsed_seconds = clock() - start
        verify_plan(plan, case)
        key = rank(plan, case.objective)
        if reference is not None and key != reference:
            raise AssertionError(f"Nondeterministic DP result: {case.name}")
        reference = key
        trials.append(dict(fields, trial=trial, algorithm="dp",
                           elapsed_ms=elapsed_seconds * 1000,
                           within_budget=elapsed_seconds <= limit_seconds,
                           trail_count=plan.trail_count,
                           distance_miles=plan.total_distance_miles,
                           time_min=plan.total_time_min,
                           exertion_points=plan.total_exertion_points,
                           trail_ids=json.dumps(plan.trail_ids)))
    return trials


def summarize(trials, cases, repeats, limit_seconds):
    """A passing run requires every expected trial and no over-budget trial."""
    if len(trials) != cases * repeats or not trials:
        raise ValueError("Incomplete performance run")
    worst = max(trials, key=lambda r: r["elapsed_ms"])
    violations = sum(not r["within_budget"] for r in trials)
    return dict(cases=cases, trials=len(trials), repeats=repeats,
                limit_seconds=limit_seconds, violations=violations,
                passed=violations == 0,
                median_ms=median(r["elapsed_ms"] for r in trials),
                max_ms=worst["elapsed_ms"], worst_trial=worst)


def cpu_description():
    """Record a best-effort CPU label without requiring extra packages."""
    label = platform.processor()
    if label:
        return label
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.machine()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path,
                        default=REPORTS_DIR / "dp_budget")
    args = parser.parse_args(argv)
    inputs = load_inputs()
    db = ParkDatabase.load()
    verify_snapshot(db, inputs)
    settings = inputs["dp_budget"]
    repeats, limit = settings["repeats"], settings["limit_seconds"]
    cases = list(make_cases(db, inputs))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    last_park = None
    for case in cases:
        if last_park != case.park.park_code:
            print(f"Checking {case.park.name}...", flush=True)
            last_park = case.park.park_code
        rows.extend(measure_case(case, repeats, limit))
    result = summarize(rows, len(cases), repeats, limit)
    result.update(python=platform.python_version(), platform=platform.platform(),
                  cpu=cpu_description(), logical_cpus=os.cpu_count(),
                  input_sha256_lf=sha256_lf(INPUTS_PATH),
                  dataset_sha256_lf=inputs["dataset_sha256_lf"],
                  timed_scope="HikingPlanner.recommend only; includes candidate preparation and plan construction")
    write_csv(args.output_dir / "trials.csv", rows)
    (args.output_dir / "summary.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8")
    status = "PASS" if result["passed"] else "FAIL"
    print(f"{status}: {result['cases']} cases, {result['trials']} trials; "
          f"{result['violations']} exceeded {limit:g} s.")
    print(f"Median: {result['median_ms']:.3f} ms; "
          f"maximum: {result['max_ms']:.3f} ms "
          f"({result['worst_trial']['case']})")
    print(f"Results: {args.output_dir}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
