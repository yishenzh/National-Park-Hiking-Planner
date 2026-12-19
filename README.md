# National Park Hiking Planner

SI 507 Fall 2026 Capstone Project

An offline command-line application for exploring the U.S. national park catalog, browsing individual hiking activities and recommending feasible combinations of day hikes within time and relative exertion budgets. It compares exact grouped two-resource dynamic programming (DP) with greedy selection and exhaustive search.

## Quick start

Use Python 3.10 or later. From a terminal, clone into a new directory and run:

```bash
git clone https://github.com/yishenzh/National-Park-Hiking-Planner.git
cd National-Park-Hiking-Planner
python3 -m pip install -r requirements.txt
python3 -m pytest -q
python3 main.py
```

If already inside a checkout, skip the clone and cd commands. The student reported **229 passing tests** and successful CLI startup from a fresh clone on December 19, 2026. The committed `data/processed/parks.json` and `data/processed/trails.json` are ready to use. **No API key, network access after checkout and dependency installation, or data download is needed for ordinary use or tests.**

Optional database-loading check:

```bash
python3 -c "from planner import ParkDatabase; db=ParkDatabase.load(); print(len(db.list_parks()), sum(len(p.get_trails()) for p in db.list_parks()))"
```

Expected output: `63 439`.

## Using the planner

```text
=== National Park Hiking Planner ===

1. Explore National Parks
2. Browse Hiking Trails
3. Plan a Hike
0. Exit
```

- **Explore:** list parks, search by name or state abbreviation, and inspect park details and data coverage.
- **Browse:** enter a park code, then list, search, filter or inspect trails. Filters combine with AND; leave an optional filter blank to omit it. Time filtering uses the selected modeled duration, before budget rounding.
- **Plan:** enter a park code, available minutes (0–1440), nonnegative relative exertion points, duration mode, objective and solver. The default DP is exact under the discrete model. Greedy is an approximate heuristic; exhaustive search has a five-second cooperative watchdog.

Example: choose `3`, then enter `yell`, `360`, `10`, `1` (Average), `1` (maximize count), and `1` (DP). The frozen snapshot recommends five activities totaling 7.9 miles, with 360 budgeted minutes and 9 budgeted points. Select Greedy to compare a feasible but lower-mileage result. Results include source links, raw and rounded costs, access warnings and runtime. Use `0` to leave submenus/exit and `back` at action inputs to cancel.

The catalog has 63 administrative codes representing 64 park names; only 23 codes have collected activities (439 total). Missing trail data does not imply that a park has no hiking trails. Closed records can be browsed but not recommended; unknown access is not confirmed open. Relative points are a modeling cost, not a physiological measure. The output selects independent hikes, not an ordered itinerary, and excludes transfer time. Verify current NPS conditions independently.

## Repository layout

```text
main.py                    # CLI entry point
planner/                   # domain classes, data loader, solvers, CLI
scripts/                   # acquisition, parsing, normalization, experiments
tests/                     # pytest unit and integration tests
data/
  raw/                     # NPS HTML/JSON source snapshots and manifest
  processed/               # frozen national parks.json and trails.json
  pilot/                   # archived five-park reference (198 activities)
  benchmarks/inputs.json   # concrete, versioned performance-test input fixture
  reports/                 # generated reports, ignored
SPEC.md                    # contracts, DS&A decision and measured evidence
AI_LOG.md                  # chronological development and decisions
requirements.txt
```

The NPS roster and authenticated parks API provide metadata. Official hiking pages and public NPS listing responses provide activity details. Raw evidence is retained with provenance; normalized records use complete-hike distance, modeled durations, difficulty and snapshot access status. See SPEC.md for field contracts, transformations, assumptions and exceptions.

## Reproduce performance experiments

Run from the repository root:

```bash
python3 -m scripts.benchmark
python3 -m scripts.verify_performance
```

The comparison benchmark runs 24 cases, three algorithms, five repetitions, and a five-second exhaustive-search watchdog. A varies candidate count; B varies resources; C compares both objectives across the five pilot parks. Use `--experiment A`, `B` or `C` to run one experiment. For a quick smoke run only:

```bash
python3 -m scripts.benchmark --repeats 1 --timeout 0.1 --output-dir data/reports/benchmark_smoke
```

The separate latency verification checks 736 cases (23 parks, eight budget pairs, two duration modes, two objectives), three times each. It returns a nonzero exit status if any DP call exceeds one second. In the student's December 19 run, all 2,208 calls met the budget; median 0.255 ms and maximum 209.910 ms. This measured bound applies to the specified workload and tested environment, not every possible machine or dataset.

`data/benchmarks/inputs.json` contains the actual 28 synthetic trail inputs, the original 24 comparison cases, the budget-test grid, repetition counts and SHA-256 fingerprints of the frozen processed files (normalized LF). The real data come from those committed files; formal real-data experiments reject mismatched snapshots. Reproducible inputs are tracked; generated reports are not. Benchmark outputs:

- `data/reports/benchmark/{trials.csv,summary.csv,metadata.json}`
- `data/reports/dp_budget/{trials.csv,summary.json}`

Completed timings exclude loading/printing/validation and include preparation and plan construction. Exhaustive timeouts are separate from completed runtime statistics.

Correctness demonstration (independent subset oracle):

```bash
python3 -m pytest tests/test_optimizer.py::test_dp_matches_exhaustive_and_independent_subset_oracle -v
```

## Optional: rebuild the data

The committed dataset is sufficient for grading. Use these optional workflows only when inspecting or rebuilding the dataset, not as setup for the CLI.

### Offline preprocessing replay

From the repository root, use the committed raw snapshots and frozen park catalog:

```bash
python3 -m scripts.inspect_data
python3 -m scripts.preprocess_data --output-dir data/reports/rebuilt --report-dir data/reports/rebuilt
```

This writes a rebuilt parks/trails database and a processing report under the ignored reports directory without overwriting the frozen dataset. The archived pilot can be reproduced separately using:

```bash
python3 -m scripts.inspect_data --pilot
python3 -m scripts.preprocess_data --pilot
python3 -m pytest tests/test_data_layout.py -q
```

The full pilot replay test compares 198 reconstructed activities against the reference, allowing only the known source-path migration prefix. Historical pilot source references such as `yell/details/...` correspond to `data/raw/hiking/yell/details/...`. Pilot replay writes to `data/pilot/verification/` and does not change the formal national database.

### Initial or refreshed online acquisition

For initial park API acquisition, obtain an NPS API key at https://www.nps.gov/subjects/developer/get-started.htm and set `NPS_API_KEY` in the shell or a local, ignored `.env` file. Never commit it. Use a separate working copy if refreshing data, because changed input fingerprints invalidate the frozen comparison.

```bash
python3 -m scripts.fetch_parks
python3 -m scripts.fetch_hiking --parks yell yose mora zion grsm
python3 -m scripts.fetch_hiking
python3 -m scripts.inspect_data
python3 -m scripts.preprocess_data
```

- `fetch_parks` builds the national park catalog from validated official roster and paginated API metadata. Complete saved park snapshots are reused offline; `--refresh` requests fresh data.
- `fetch_hiking` uses the five reviewed pilot adapters and bounded national discovery; no API key is needed for hiking pages. Existing snapshots are reused unless `--refresh` is given. Non-pilot exploration follows recognized same-park links and relevant official shared hiking pages, deduplicates canonical URLs, and uses depth four, a one-second request delay, and per-park limits of 35 guide, 150 detail and 30 listing attempts (adjustable with `--max-pages`, `--max-details`, `--max-listings`). Dynamic listings use at most 50 results per request and validate pagination. Unknown templates and unsupported queries are reported, not treated as verified hikes.
- For exploratory acquisition, use `--parks acad arch olym --discover-only`. Actual non-pilot candidate pages live in `data/raw/hiking/<park_code>/discovery/` and `candidate_details/`. Inspect `data/reports/hiking_acquisition.json` (or `hiking_acquisition_selected.json`) when a run exits nonzero: partial acquisition, failures and no recognized candidates are distinct from a successful exhaustive crawl.
- `inspect_data` extracts recognized source evidence. `preprocess_data` applies the documented normalization and exclusion rules; the default command writes the national processed database. Keep reports local. The frozen snapshot was accepted after sample review, not claimed to be exhaustive.

## Python API (optional)

```python
from planner import ParkDatabase, HikingPlanner

db = ParkDatabase.load()
planner = HikingPlanner(db.get_park("yell"))
plan = planner.recommend(360, 10, objective="distance", algorithm="dp")
print(plan.trail_ids, plan.total_distance_miles,
      plan.total_time_min, plan.total_exertion_points)
```

Use `duration_mode="pessimistic"` for the conservative duration mode, `algorithm="greedy"` or `algorithm="brute_force"` for alternatives. Catch `TimeoutError` if exhaustive search does not finish. See SPEC.md for the full contract.
