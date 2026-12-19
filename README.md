# National-Park-Hiking-Planner
SI 507 Fall 2026 Final Project

## Setup

Run commands from the repository root using Python 3.10 or later.

```bash
python3 -m pip install -r requirements.txt
```

A virtual environment is optional. For initial national park API acquisition, obtain an API key at https://www.nps.gov/subjects/developer/get-started.htm and set `NPS_API_KEY` in the environment or in a local, ignored `.env` file. Never commit the key. Saved data can be inspected and processed offline. The committed processed database is sufficient for the CLI; a key or data reacquisition is not needed to run it.

## Run the interactive planner

```bash
python3 main.py
```

The main menu offers **Explore National Parks**, **Browse Hiking Trails**, and **Plan a Hike**. Explore can list all park codes, search by name or state abbreviation, or show details and collected-trail counts. Browse takes a park code and lets you list, search, filter or inspect individual activities; filters can be left blank and combine with AND. Time filtering uses the selected modeled duration, before budget rounding. Closed activities can be browsed but not recommended.

Example planning session: select `3`, enter `yell`, `360` minutes, `10` relative exertion points, then `1` (Average), `1` (maximize count), and `1` (DP, also the default). The frozen dataset recommends five activities totaling 7.9 miles, consuming 360 budgeted minutes and 9 budgeted points. Results distinguish modeled from budgeted costs, include source links and runtime, and warn about unknown access. Select greedy or brute force for comparison; a five-second exhaustive watchdog reports a timeout rather than an unfinished exact result.

Use `0` to return from a submenu or exit the main menu, and `back` at action-input prompts to cancel. The catalog includes parks without collected trail records. Data are historical and incomplete; verify current trail conditions independently. No additional dependencies are required for the console itself.

```bash
python3 -m pytest tests/test_cli.py -q
python3 -m pytest -q
```

The student reported all 222 tests passing on December 19 before the seven new performance-harness tests (229 tests now collected). The AI environment passed 228 tests with the full pilot replay deselected because the entire raw snapshot tree was not materialized. Run the expanded full suite from a complete checkout.

## Data organization

```text
data/
  raw/
    parks/                 # national roster and original API pages
    hiking/<park_code>/    # hiking HTML, detail pages and listing responses
    manifest.json          # source URLs and retrieval timestamps relative to raw/
  processed/               # formal national parks.json and trails.json
  reports/                 # generated national coverage and processing reports, ignored
  pilot/                   # frozen 5-park reference database and original API snapshot
    parks.json
    trails.json
    preprocessing_report.json
    parks_raw.json
    manifest.json          # original pilot provenance; hiking paths now under raw/hiking/
    verification/          # generated pilot replay, ignored
    reports/               # generated pilot inspection, ignored
```

The five pilot parks' raw hiking snapshots are moved, not duplicated. The archived pilot JSON and its historical manifest are unchanged: historical source paths such as `yell/details/...` now resolve under `data/raw/hiking/`. National output uses actual raw-relative paths prefixed with `hiking/`. Raw snapshots, the formal processed database, and archived pilot reference files are intended to be committed. All generated files under `data/reports/`, along with pilot replay and inspection outputs, are ignored. The archived `data/pilot/preprocessing_report.json` remains a historical reference outside the generated reports directory.

## Acquisition and processing

```bash
python3 -m scripts.fetch_parks
python3 -m scripts.fetch_hiking --parks yell yose mora zion grsm
python3 -m scripts.inspect_data --pilot
python3 -m scripts.preprocess_data --pilot
python3 -m pytest -q
```

- `fetch_parks` retrieves the official National Parks roster and paginated parks API data, validates coverage and writes `data/processed/parks.json` plus `data/reports/park_coverage.json`. Shared NPS administrative codes are reported. A completed batch is reused offline by default; `--refresh` requests fresh snapshots.
- `fetch_hiking` combines reviewed regional seeds, static detail links and dynamic NPS listing extraction. Existing snapshots are reused unless `--refresh` is given. Without `--parks`, it reads the entire national catalog. The five reviewed pilot adapters are reused; other codes use bounded link discovery. See the nationwide hiking section below.
- `inspect_data` uses the common manifest and source evidence. Without `--pilot` it inspects available hiking snapshots. Its detailed CSV and coverage report are generated locally.
- `preprocess_data` uses the local national catalog and saved hiking sources by default; the national normalization rules and sample review have been accepted, but the dataset is not exhaustive. `--pilot` reads the archived pilot catalog and writes to `data/pilot/verification/`, not the frozen reference or national outputs. A regression test compares the full replay to the frozen 198 activities, allowing only the changed source path prefix.
- `scripts/config.py` centralizes paths; `scripts/download_utils.py` provides atomic file writes and raw snapshot/manifest management.

No automatic refresh, navigation graph or live access checking is implemented. Recommendation and console usage are documented above and below. Nationwide acquisition, offline inspection, and normalization have been accepted and frozen for the course demonstration. Further per-park extraction is outside the current scope unless a material correctness issue is found. See SPEC.md for rules and limitations.

### Existing local files

The old committed paths have been migrated by Git. If an earlier nationwide run produced untracked `data/nationwide/` files locally, keep them as a backup and run the new catalog command to populate the new paths. Do not copy stale manifests over the unified manifest. Do not remove local uncommitted data without checking it first.


### Nationwide hiking candidate acquisition

Start with a small non-pilot selection:

```bash
python3 -m pytest -q
python3 -m scripts.fetch_hiking --parks acad arch olym --discover-only
python3 -m scripts.fetch_hiking --parks acad arch olym
```

Then run the full catalog with `python3 -m scripts.fetch_hiking`. No API key is required for hiking pages. Existing snapshots are reused, and each park is checkpointed in `data/reports/hiking_acquisition.json` (selected runs use `hiking_acquisition_selected.json`). The report lists guide pages, candidate detail links, saved details, failures, and search limits. An exit code of 1 means at least one park had incomplete acquisition, an error, or no recognized candidates; it does not discard successful snapshots. Read the report before repeating a run.

For non-pilot parks, the crawler follows same-park guide/gateway links and hiking-related shared NPS trip ideas/activity pages. It deduplicates canonical URLs, ignores external hosts, follows only bounded safe redirects, uses a one-second request delay, and stops at depth four, 35 guide/gateway attempts, 150 activity detail attempts, and 30 listing attempts per park by default. The three attempt limits can be changed with `--max-pages`, `--max-details`, and `--max-listings`. Dynamic listings support explicit page-ID queries and the observed park-scoped hiking-tag filters (including Place results). Each request uses up to 50 results; pagination checks the reported total and offset, and the listing limit counts actual page attempts. Unfamiliar or unsupported queries are reported independently, so a bad query does not discard another valid one. Navigation index links are restricted to the park root and immediate planning section; obvious safety and permit pages are excluded. Pilot adapters keep their original snapshot paths and do not use these generic limits.

Generic guide/listing snapshots are stored under `data/raw/hiking/<park_code>/discovery/`; unreviewed detail candidates are stored under `candidate_details/`. These files are raw evidence, not validated hikes. The inspector and preprocessor consume recognized national candidate and guide records; unsupported templates and ambiguous activities can be excluded. No guarantee of exhaustive hiking coverage, park identity within shared units, or valid complete activities is made.

## Reproduce the accepted database offline

From the repository root, using the committed raw snapshots:

```bash
python3 -m scripts.fetch_parks
python3 -m scripts.inspect_data
python3 -m scripts.preprocess_data
python3 -m pytest -q
```

Do not use `--refresh` for reproducibility checks. The saved roster and API pages are reused without an API key; the park coverage report is regenerated locally. The national trail database belongs in `data/processed/trails.json`. Keep generated reports local. The student accepted the final normalization review on December 3, 2026, including the remaining twelve direction-unspecified activities under the documented one-way fallback. The final rebuilt dataset totals should be taken from the actual generated output, not from earlier intermediate runs. Unknown access is not confirmed open; check current conditions independently before hiking.


## Application domain layer

The accepted snapshot contains 63 park codes and 439 hiking activities. Use the application package to load it without network access:

```python
from planner import ParkDatabase

db = ParkDatabase.load()
park = db.get_park("yell")
print(park.name, len(park.get_trails()))
print(len(park.get_eligible_trails()))
trail = park.get_eligible_trails()[0]
print(trail.name, trail.get_time_slots("average"))
```

Run `python3 -m pytest -q` from the repository root. The domain layer has been implemented and student-verified on December 6 (131 passing tests; manual loading returned 63 parks, 439 activities, 430 eligible activities, and 56 Yellowstone activities). Relative exertion scoring is implemented and student-verified on December 6 (145 passing tests and ten Acadia activities checked manually). The three optimization algorithms are implemented and student-verified on December 6. The student confirmed all requested tests passed and checked six Yellowstone recommendations; DP and completed exhaustive search matched under both objectives. The December 6 controlled benchmark has been completed (see SPEC.md); the December 18 CLI is implemented and has passed the AI-environment tests described above. The student reported 222 passing tests before the latest performance-harness additions; final clean-checkout verification is pending.

### Relative exertion cost

Use `trail.get_exertion_points()` for the raw weighted mileage and `trail.get_exertion_units()` for integer optimization costs. Each unit is 0.5 points; activity costs are rounded upward individually. Difficulty weights are Easy 1.0, Normal 1.5, Hard 2.0 and Unknown 1.5. This is a relative planning model, not a physiological measurement. See SPEC.md for the contract.

## Recommendation API

```python
from planner import ParkDatabase, HikingPlanner

park = ParkDatabase.load().get_park("yell")
planner = HikingPlanner(park)
for objective in ("count", "distance"):
    plan = planner.recommend(360, 10, objective=objective)
    print(objective, plan.trail_ids, plan.total_distance_miles,
          plan.total_time_min, plan.total_exertion_points)
```

Time is in minutes (0–1440) and exertion in points (nonnegative). The default exact grouped DP supports count and distance, with deterministic five-level ties. Use `algorithm="greedy"` for the heuristic baseline or `algorithm="brute_force"` for small exact reference cases. The exhaustive solver has a cooperative five-second watchdog, adjustable with `timeout_seconds`; catch TimeoutError for unfinished searches. Unknown access is not confirmed open. Results are independent activities, not an ordered itinerary; inter-trailhead travel is not included. Run `python3 -m pytest tests/test_optimizer.py -v` and the full suite to verify.


## Algorithm benchmark

Run the repeatable three-experiment benchmark from the repository root:

```bash
python3 -m pytest tests/test_benchmark.py -v
python3 -m pytest -q
python3 -m scripts.benchmark
```

By default it runs 24 cases, all three algorithms, five repetitions and a five-second exhaustive-search watchdog. Experiment A varies nested synthetic candidate count; B varies time and exertion separately; C compares both objectives across the five pilot parks. To run only one experiment use `--experiment A`, `B`, or `C`. For a quick smoke run use `--repeats 1 --timeout 0.1 --output-dir data/reports/benchmark_smoke`; this is not the formal measurement. Formal results are checkpointed in ignored `data/reports/benchmark/{trials.csv,summary.csv,metadata.json}`. A timeout is reported separately from a completed runtime; an entirely timed-out case has a blank completed-runtime median and no claimed exact solution. The timed scope includes the recommendation call's candidate preparation and plan construction, but not database loading, output or validation. See SPEC.md for the experiment matrix.

### Reproducing the frozen performance inputs and one-second DP budget

The tracked `data/benchmarks/inputs.json` contains the actual 28 synthetic trail inputs (not real NPS activities), all 24 A/B/C comparison cases, the explicit budget-test resource pairs and park codes, the repetition counts, and SHA-256 fingerprints of both processed data files (normalized LF line endings). The actual real-data inputs are the committed `data/processed/*.json` files. Formal experiments reject mismatched snapshots; the A/B synthetic cases use frozen rows instead of relying on the random generator.

```bash
python3 -m pytest tests/test_benchmark.py tests/test_performance.py -q
python3 -m scripts.verify_performance
```

The second command exercises all 23 parks with activities, both objectives, both duration modes, and eight resource-budget pairs: 736 cases repeated three times. Every DP recommendation must complete within one second on the tested machine, otherwise the command exits nonzero. The full timing results and environment metadata are generated under ignored `data/reports/dp_budget/`; input data remain tracked. This is a budget for the stated workload, not a hardware-independent guarantee. See SPEC.md for the measured result and scope.
