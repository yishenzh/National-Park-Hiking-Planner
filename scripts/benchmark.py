"""Repeatable optimizer comparison. Run from root: python3 -m scripts.benchmark."""

import argparse
import csv
import hashlib
import json
import math
import platform
import random
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from time import perf_counter

from planner import HikingPlanner, NationalPark, ParkDatabase, Trail
from scripts.config import DATA_DIR, PROCESSED_DIR, REPORTS_DIR


ALGORITHMS = ("dp", "greedy", "brute_force")
SEED = 507
PARK_CODES = ("yell", "yose", "mora", "zion", "grsm")
INPUTS_PATH = DATA_DIR / "benchmarks" / "inputs.json"


@dataclass(frozen=True)
class Case:
    experiment: str
    name: str
    park: NationalPark
    time_budget: int
    exertion_budget: float
    objective: str = "count"
    duration_mode: str = "average"


def load_inputs():
    """Read the versioned, concrete input fixture for formal experiments."""
    inputs = json.loads(INPUTS_PATH.read_text(encoding="utf-8"))
    if inputs["schema_version"] != 1:
        raise ValueError("Unsupported benchmark input schema")
    return inputs


def sha256_lf(path):
    """Fingerprint exact UTF-8 input bytes, normalizing checkout CRLF to LF."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify_snapshot(db, inputs):
    """Reject accidental use of a different dataset in a formal experiment."""
    for name, expected in inputs["dataset_sha256_lf"].items():
        if sha256_lf(PROCESSED_DIR / name) != expected:
            raise ValueError(f"Frozen benchmark dataset has changed: {name}")
    scope = inputs["dataset_scope"]
    parks = db.list_parks()
    if (len(parks) != scope["park_codes"]
            or sum(len(p.get_trails()) for p in parks) != scope["activities"]
            or sorted(p.park_code for p in parks if p.get_trails())
            != scope["park_codes_with_activities"]):
        raise ValueError("Loaded benchmark dataset does not match frozen scope")


def _synthetic_park(rows):
    park = NationalPark("synthetic", "Synthetic benchmark park", "", "",
                        "synthetic:benchmark")
    for row in rows:
        trail_id = row["trail_id"]
        park.add_trail(Trail(
            trail_id, trail_id, park.park_code, trail_id, None,
            row["distance_miles"], "loop", row["difficulty"],
            row["duration_average_min"], row["duration_pessimistic_min"],
            "estimated", None, None, None, None, "unknown", None, None,
            ("synthetic:benchmark",), ({"file": "synthetic:benchmark"},), ()))
    return park


def synthetic_park(size, seed=SEED):
    """Generate small deterministic test inputs (formal runs use frozen rows)."""
    rng = random.Random(seed)
    rows = []
    for i in range(size):
        distance = rng.randint(2, 8) / 4
        minutes = rng.choice((30, 60))
        difficulty = rng.choice(("easy", "normal", "hard", "unknown"))
        rows.append(dict(trail_id=f"s{i:03d}", distance_miles=distance,
                         duration_average_min=minutes,
                         duration_pessimistic_min=minutes * 2,
                         difficulty=difficulty))
    return _synthetic_park(rows)


def make_cases(db, experiment="all"):
    """Reconstruct the original 24 comparison cases from frozen inputs."""
    comparison = load_inputs()["comparison"]
    for row in comparison["cases"]:
        if experiment not in ("all", row["experiment"]):
            continue
        if row["park_code"] == "synthetic":
            size = row["synthetic_prefix_size"]
            park = _synthetic_park(comparison["synthetic_trails"][:size])
        else:
            park = db.get_park(row["park_code"])
        yield Case(row["experiment"], row["name"], park,
                   row["time_budget_min"], row["exertion_budget_points"],
                   row["objective"], row["duration_mode"])


def rank(plan, objective):
    distance = round(plan.total_distance_miles * 1_000_000)
    primary = (-plan.trail_count, -distance) if objective == "count" else (-distance, -plan.trail_count)
    return (*primary, plan.total_time_slots, plan.total_exertion_units, plan.trail_ids)


def verify_plan(plan, case):
    if (plan.park_code != case.park.park_code
            or any(case.park.get_trail(t.trail_id) is not t for t in plan.trails)
            or any(not t.is_eligible() for t in plan.trails)
            or len({t.trail_group_id for t in plan.trails}) != plan.trail_count
            or plan.total_time_min > case.time_budget
            or plan.total_exertion_points > case.exertion_budget):
        raise AssertionError(f"Infeasible result: {case.name}/{plan.algorithm}")


def case_fields(case):
    eligible = case.park.get_eligible_trails()
    fitting = [t for t in eligible if
               t.get_time_slots(case.duration_mode) * 30 <= case.time_budget
               and t.get_exertion_units() / 2 <= case.exertion_budget]
    return dict(experiment=case.experiment, case=case.name,
                park_code=case.park.park_code, objective=case.objective,
                duration_mode=case.duration_mode,
                total_activities=len(case.park.get_trails()),
                eligible_activities=len(eligible), fitting_activities=len(fitting),
                fitting_groups=len({t.trail_group_id for t in fitting}),
                time_budget_min=case.time_budget,
                exertion_budget_points=case.exertion_budget,
                time_capacity=case.time_budget // 30,
                exertion_capacity=math.floor(case.exertion_budget * 2))


def run_case(case, repeats=5, timeout_seconds=5.0):
    """Time recommend() only; compare every finished result outside timing."""
    if (isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 1
            or not math.isfinite(timeout_seconds) or timeout_seconds <= 0):
        raise ValueError("Repeats and timeout must be positive")
    common = case_fields(case)
    planner = HikingPlanner(case.park)
    rows = []
    reference = {}
    for trial in range(1, repeats + 1):
        # Rotate order deterministically to reduce consistent first-run bias.
        offset = (trial - 1) % len(ALGORITHMS)
        for algorithm in ALGORITHMS[offset:] + ALGORITHMS[:offset]:
            start = perf_counter()
            try:
                plan = planner.recommend(case.time_budget, case.exertion_budget,
                                         case.duration_mode, case.objective,
                                         algorithm, timeout_seconds=timeout_seconds)
            except TimeoutError:
                elapsed = (perf_counter() - start) * 1000
                if algorithm != "brute_force":
                    raise
                rows.append(dict(common, algorithm=algorithm, trial=trial,
                                 status="timeout", elapsed_ms=elapsed,
                                 trail_count=None, distance_miles=None, time_min=None,
                                 exertion_points=None, trail_ids=None))
                continue
            elapsed = (perf_counter() - start) * 1000
            verify_plan(plan, case)
            key = rank(plan, case.objective)
            if algorithm in reference and reference[algorithm] != key:
                raise AssertionError(f"Nondeterministic result: {case.name}/{algorithm}")
            reference[algorithm] = key
            rows.append(dict(common, algorithm=algorithm, trial=trial,
                             status="ok", elapsed_ms=elapsed,
                             trail_count=plan.trail_count,
                             distance_miles=plan.total_distance_miles,
                             time_min=plan.total_time_min,
                             exertion_points=plan.total_exertion_points,
                             trail_ids=json.dumps(plan.trail_ids)))
    if "brute_force" in reference and reference["dp"] != reference["brute_force"]:
        raise AssertionError(f"Exact solver mismatch: {case.name}")
    if reference["greedy"] < reference["dp"]:
        raise AssertionError(f"Greedy beat exact solver: {case.name}")

    summaries = []
    dp = next(r for r in rows if r["algorithm"] == "dp")
    for algorithm in ALGORITHMS:
        trials = [r for r in rows if r["algorithm"] == algorithm]
        completed = [r for r in trials if r["status"] == "ok"]
        first = completed[0] if completed else None
        summaries.append(dict(common, algorithm=algorithm,
            repeats=repeats, completed=len(completed),
            timeouts=repeats - len(completed),
            # Report separately; incomplete trials are not completed runtimes.
            median_completed_ms=median(r["elapsed_ms"] for r in completed) if completed else None,
            median_timeout_elapsed_ms=median(r["elapsed_ms"] for r in trials
                                             if r["status"] == "timeout")
            if len(completed) < repeats else None,
            trail_count=first["trail_count"] if first else None,
            distance_miles=first["distance_miles"] if first else None,
            time_min=first["time_min"] if first else None,
            exertion_points=first["exertion_points"] if first else None,
            trail_ids=first["trail_ids"] if first else None,
            matches_dp=reference[algorithm] == reference["dp"] if first else None,
            count_gap=dp["trail_count"] - first["trail_count"] if first else None,
            distance_gap_miles=round(dp["distance_miles"] - first["distance_miles"], 6)
            if first else None))
    return rows, summaries


def write_csv(path, rows):
    if not rows:
        raise ValueError("Cannot write empty benchmark")
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    inputs = load_inputs()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", choices=("all", "A", "B", "C"), default="all")
    parser.add_argument("--repeats", type=int, default=inputs["comparison"]["repeats"])
    parser.add_argument("--timeout", type=float, default=inputs["comparison"]["timeout_seconds"])
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR / "benchmark")
    args = parser.parse_args(argv)
    if args.repeats < 1 or not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--repeats and --timeout must be positive")

    db = ParkDatabase.load() if args.experiment in ("all", "C") else None
    if db is not None:
        verify_snapshot(db, inputs)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    raw, summary = [], []
    metadata = dict(seed=SEED, repeats=args.repeats, timeout_seconds=args.timeout,
                    experiment=args.experiment, input_sha256_lf=sha256_lf(INPUTS_PATH),
                    python=platform.python_version(),
                    platform=platform.platform(),
                    timed_scope="HikingPlanner.recommend including candidate preparation and plan construction")
    if db is not None:
        metadata["dataset_sha256"] = {
            name: hashlib.sha256((PROCESSED_DIR / name).read_bytes()).hexdigest()
            for name in ("parks.json", "trails.json")}
    (args.output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    for case in make_cases(db, args.experiment):
        rows, results = run_case(case, args.repeats, args.timeout)
        raw.extend(rows)
        summary.extend(results)
        # Checkpoint each completed case, outside the measured region.
        write_csv(args.output_dir / "trials.csv", raw)
        write_csv(args.output_dir / "summary.csv", summary)
        print(f"{case.experiment} {case.name} ({results[0]['fitting_activities']} fitting):",
              flush=True)
        for result in results:
            med = result["median_completed_ms"]
            timing = f"{med:.3f} ms" if med is not None else "no completed run"
            print(f"  {result['algorithm']:12} {timing:>17}  "
                  f"completed {result['completed']}/{args.repeats}  "
                  f"timeouts {result['timeouts']}  matches DP: {result['matches_dp']}",
                  flush=True)
    print(f"Results: {args.output_dir}")


if __name__ == "__main__":
    main()
