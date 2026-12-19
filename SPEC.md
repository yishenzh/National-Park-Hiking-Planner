# National Park Hiking Trail Planner — System Specification

**Course:** SI 507, Fall 2026  
**Last updated:** 2026-12-19  
**Status:** Data pipeline, recommendation engine and CLI implemented. Student reported all 222 tests passing on December 19 before the performance-verification additions. Both comparison and DP latency-budget experiments have been run; the new budget passed in the AI environment. A final student full-suite run, clean-checkout replay and local latency-budget confirmation remain pending.

## 1. Purpose and scope

The system recommends combinations of independent day hikes in one national park under time and relative exertion budgets. It is not a navigation or real-time safety service.

| Input | Contract |
|---|---|
| Park | One supported NPS administrative code |
| Time | Finite number of minutes, 0–1440 inclusive |
| Exertion | Finite nonnegative relative points |
| Duration mode | `average` or `pessimistic` |
| Objective | `count` or `distance` |

The result is a feasible selection of complete hiking activities, with count, mileage, modeled and budgeted time and exertion, and source information. The order of activities is deterministic, not a travel itinerary. A valid result may be empty.

The frozen national catalog contains 63 administrative codes representing 64 named national parks, including territories. Of those codes, 23 have accepted activities. The 439 activities have 242 official and 197 estimated durations; access status is unknown for 430 and closed for 9. Parks without data remain in the catalog. Sequoia and Kings Canyon share `seki`; separate assignment of activities to those named parks is not supported. The archived five-park pilot contains 198 activities and serves as a regression reference. The project does not claim exhaustive trail coverage.

## 2. Data contract

### 2.1 Sources and pipeline

All production records come from official National Park Service (NPS) sources.

| Source | Fields used and assumptions |
|---|---|
| [NPS parks API](https://www.nps.gov/subjects/developer/api-documentation.htm) and [National Park System roster](https://www.nps.gov/aboutus/national-park-system.htm) | Authenticated paginated JSON plus roster HTML; code, name, states, description, URL. Match the official National Parks designation by code; verify counts, pagination and membership. Missing official codes are errors. |
| NPS day-hiking, regional and activity-detail pages | HTML tables, headings, labels, accordions and narrative; activity name, distance, route shape, difficulty, duration, ascent, region, trailhead, description and access evidence. Layout and completeness vary. |
| NPS public search listings | JSON from recognized page-ID or park-scoped hiking-tag Solr queries embedded in official pages; activity links and metadata, with pagination and count checks. These are separate from the documented parks API. |

The acquisition scripts save original HTML and JSON under `data/raw/`, with source URLs and retrieval timestamps in `data/raw/manifest.json`. Unknown historical timestamps remain unknown. The bounded crawler uses official links, reviewed pilot adapters and generic candidate discovery; its limits and supported templates are documented in README. Inspection extracts explicit, candidate or missing evidence. Preprocessing normalizes usable records and reports exclusions. No new network requests are needed to load or use the committed database. Initial API acquisition requires a local key, never committed.

`data/processed/parks.json` and `trails.json` are the formal JSON arrays; `data/pilot/` preserves the reference database. Generated inspection, coverage, exclusion and benchmark reports under `data/reports/` are ignored. See README for acquisition and offline replay instructions.

### 2.2 Normalization rules

- **Activity and identity:** Each record is a complete independently selectable hike (a loop or an out-and-back to a destination, not necessarily the entire physical trail). IDs are unique, group IDs nonempty and park references valid. Known variants share a group ID.
- **Distance:** Use finite positive complete miles. Prefer explicit imperial distance over conflicting metric equivalents; convert other recognized units. Double one-way distances for a modeled same-distance return. For national records also double direction-unspecified mileage unless explicit evidence rules out the return; record the assumption. Never double an already complete loop or round trip. Check explicit route shape, matching mileage and complete-route qualifiers in descriptions and bounded accessibility length labels; circuit counts as loop. Repeated equivalent labels are not conflicts. Exclude ambiguous ranges, unrelated directions, partial segments, explicit whole-network mileage, explicitly multi-day hikes and generic headings that do not identify a hike. Hike-specific candidate mileage is usable only when unambiguous. The reviewed pilot retains its source-specific exceptions.
- **Shape and difficulty:** Route type is `out_and_back`, `loop` or `unknown` (complete distance established but shape uncertain). Normalize Moderate to `normal`, recognized Strenuous/Difficult/Hard to `hard`, and recognized mixed ratings to the higher category. Unknown remains distinct for display and uses Normal parameters for modeled costs.
- **Time and elevation:** Prefer applicable explicit official time values or ranges, otherwise estimate as in Section 3. Double explicitly one-way time only with the corresponding one-way distance conversion; unscoped time that cannot establish complete duration is estimated. Keep usable labeled ascent in feet, not unrelated segment ascent or net elevation change; otherwise null.
- **Duplicates:** Merge reviewed duplicates, preserve provenance and fill missing fields where possible. Prefer structured distance evidence; conflicting merged distances use stable first-valid selection with a processing note. With matching distance, applicable official duration may replace estimated time. National same-name records with matching distance and compatible shape and trailhead merge; conflicting alternatives remain separate within the same group. These are heuristics, not proof of geographic overlap.
- **Access:** Snapshot evidence determines `open`, `closed` or `unknown`. Only explicit opening evidence warrants Open; recognized closure evidence warrants Closed. Preserve restriction notes. Closed records stay in the database but cannot be recommended; Unknown may be recommended with a warning. Permit and seasonal restrictions are not independently evaluated.
- **Missing fields:** Optional text and elevation may be null; park descriptions may be empty. Do not promote incidental trailhead text or invent missing mileage. Reject records without usable complete distance; retain reasons and source evidence.

### 2.3 Park schema

| Field | Type | Contract |
|---|---|---|
| `park_code` | string | Unique configured NPS park code |
| `name` | string | Official full park name |
| `states` | string | Source state abbreviations, comma-separated if multiple |
| `description` | string | Source description; may be empty |
| `source_url` | string | Official park URL |

### 2.4 Activity schema

The standardized arrays are sorted by trail ID.

| Field | Type | Contract |
|---|---|---|
| `trail_id` | string | Unique activity identifier |
| `trail_group_id` | string | Nonempty mutual-exclusion group identifier |
| `park_code` | string | References a supported park |
| `name` | string | Activity name, with variant suffix where applicable |
| `region` | string or null | Source region when available |
| `distance_miles` | number | Finite, positive complete-activity distance |
| `trail_type` | string | `out_and_back`, `loop`, `unknown` |
| `difficulty` | string | `easy`, `normal`, `hard`, `unknown` |
| `duration_average_min` | number | Finite, positive Average duration in minutes |
| `duration_pessimistic_min` | number | Finite, positive Pessimistic duration, not less than Average |
| `duration_source` | string | `official` or `estimated` |
| `duration_source_min` | number or null | Lower applicable official time bound, in minutes; null for estimated |
| `duration_source_max` | number or null | Upper applicable official time bound, in minutes; null for estimated |
| `elevation_gain_ft` | number or null | Usable ascent evidence in feet |
| `trailhead` | string or null | Source starting location or access description |
| `access_status` | string | `open`, `closed`, `unknown` |
| `access_notes` | string or null | Recognized source restrictions; not live status |
| `description` | string or null | Source descriptive evidence |
| `source_urls` | array of strings | Nonempty list of contributing source URLs |
| `source_records` | array of objects | Raw file references, evidence and retrieval timestamp where available |
| `processing_notes` | array of strings | Conversion, exception, and conflict notes when applicable |

An activity-detail or regional source record contains `file`, `name`, `distance_evidence`, `duration_evidence`, `difficulty_evidence`, `elevation_evidence`, and `retrieved_at`. Listing-source records may contain only `file` and `retrieved_at`. Evidence strings may be empty. Time bounds are expressed for the complete activity, including conversion of explicitly scoped one-way time when applicable. Numeric distance and planning duration outputs are rounded to six decimal places by the preprocessor, not to half-hour slots.

The preprocessor validates park identity, unique activity identity, nonempty group IDs, enum membership, positive finite distance and planning durations, ordering of durations, and nonempty names and source URLs. The domain loader also rejects malformed records and invalid references.

## 3. Planning cost model

### 3.1 Duration

For an applicable official duration range [L, U] in minutes, Average = (L + U)/2 and Pessimistic = U. A single official duration has L = U. When applicable complete time is unavailable, estimate each mode separately as 60 × complete distance (miles) / speed (mph).

| Difficulty | Average mph | Pessimistic mph | Exertion weight |
|---|---:|---:|---:|
| Easy | 3.0 | 2.0 | 1.0 |
| Normal | 2.5 | 1.5 | 1.5 |
| Hard | 2.0 | 1.0 | 2.0 |
| Unknown | 2.5 | 1.5 | 1.5 |

### 3.2 Exertion and discrete budgets

Raw exertion points = complete distance × difficulty weight. It is a relative additive planning cost, not physiological energy expenditure. Elevation is not a separate term because ascent evidence is incomplete. The cost is independent of duration mode.

For each activity i, define t_i = ceil(duration_minutes / 30) and e_i = ceil(raw_points / 0.5). Round each cost upward individually. User capacities are T = floor(time_budget_min / 30) and E = floor(exertion_budget_points / 0.5). There are at most 48 time slots per day. This conservative discretization can reject combinations feasible under unrounded costs. Exertion calculation uses decimal arithmetic before rounding; integer units are authoritative. The JSON retains source-scale distances and durations, not discrete costs.

Example: a 2.5-mile Normal hike consumes 3.75 raw points, or 8 units (4 budgeted points). A 115.2-minute hike consumes 4 slots (120 budgeted minutes).

## 4. Domain design and optimization contract

### 4.1 Object relationships

| Class | Responsibilities and invariants |
|---|---|
| `Trail` | Immutable validated activity and provenance. Computes duration, time slots, exertion points/units, and access eligibility. |
| `NationalPark` | Park metadata and a dictionary of Trail objects keyed by trail ID. Enforces ownership and uniqueness; lists, filters and groups activities. |
| `ParkDatabase` | Loads both JSON arrays and indexes parks and activities by ID. Rejects duplicate IDs, malformed records and dangling park references; retains empty parks. Loaded membership is sealed to prevent index divergence. |
| `HikingPlanner` | Selects feasible activities from one park using a specified solver and objective. |
| `HikingPlan` | Immutable result exposing chosen trails, budgets, rounded/raw costs, count, distance and unknown-access records. |

With P parks, N activities and B total input/provenance size, loading takes expected O(P+N+B) time and storage. Dictionary lookup is expected O(1); park-name substring search/listing is O(P) ignoring string comparison cost; listing, filtering and grouping n activities is O(n). Unknown IDs raise KeyError. Invalid input is rejected rather than silently skipped.

### 4.2 Feasibility and ranking

For each selected activity let x_i = 1, otherwise 0. Require sum(t_i x_i) ≤ T, sum(e_i x_i) ≤ E, and sum(x_i) ≤ 1 within each trail group. Exclude closed activities and candidates that individually exceed either budget. Empty parks and zero or insufficient budgets yield empty plans.

Compare feasible selections lexicographically, in the following order:

| Priority | Count objective | Distance objective |
|---|---|---|
| 1 | Maximum activity count | Maximum complete mileage |
| 2 | Maximum complete mileage | Maximum activity count |
| 3 | Minimum rounded time cost | Minimum rounded time cost |
| 4 | Minimum rounded exertion cost | Minimum rounded exertion cost |
| 5 | Smallest sorted trail-ID tuple | Smallest sorted trail-ID tuple |

No weighted sum is used. Compare mileage in integer millionths of a mile (the six-decimal data contract); finer precision is rejected. Results are independent of input order.

`HikingPlanner(park).recommend(time_budget_min, exertion_budget_points, duration_mode="average", objective="count", algorithm="dp", timeout_seconds=5.0)` returns a HikingPlan. The default DP is exact; `greedy` is approximate, and `brute_force` is exact only when it completes. Invalid modes, budgets and nonpositive/nonfinite exhaustive timeouts raise ValueError. Exhaustive timeout raises TimeoutError. No travel between trailheads is included.

## 5. DS&A decision and complexity

Grouped two-resource knapsack is appropriate because the task selects independent activities rather than traversing connected trail segments. Ordinary independent 0-1 selection would not enforce mutually exclusive variants. All three implemented solvers use the same feasibility and ranking contract.

### 5.1 Grouped dynamic programming

Use dictionaries keyed by exact used time and exertion (t,e), holding an immutable state with integer distance, costs and sorted IDs. Initially only (0,0) is reachable. For each group copy the previous layer (skip); for each previous state and each fitting activity in the current group, create a candidate at its new used costs and retain the best rank at that key. All transitions read the previous layer only, enforcing mutual exclusion. Finally choose the best state over all reachable costs. At fixed costs, both value objectives are additive, and a tied count implies equal ID tuple length; adding the same distinct future IDs preserves lexicographic order. Thus keeping the best prefix for a cost pair preserves an optimal full solution.

Let N be the number of eligible input activities, G the number of retained groups, T and E the integer capacities, R = (T+1)(E+1), and K = min(G,T), since every selected activity uses at least one slot. Each layer has at most R reachable states. Excluding preprocessing and assuming bounded-size integer/string operations, the transition count is O(NR). Storing sorted ID tuples and comparing/copying them costs up to O(K+1) per transition, so the implemented solver takes O(NR(K+1)) expected time and O(R(K+1)+N) auxiliary space. Group and item sorting adds O(N log(N+1)); actual sparse layers can be much smaller than R. The two rolling dictionary layers retain full selected-ID tuples for reconstruction, rather than storing a full 3D table.

### 5.2 Greedy baseline

Rank individual activities by primary value divided by normalized combined resource cost (time/T + exertion/E), using exact rational densities and the same single-item tie priorities. Scan once, taking a fitting item only if its group is unused. Empty or zero-capacity cases return an empty result before density division. Sorting is O(N log(N+1)), scanning and selected-ID tuple insertion add O(N+K²); auxiliary space is O(N+K). Greedy satisfies feasibility but cannot guarantee global lexicographic optimality.

Counterexample for Distance: with 60 minutes and 4 points, all Easy activities have 30-minute time costs; A is 3 miles and B and C are 2 miles each. Greedy selects A, leaving insufficient exertion budget for B or C, while DP selects B+C (4 miles).

### 5.3 Exhaustive reference and watchdog

Enumerate all group choices (skip or one activity) using iterative depth-first search, pruning only infeasible partial selections. The unpruned leaf count is L = product over groups of (1 + group size), exponential for singleton groups. A loose worst-case bound is O((G+1)L(K+1)) time, with O((N+G)(K+1)) stack storage, excluding shared input preprocessing. A configurable cooperative monotonic-clock watchdog defaults to five seconds and is checked during traversal and before returning. It raises TimeoutError rather than returning a false exact result. Timeout is not a correctness failure or a completed runtime; record it explicitly in experiments. The watchdog is not a hard process kill and does not include database loading or candidate preparation.

## 6. User interaction modes

Run `python3 main.py` from the repository root. The interactive English CLI loads the committed database once and offers the three approved modes and an exit option, without network access. Unrecognized choices, IDs and invalid numeric input are retried; enter `back` at action inputs to cancel. EOF or keyboard interrupt exits cleanly. See README for a sample run.

### 6.1 Explore National Parks

```text
=== Explore National Parks ===

1. List all national parks
2. Search parks by name
3. Search parks by state
4. View park details
0. Back to main menu
```

List parks alphabetically with official name, code, states and collected-trail count; parks without collected activities remain visible. Name search uses case-insensitive substrings; state search matches a complete two-letter token in the comma-separated abbreviations, including multi-state parks. Details are looked up by park code and display description, official URL and snapshot coverage. A missing record is not evidence of no hiking opportunities.

### 6.2 Browse Hiking Trails

Select a park by its park code, then use:

```text
=== Browse Hiking Trails ===

1. List all trails
2. Search trails by name
3. Filter trails
4. View trail details
0. Back to main menu
```

List individual activities alphabetically, including closed and unknown-access records, with ID, complete mileage, difficulty, both durations and access status. Name search is a case-insensitive substring; details are looked up by trail ID within the selected park and include provenance URLs, route type, duration source, modeled/budgeted costs, optional elevation, region, trailhead and access notes. Optional filters combine with AND: exact difficulty and access categories, inclusive maximum complete mileage and maximum unrounded modeled duration in the selected duration mode. Blank skips a filter; zero is a valid bound. This mode does not optimize combinations.

### 6.3 Plan a Hike

Prompt for the park code, available time in minutes, exertion budget in points, duration mode (Average or Pessimistic), objective (maximize trail count or total distance), and algorithm (Dynamic programming, Greedy or Brute force), in that order. DP is recommended and selected when the algorithm prompt is left blank; all three algorithms are available under the common Section 4 contract.

Display the selected activities with their source URLs and access status, total distance, modeled and rounded budgeted time, raw and rounded budgeted exertion, and elapsed recommendation-call runtime. Identify greedy as approximate and report exhaustive timeout without claiming an exact result. Distinguish a park with no collected activities from one with activities but no fitting plan. Unknown access must not be displayed as confirmed open.

## 7. Evaluation and benchmark evidence

### 7.1 Correctness

The pytest suite tests normalization and replay of the archived pilot, domain invariants, data loading, cost boundaries, objectives, group exclusion, strict tie ordering, order independence, infeasible inputs and watchdog behavior. The solver tests compare DP and completed exhaustive search against an independently coded binary-subset oracle over 120 fixed-seed small cases. The greedy counterexample in Section 5 and the five-level tie tests distinguish plausible incorrect implementations. The student confirmed 145 passing tests before the optimizer and all requested optimizer tests passing subsequently. On December 18, the AI environment collected 222 tests, including 22 new CLI tests covering all modes, filters, input validation, default/alternative algorithm dispatch, access warnings, cancellation, timeout, and a real offline entry-point run. All 22 CLI tests passed. The broader run passed 221 tests with the full frozen-pilot replay test deselected because the complete raw snapshot tree was not materialized. On December 19 the student reported all 222 tests passing, including the full five-park replay. Seven further tests cover frozen benchmark inputs, dataset identity, the complete latency test matrix, boundary and failure detection, incomplete runs, and the exit status and evidence files. The AI environment passed 228 of 229 collected tests with the same full-pilot replay test deselected. The student has not yet run the expanded suite.

### 7.2 Controlled comparison

`scripts/benchmark.py` runs five repetitions per case with seed 507, rotating algorithm order and measuring median completed recommend() runtime. It includes candidate preparation and plan construction, but excludes database loading, synthetic generation, printing, verification and file writes. It validates feasibility, repeatability, exact-solver agreement and greedy's rank relative to DP. Timeout trials are counted separately, never as completed runtimes or solutions. The full matrix is:

| Experiment | Conditions |
|---|---|
| A: candidate count | Nested synthetic singleton-group sets of 8, 12, 16, 20, 24, 28; Count, Average, 1440 min, 100 points |
| B: budgets | Same 18 synthetic activities; Count, Average; 120/240/480/720 min at 18 points; 4/8/16/32 points at 360 min |
| C: real data | Five pilot parks, both objectives, Average, 360 min, 10 points |

Synthetic inputs test algorithm scaling only; they are not NPS hikes. The student supplied the completed terminal summary on December 6. All 24 cases ran: 350 of 360 trials completed, and all 110 completed exhaustive runs agreed with DP. Ten exhaustive trials timed out (all five repetitions at each of N=24 and N=28).

**Experiment A — median completed runtime (ms):**

| N | DP | Greedy | Exhaustive |
|---:|---:|---:|---:|
| 8 | 0.125 | 0.072 | 0.326 |
| 12 | 0.605 | 0.135 | 5.649 |
| 16 | 2.151 | 0.196 | 90.711 |
| 20 | 3.968 | 0.230 | 1405.103 |
| 24 | 7.687 | 0.282 | Timeout (5/5) |
| 28 | 13.251 | 0.307 | Timeout (5/5) |

At N=20, DP was about 354× faster than exhaustive search. Four additional activities increased exhaustive runtime approximately 16-fold from N=12 to 16, consistent with exponential growth. Experiment B showed DP medians increasing from 0.308 to 1.512 ms across the time sweep and 0.138 to 1.790 ms across the exertion sweep; reachable states depend on both budgets. These are measurements on the student's machine, not universal runtime guarantees.

In Experiment C, greedy matched the full DP ranking in 2 of 10 park/objective cases. The earlier Yellowstone manual check (same budgets) demonstrates why secondary objectives matter: Count DP and exhaustive both chose five hikes totaling 7.9 miles; greedy also chose five but totaled only 3.3 miles. Distance mode returned two hikes totaling 10 miles with all three solvers. Thus maximizing count and maximizing distance can lead to different hiking experiences.

The comparison harness now reads the versioned `data/benchmarks/inputs.json`, including the actual 28 synthetic activities from the original seed-507 generator, their nested prefixes, all 24 comparison cases, and the exact processed dataset fingerprints (SHA-256 with CRLF normalized to LF). This preserves the concrete inputs independently of future changes to random-number generation. The benchmark produces trials.csv, summary.csv and metadata.json in the ignored reports directory; the original December 6 CSVs and environment metadata have not yet been reviewed. A later smoke run verifies the frozen-input harness, not the original formal timings.

### 7.3 DP complexity budget

**Performance contract:** On the frozen 63-code, 439-activity snapshot, each measured DP recommendation in the following fixed workload must complete in at most 1.0 second on the stated test environment. This is a workload-specific empirical bound, not a guarantee for every possible user budget, machine or future dataset. The five-second exhaustive watchdog is a separate search limit.

Test all 23 park codes with collected activities, both objectives and both duration modes at each of the eight (minutes, exertion points) pairs: (120, 4), (360, 4), (360, 10), (360, 20), (720, 10), (720, 32), (1440, 32), and (1440, 100). This is 736 distinct cases with three consecutive trials each (2,208 timed calls). Time only `HikingPlanner.recommend()` using a monotonic performance counter, including candidate preparation and plan construction, excluding data loading, console output, validation and file writes. Verify feasibility and repeated-result consistency outside timing. Every trial must meet the bound; a single over-budget trial causes a failing exit status.

Run `python3 -m scripts.verify_performance` from the repository root. It verifies dataset fingerprints and park coverage before running and produces `data/reports/dp_budget/trials.csv` and `summary.json`. The summary records the frozen input fingerprint, platform, Python version, CPU, worst-case input, median and maximum runtime, violations and overall pass/fail. The timed experiment is separate from fast pytest checks to avoid machine-dependent wall-clock assertions in the ordinary test suite.

**Observed result (December 19, AI environment):** 736 cases, 2,208 calls, 0 budget violations; median 0.133 ms, maximum 142.297 ms. The slowest trial was Yosemite (`yose`), Count, Average, 1,440 minutes and 100 exertion points, with 55 fitting activities and 48 fitted groups. Environment: Python 3.12.16, Linux-6.18.64-x86_64-with-glibc2.41, AMD EPYC 9V74 80-Core Processor (9 visible logical CPUs). All measured plans were feasible and repeatable. These are AI-environment measurements, not student-machine timings. The student should repeat the command in the final checkout.

## 8. Guarantees, limitations and falsification

DP guarantees the best feasible selection **under the standardized discrete model**, not a physically optimal or safe real-world hike. The dataset is incomplete; missing activities do not mean a park has no trails. Extraction and identity/grouping are heuristic. The same-distance return assumption does not verify safety or permission. Duration and exertion estimates do not account for individual fitness, elevation explicitly, weather, stops, or transfers. Access is historical evidence; unknown is not open. Users must verify current conditions, permits, transport and personal limits independently.

**Falsification:** If DP returns a closed activity, repeats a group, exceeds either discrete budget, or disagrees with a completed exhaustive/independent-subset oracle under the same full ranking contract, the optimization contract is broken.

The data contract is broken by duplicate activity IDs, dangling park references, nonpositive/nonfinite distance or durations, or invalid required fields. A greedy result need not match DP, but must be feasible and cannot outrank the exact result. Timeout does not certify optimality.

See README.md for reproducibility and usage, AI_LOG.md for actual development decisions, and the test suite for executable checks.
