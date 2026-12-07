# National Park Hiking Trail Planner — System Specification

**Course:** SI 507, Fall 2026  
**Last updated:** 2026-12-06  
**Status:** Living specification; five-park pilot validated, nationwide acquisition frozen and inspection accepted; nationwide normalization and sample review accepted on 2026-12-03. Core domain models and database loader implemented and student-verified. Core optimization implemented and student-verified; controlled performance evaluation and interface pending.

This document distinguishes accepted system requirements from implemented behavior and unresolved decisions. Sections marked **TBD** will be completed before the corresponding implementation is finalized.

## 1. System purpose and scope

The National Park Hiking Trail Planner helps visitors choose combinations of independent day-hiking activities in a selected national park, subject to their available hiking time and acceptable physical exertion. It is a data-driven course demonstration, not a navigation system or a real-time hiking advisory.

### 1.1 Inputs and outputs

| Input | Meaning | Status |
|---|---|---|
| National park | A park in the official nationwide National Parks roster | Nationwide scope accepted; catalog verified; limited hiking coverage accepted |
| Available hiking time | Time available within a single day | Defined; input representation and validation TBD |
| Duration mode | Average or Pessimistic | Defined |
| Exertion budget | User's acceptable relative exertion in points | Required; 0.5-point units; user input representation TBD |
| Other filters | TBD | TBD |

The planned output is a combination of eligible hiking activities within the user's constraints, with the corresponding distance, time, difficulty, and source information available to the user. The optimization objective and handling of tied or empty solutions are defined in Section 6 and implemented. User-facing result presentation remains TBD.

### 1.2 Nationwide scope and pilot dataset

The final database targets every formally designated U.S. National Park, including parks in U.S. territories. The five-park, 198-activity dataset below is the validated pilot, not the final coverage target. The same activity inclusion criteria, schema, and time model apply to the national expansion. All official parks must be represented in the national catalog; a park may have no eligible activity records. The number of parks is discovered from the official NPS roster rather than hardcoded.

The NPS may administer multiple named national parks under one API code. The initial nationwide metadata catalog preserves unique NPS administrative codes and the coverage report lists all official named parks and their code mappings. For example, Sequoia and Kings Canyon share `seki`. Separate geographic assignment of hikes within such shared units and final user-facing park identity handling are TBD.


| Park code | National park | Standardized activities |
|---|---|---:|
| `yell` | Yellowstone | 56 |
| `yose` | Yosemite | 55 |
| `mora` | Mount Rainier | 24 |
| `zion` | Zion | 23 |
| `grsm` | Great Smoky Mountains | 40 |
| | **Total** | **198** |

### 1.3 Dataset scope and completeness

Each activity represents a complete, independently selectable hike rather than an individual physical trail segment. A complete activity may be an out-and-back hike to a specified destination or a complete loop; it need not traverse the entire physical trail. For new national records, a one-way or direction-unspecified distance is modeled as an out-and-back activity of twice that distance unless the source explicitly indicates that a same-route return is not feasible. This is a planning assumption, not a verified return route; the frozen pilot retains its reviewed rules.

Only activities with identifiable, unambiguous hike mileage are included. For new national records, complete activity distance may be derived using the documented one-way fallback. The system does not guarantee exhaustive coverage of any park. Even well-known trails may be excluded when the collected source describes only a partial route or does not establish a usable complete distance. For example, the acquired Angels Landing detail page describes a partial segment, not the full hike from the accessible trailhead.

This is an intentional constraint intended to prevent partial-route distances from underestimating time and exertion costs. The pilot dataset is frozen as a regression reference, and the nationwide dataset is now accepted for the course demonstration. No targeted acquisition for individual famous missing trails is planned. A bounded nationwide candidate discovery strategy and offline evidence inspection are implemented and accepted. Nationwide normalization and manual sample review are accepted; further expansion is deferred unless a material correctness issue is discovered. GIS-based routing, trail-network shortest paths, live access updates, and multi-day itinerary optimization are outside the current scope. Inter-trailhead travel and transportation are not included in the initial additive planning model.

## 2. Data contract

### 2.1 Sources and acquisition

All source records originate from the National Park Service (NPS). Raw responses are retained separately from derived data.

| Source | Fields used | Format and acquisition assumptions |
|---|---|---|
| [NPS Data API](https://www.nps.gov/subjects/developer/api-documentation.htm), parks endpoint (`https://developer.nps.gov/api/v1/parks`) | Park code, full name, states, description, official URL | Authenticated JSON response with a `data` array; park metadata may be incomplete. The pilot filters to five configured codes. The nationwide catalog paginates all API records and joins them to the official National Parks roster by NPS code. |
| Official NPS day-hiking and regional pages | Activity names, region, distance, route type, duration, difficulty, elevation, trailhead, descriptions, access information where available | HTML tables, headings, labeled fields, and narrative text; layouts and available fields differ between parks. |
| Official NPS activity detail pages | Activity-specific distances, route descriptions, duration, difficulty, trailhead, access and other evidence | HTML metadata, accordions, labels, and narrative text; a page may describe only a segment, alternative hikes, or access directions. |
| NPS public search listings | Activity page URLs, titles, descriptions, duration and regional/category evidence where available | JSON results from query configurations embedded in existing NPS pages, using the public `/solr/` endpoint. The parser assumes a `response.docs` collection and verifies listing counts during acquisition; this is separate from the documented NPS Data API. |

The raw hiking sources originate from the official park pages under [Yellowstone](https://www.nps.gov/yell/), [Yosemite](https://www.nps.gov/yose/), [Mount Rainier](https://www.nps.gov/mora/), [Zion](https://www.nps.gov/zion/), and [Great Smoky Mountains](https://www.nps.gov/grsm/). The exact source URLs and retrieval timestamps are recorded in `data/raw/manifest.json`, keyed by raw file path. Older snapshots without a known retrieval timestamp must not be assigned an invented date.

The original pilot acquired park metadata and 23 configured hiking HTML pages. The refactored `fetch_hiking` command integrates the reviewed regional seeds, linked Yellowstone activities, and dynamic listings of Zion and Great Smoky Mountains. The pilot metadata snapshot is archived; the same hiking files are now reused under `data/raw/hiking/`. The frozen pilot manifest contains 134 source entries: one park JSON response, 23 initial HTML pages, five listing JSON responses, and 105 detail HTML pages. A raw file is not necessarily equivalent to one activity.

For nationwide park metadata, `scripts/fetch_parks.py` downloads the official [National Park System roster](https://www.nps.gov/aboutus/national-park-system.htm), extracts its National Parks designation section and checks the published heading count against the named entries. It then requests all pages of the parks API using `start` and `limit`, checks for missing pages, repeated codes and inconsistent totals, and joins roster codes to the API records. Unmatched roster codes are an error rather than silent exclusions. Raw HTML and original paginated JSON responses, together with a provenance manifest, are saved under `data/raw/parks/`. The metadata-only catalog is saved under `data/processed/` and the coverage report under `data/reports/`; the report preserves individual official park names even where API administrative codes are shared. The unified raw manifest is at `data/raw/manifest.json`; the national coverage report is at `data/reports/park_coverage.json`. These paths do not overwrite the archived pilot. The nationwide hiking acquisition pass is frozen and the offline inspector has been accepted. The national preprocessing implementation has passed the student's final review. The student verified the live catalog run: 64 named national parks, 475 API records scanned, 63 unique codes, no missing official codes.

The NPS API key is needed only for requests to the parks API. It is supplied locally via an environment variable or an ignored `.env` file, never committed. The saved raw data supports offline inspection and preprocessing without credentials.

### 2.2 Processing pipeline

| Stage | Implementation | Output |
|---|---|---|
| Pilot acquisition | `scripts/fetch_hiking.py` | Raw pilot park metadata and hiking pages |
| Nationwide park catalog | `scripts/fetch_parks.py` | Official roster, paginated raw API responses, park catalog and coverage report |
| Nationwide hiking acquisition | `scripts/fetch_hiking.py`, `scripts/hiking_discovery.py` | Saved candidate sources; coverage limitations documented |
| Supplementary acquisition | `scripts/fetch_hiking.py` | Raw listing and activity detail snapshots |
| Inspection | `scripts/inspect_data.py` | Source-record evidence and field coverage |
| Preprocessing | `scripts/preprocess_data.py` | Standardized JSON and exclusion report |
| Domain objects and planner | `planner/models.py`, `planner/database.py`, `planner/optimizer.py` | Validated domain objects, indexed loader and three optimization algorithms |
| User interface | TBD | TBD |

Inspection distinguishes explicit, candidate, and missing field evidence. Explicit means directly labeled or structured evidence; candidate means potentially relevant narrative evidence; neither alone guarantees a correct normalized value. The preprocessor invokes the inspector directly, so separately generated inspection reports are optional.

Acquisition and preprocessing are independent of user interactions. The planner is intended to use the standardized local data rather than making network requests during planning.

### 2.3 Normalization and missing-value rules

- **Identity:** Every activity has a unique trail ID and a nonempty group ID. Activities belong to one supported park.
- **Distance:** Use complete-activity miles. Prefer an explicit imperial distance over an inconsistent metric equivalent; convert other recognized units when needed. Double one-way mileage and, for new national records, direction-unspecified mileage to model a same-distance return unless explicit evidence rules it out. Retain the assumption in processing notes. Do not double an already complete loop or round trip. Do not use road access distances, unrelated hike distances, or partial segments as the complete activity distance. Unresolvable distance records are excluded with reasons.
- **Route type:** Use `out_and_back`, `loop`, or `unknown`. An unknown shape is acceptable only when the complete activity distance is otherwise established. A loop starting and ending at the same parking lot is not one-way merely because its entrances differ.
- **Difficulty:** Normalize to `easy`, `normal`, `hard`, or `unknown`. Moderate maps to Normal; Strenuous, Difficult, and Hard map to Hard when recognized as ratings. The current implementation uses the higher category for recognized mixed ratings. Unknown remains a distinct displayed category (no reliable source difficulty); it uses Normal parameters for time estimation and the agreed difficulty fallback in calculations. The accepted exertion formula uses complete distance multiplied by the difficulty weight in Section 5.
- **Duration:** Use applicable official duration evidence where available, otherwise the estimation model in Section 3. Interpret its scope separately from distance. An official time covering only part of a hike must not be used as the time for the entire activity. Preserve provenance and the applicable source time bounds.
- **Elevation:** Retain usable elevation-gain evidence in feet, otherwise null. Net elevation change and segment-specific ascent are not automatically treated as total ascent. Elevation is not used in the initial time model.
- **Variants:** Retain clearly identifiable complete route variants as separate activities; assign variants of the same recognized hike a common group ID. A recommendation may select at most one member of each group.
- **Duplicates and conflicts:** Merge reviewed duplicates and retain provenance. Structured distance evidence is preferred in the general extraction policy; use applicable detail evidence and fill missing fields where possible. The current implementation uses source-specific rules for ambiguous records and stable first-valid selection for conflicting merged distances, retaining a processing note. With matching distances, it can replace estimated duration with applicable official duration. This is a deterministic simplification, not an assurance that conflicting evidence has been resolved correctly.
- **Access:** Retain `open`, `closed`, or `unknown` based on snapshot evidence. Only explicit opening information justifies Open. Absence of a closure notice is not proof of accessibility. Preserve recognized closure, permit, and seasonal restriction notes. The intended planner policy is to exclude known closed activities and permit Unknown with a warning; the final eligibility contract, including permit and seasonal handling, is TBD.
- **Optional text:** Region, trailhead, access notes, and activity description may be null. A park description may be empty; Yellowstone currently has an empty description. Missing optional text does not invalidate a complete activity.

For newly inspected nationwide sources, one unambiguous hike distance is required; recognizable hike-specific candidate mileage may be used, but unrelated directions, partial-route evidence, conflicting distances and ranges are excluded. Explicit route type evidence, including a separate field, and named loops distinguish complete routes from unspecified mileage. An explicit round-trip distance with no reliable shape evidence becomes `unknown`, not automatically `out_and_back`. Otherwise, one-way or direction-unspecified mileage is doubled for an assumed same-distance return unless explicit source evidence rules out that return. This assumption is recorded, and does not establish that a return is safe or permitted. Before applying the fallback, check matching mileage with a complete-route qualifier in the same record's description and bounded accessibility length labels. Repeated equivalent distance labels are not a conflict. Explicit whole-network mileage, published multi-day durations (including a labeled minimum overnight duration), and generic guide-section headings that do not identify an activity are excluded. For national records, circuit and loop are equivalent route-shape terms. Matching mileage followed by the activity's own name and a loop/circuit qualifier also establishes a complete loop. These checks are heuristic, not a comprehensive semantic review of every page. Official time must be a single applicable explicit value or range; a one-way time is doubled only with a corresponding one-way distance conversion. Candidate trailhead text is not promoted to a starting location. Only labeled ascent/elevation gain is eligible for the optional elevation field. A direct closure statement can mark the route closed; restrictions and unclear status remain subject to snapshot limitations. National same-name records with matching distances and compatible route shapes and starting locations are merged with provenance; conflicting same-name records are retained as separately identified alternatives in the same group. This is a conservative heuristic, not geographic proof of identity or overlap. Parks with zero accepted trails remain in the catalog. The reviewed pilot rules are unchanged.

The parser combines general extraction rules with reviewed snapshot-specific route exceptions and aliases. It does not attempt unrestricted natural-language or geographic inference. Raw data remains unchanged, and no missing source distance is invented.

### 2.4 Standardized park schema

Pilot `data/pilot/parks.json` and nationwide metadata `data/processed/parks.json` are JSON arrays with one record per included NPS administrative code. National roster coverage is tracked separately in `park_coverage.json`; individual park handling for shared codes is TBD.

| Field | Type | Contract |
|---|---|---|
| `park_code` | string | Unique configured NPS park code |
| `name` | string | Official full park name |
| `states` | string | Source state abbreviations, comma-separated if multiple |
| `description` | string | Source description; may be empty |
| `source_url` | string | Official park URL |

### 2.5 Standardized activity schema

The formal `data/processed/trails.json` and archived pilot `data/pilot/trails.json` are JSON arrays sorted by trail ID. Field names and types reflect the implemented preprocessor.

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

The preprocessor validates park identity, unique activity identity, nonempty group IDs, enum membership, positive finite distance and planning durations, ordering of durations, and nonempty names and source URLs. Domain-object validation and loader error handling are implemented in the planner package; see Section 4.

### 2.6 Frozen pilot dataset and reproduction

The corrected preprocessing run on November 30, 2026 produced:

| Measure | Count |
|---|---:|
| Inspected source records | 192 |
| Standardized activities | 198 |
| Excluded source records | 16 |
| Official duration | 108 |
| Estimated duration | 90 |
| Access unknown | 189 |
| Access closed | 9 |
| Access explicitly open | 0 |

The number of activities can exceed the number of retained source records because one source record can describe several complete route variants. The exclusion count is a source-record count, not a count of unique missing activities.

From the repository root, with dependencies installed:

```bash
python3 -m scripts.inspect_data --pilot
python3 -m scripts.preprocess_data --pilot
python3 -m pytest -q
```

The first command is optional. Pilot replay writes the three files under `data/pilot/verification/`; formal preprocessing writes `parks.json` and `trails.json` under `data/processed/` and the report under `data/reports/`. The report records counts, excluded source records, reasons, distance evidence, and limitations. See README.md for setup and acquisition instructions. The raw snapshots are the reproducible data basis for the frozen pilot; changing them may invalidate reviewed exceptions and counts.

For the nationwide metadata catalog, run `python3 -m scripts.fetch_parks` from the repository root with a local API key for initial acquisition. Subsequent runs reuse the saved raw batch offline; `--refresh` requests a new roster and API batch. The nationwide coverage report can be regenerated offline from committed snapshots. The reported national catalog has 63 administrative codes representing 64 official named parks. The national dataset has been accepted and frozen after the final correction. On December 6, the committed formal database was inspected: 63 administrative codes, 23 with activities, 439 activities, 242 official durations, 197 estimated durations, 430 unknown access and 9 closed. These are snapshot counts, not a claim of exhaustive coverage. The final sample contained twelve activities using the direction-unspecified one-way fallback. All files in `data/reports/` are local generated artifacts and are excluded from Git; the formal processed database and archived pilot reference files are not ignored.

## 3. Time model and time budget

### 3.1 Official durations

For an applicable official time range with lower bound L and upper bound U, both expressed in minutes:

- Average = (L + U) / 2.
- Pessimistic = U.

For one applicable reported duration, set L = U. Preserve the time bounds. Explicitly one-way durations may be doubled for an out-and-back conversion; already round-trip durations must not be doubled. When complete-activity duration cannot be established, estimate it instead.

### 3.2 Estimated durations

For complete distance D in miles and assumed speed V in miles per hour:

```
duration_minutes = 60 * D / V
```

| Difficulty | Average speed (mph) | Pessimistic speed (mph) |
|---|---:|---:|
| Easy | 3.0 | 2.0 |
| Normal | 2.5 | 1.5 |
| Hard | 2.0 | 1.0 |
| Unknown | 2.5 | 1.5 |

Calculate each mode independently using its speed; do not average the two model estimates. The speeds are simplified assumptions, not official NPS values, personalized forecasts, or guaranteed upper bounds. Terrain, elevation, weather, stops, and individual fitness are not explicitly modeled.

Example: a 5-mile activity of Unknown difficulty without official time has an Average estimate of 120 minutes and a Pessimistic estimate of 200 minutes. It remains Unknown in the database.

### 3.3 Planning discretization

A day is represented by up to 48 half-hour slots. For each selected activity with duration t in minutes under the selected mode:

```
activity_slots = ceil(t / 30)
```

Round each activity upward individually, not the sum of all selected durations. This may reject combinations feasible at minute-level precision but avoids underestimating modeled activity costs through rounding. The database retains minute values; discretization belongs to the planner and is not yet implemented.

The exact user time-window representation, conversion of arbitrary user-supplied budgets, input validation, and treatment of transfers or non-hiking time are TBD.

## 4. Object-oriented design

The accepted application package is `planner/`, separate from acquisition and preprocessing scripts. It defines the three foundational classes plus HikingPlanner and HikingPlan for optimization.

| Class | Responsibility and invariants |
|---|---|
| `Trail` | Immutable complete activity with all standardized fields, positive finite distance and durations, ordered duration bounds, valid enums and provenance. `from_dict`, `get_duration`, `get_time_slots`, `is_eligible` expose domain behavior. |
| `NationalPark` | Park metadata and a dictionary keyed by trail ID. `add_trail` enforces ownership and uniqueness. `get_trail`, `get_trails`, `get_eligible_trails`, and `get_trail_groups` provide queries. Grouping includes all activities; eligibility is applied separately. |
| `ParkDatabase` | Loads both local JSON arrays once using `load`, links each trail to its park, and builds park and global trail indexes. Rejects duplicate codes, duplicate trail IDs and dangling park references. `get_park`, `list_parks`, `search_parks`, and `get_trail` provide lookup. |

The database retains empty parks, shared administrative codes, and closed records. Closed activities are ineligible; unknown access is eligible but must be flagged in the eventual interface. Invalid input is rejected; unknown IDs raise KeyError. Search is case-insensitive substring matching on the official name. Duration modes are average and pessimistic; time slots are ceil(minutes / 30). The loaded database is a read-only snapshot: park membership is sealed after construction to keep the local and global indexes consistent, and provenance records are immutable views of copied data.

With P parks, N activities and B total input/provenance size, loading takes O(P + N + B) expected time and storage, including parsing. Dictionary ID lookup is expected O(1). Listing/searching parks is O(P), excluding string comparison cost; listing, filtering and grouping a park's n activities is O(n). The activity exertion model is implemented as described in Section 5; the optimizer is described in Sections 6–7. The student verified this implementation on December 6: 131 passing tests, including 38 new domain/database cases, and a manual database-loading check matching all four expected counts.

## 5. Physical exertion model

The student approved the following relative cost model on December 6, 2026:

- Unrounded exertion points: E = d × w, where d is complete-activity distance in miles.
- Difficulty weights: Easy = 1.0; Normal = 1.5; Hard = 2.0; Unknown = 1.5 (Normal fallback).
- One discrete exertion unit equals 0.5 points. Each activity consumes ceil(E / 0.5) units; add individual rounded costs when evaluating a combination, not a rounded total of raw costs.
- Elevation is not a separate term, because reliable ascent data is incomplete. The model is independent of average/pessimistic duration mode.
- Trail exposes `get_exertion_points()` and `get_exertion_units()`. Decimal arithmetic is used internally before upward rounding to avoid binary floating-point boundary errors. The public unrounded point value is returned as a float; integer units are authoritative for optimization.

For example, a 2.5-mile Normal activity costs 3.75 raw points or 8 units (4.0 budgeted points). The model is a transparent relative planning cost, not a physiological energy, safety, or fitness prediction. No additional fields are written to the frozen JSON database.

Budget validation and integer capacity conversion are specified in Section 6; the user interface remains pending. The student verified the model on December 6: 145 passing tests in the full suite, including 14 new exertion cases, and ten manually checked Acadia activities with correct raw points and discrete units.

## 6. Optimization contract

Accepted December 6, 2026. Select a subset of activities from a single park. Exclude closed activities; unknown access remains eligible and must be identified in the output. Select at most one activity per trail group. Time budget input is minutes in [0, 1440], and exertion budget input is nonnegative points; nonfinite values and invalid modes are rejected. Floor user capacities to T = floor(minutes / 30) and E = floor(points / 0.5). Round each activity cost upward as defined in Sections 3 and 5. An empty feasible result is valid, including zero budgets or an empty park.

The user chooses Count (maximize activity count) or Distance (maximize total complete mileage) and Average or Pessimistic duration. Compare feasible selections lexicographically: maximize primary objective, maximize the other objective, minimize rounded time cost, minimize rounded exertion cost, then minimize the lexicographically sorted tuple of trail IDs. No weighted sum of these priorities is used. Mileage uses integer millionths of a mile under the existing six-decimal source contract; the solver rejects finer precision rather than silently rounding it. The result is a set of activities displayed in ID order, not an itinerary. Inter-trailhead travel and other transfer time are not modeled in this initial solver; users must allow for them separately.

`HikingPlanner(park).recommend(time_budget_min, exertion_budget_points, duration_mode="average", objective="count", algorithm="dp", timeout_seconds=5.0)` returns an immutable `HikingPlan` with selected activities, costs, distance, count, budgets and unknown-access records. Estimated raw costs and rounded budget costs are exposed separately. The default algorithm is DP. The alternative algorithms are named greedy and brute_force. Exhaustive search exceeding the configured time limit raises TimeoutError; no unfinished result is represented as optimal.

## 7. Data structures and algorithms decision

The student approved grouped DP, greedy and exhaustive search on December 6. All algorithms share the same eligibility, capacity and ranking contract. DP is the formal recommendation algorithm; greedy provides a fast approximate baseline; exhaustive search is the small-instance exact reference.

### 7.1 Grouped dynamic programming

Use dictionaries keyed by exact used time and exertion (t,e), holding an immutable state with integer distance, costs and sorted IDs. Initially only (0,0) is reachable. For each group copy the previous layer (skip); for each previous state and each fitting activity in the current group, create a candidate at its new used costs and retain the best rank at that key. All transitions read the previous layer only, enforcing mutual exclusion. Finally choose the best state over all reachable costs. At fixed costs, both value objectives are additive, and a tied count implies equal ID tuple length; adding the same distinct future IDs preserves lexicographic order. Thus keeping the best prefix for a cost pair preserves an optimal full solution.

Let N be the number of eligible input activities, G the number of retained groups, T and E the integer capacities, R = (T+1)(E+1), and K = min(G,T), since every selected activity uses at least one slot. Each layer has at most R reachable states. Excluding preprocessing and assuming bounded-size integer/string operations, the transition count is O(NR). Storing sorted ID tuples and comparing/copying them costs up to O(K+1) per transition, so the implemented solver takes O(NR(K+1)) expected time and O(R(K+1)+N) auxiliary space. Group and item sorting adds O(N log(N+1)); actual sparse layers can be much smaller than R. The two rolling dictionary layers retain full selected-ID tuples for reconstruction, rather than storing a full 3D table.

### 7.2 Greedy baseline

Rank individual activities by primary value divided by normalized combined resource cost (time/T + exertion/E), using exact rational densities and the same single-item tie priorities. Scan once, taking a fitting item only if its group is unused. Empty or zero-capacity cases return an empty result before density division. Sorting is O(N log(N+1)), scanning and selected-ID tuple insertion add O(N+K²); auxiliary space is O(N+K). Greedy satisfies feasibility but cannot guarantee global lexicographic optimality.

Counterexample for Distance: with 60 minutes and 4 points, all Easy activities have 30-minute time costs; A is 3 miles and B and C are 2 miles each. Greedy selects A, leaving insufficient exertion budget for B or C, while DP selects B+C (4 miles).

### 7.3 Exhaustive reference and watchdog

Enumerate all group choices (skip or one activity) using iterative depth-first search, pruning only infeasible partial selections. The unpruned leaf count is L = product over groups of (1 + group size), exponential for singleton groups. A loose worst-case bound is O((G+1)L(K+1)) time, with O((N+G)(K+1)) stack storage, excluding shared input preprocessing. A configurable cooperative monotonic-clock watchdog defaults to five seconds and is checked during traversal and before returning. It raises TimeoutError rather than returning a false exact result. Timeout is not a correctness failure or a completed runtime; record it explicitly in experiments. The watchdog is not a hard process kill and does not include database loading or candidate preparation.

### 7.4 Evaluation plan

Validate DP against exhaustive search and an independently coded binary-subset oracle for fixed-seed small cases. Include discriminating tests for greedy suboptimality, strict tie ordering, input-order independence, group exclusion, separate resource bounds and watchdog timeout. Evaluate runtime with reproducible sizes and budgets, recording watchdog timeouts separately. The benchmark harness (`scripts/benchmark.py`) implements three controlled experiments:

| Experiment | Input and controlled variables |
|---|---|
| A — candidate count | Nested synthetic singleton-group inputs of 8, 12, 16, 20, 24 and 28 activities; seed 507; Count, Average, fixed 1440 minutes and 100 points. Broad budgets expose exhaustive-search growth. |
| B — capacities | Same 18 synthetic activities; Count, Average; time sweep 120/240/480/720 minutes at 18 points, and exertion sweep 4/8/16/32 points at 360 minutes. |
| C — real parks and objectives | Yellowstone, Yosemite, Mount Rainier, Zion and Great Smoky Mountains; both objectives, Average, 360 minutes and 10 points. |

Synthetic distances are quarter-mile multiples from 0.5 to 2 miles, time costs 30 or 60 minutes, and difficulty categories sampled from a fixed seed. Synthetic values are computational fixtures, not hiking recommendations. There are 24 cases, three algorithms and five repetitions by default (360 trials). Runtime measures the public recommend() call, including candidate preparation and construction of the plan but excluding database load, synthetic generation, printing, verification and file writing. The algorithm order rotates deterministically between repetitions. Each completed plan is checked for feasibility and repeatability; completed exhaustive results must match DP, and greedy must not outrank DP. Report input sizes before and after filtering, both capacities, selected IDs, solution quality, raw trial times and completion counts. A completed-runtime median uses only completed trials; timeout counts and timeout elapsed medians are reported separately. A fully timed-out case has no completed runtime or solution. Default output is the ignored `data/reports/benchmark/` directory, containing trials.csv, summary.csv and metadata.json. The metadata records seed, platform, Python version and hashes of the committed datasets when used. Checkpoint CSVs after each completed case. The five-second watchdog remains configurable. This is an end-to-end solver-call benchmark, not a measurement of DP kernel alone.

The harness has nine new fast test cases; actual controlled benchmark results and complexity-budget evidence remain pending.

### 7.5 Real-data acceptance example

On December 6 the student ran all three algorithms on the Yellowstone snapshot, with Average duration, 360 minutes and 10 exertion points. All reported plans met both budgets, and the exact algorithms returned identical selections for each objective.

| Objective | Algorithm | Count | Distance (mi) | Time (min) | Exertion (points) | Single runtime (ms) |
|---|---|---:|---:|---:|---:|---:|
| Count | DP | 5 | 7.9 | 360 | 9.0 | 2.265 |
| Count | Greedy | 5 | 3.3 | 330 | 4.5 | 1.079 |
| Count | Brute force | 5 | 7.9 | 360 | 9.0 | 11.934 |
| Distance | DP | 2 | 10.0 | 240 | 10.0 | 1.841 |
| Distance | Greedy | 2 | 10.0 | 240 | 10.0 | 0.696 |
| Distance | Brute force | 2 | 10.0 | 240 | 10.0 | 12.933 |

In Count mode the greedy result ties the primary objective but loses on the secondary distance objective, a real-data example of its limitation. In Distance mode all three return the same two trails. Exhaustive search completed within the five-second watchdog in both runs. These single-run timings include console output and are preliminary observations, not controlled benchmark measurements.

## 8. User interaction modes — TBD

The project will provide at least three distinct interaction modes, at least one of which exercises the selected data structure or algorithm. The primary planning interaction has been agreed; the remaining interaction modes, exact input/output formats, and choice of CLI or Streamlit are TBD. All modes remain to be implemented.

## 9. Tests and evaluation

The project uses pytest. Acquisition, inspection, and preprocessing tests are designed to run offline using fixtures, mock responses, or temporary files. The pilot has 37 written test cases. Eight additional offline tests cover national roster membership and shared codes, pagination, coverage validation, and offline reuse. The refactor retires two pilot-only API tests superseded by national catalog tests and adds two layout/integration tests (including full pilot replay). The student confirmed the final data-stage acceptance after the expanded 93-case suite and the manual review; the exact terminal summary for the last run was not supplied.

Implemented test coverage includes raw acquisition and response handling, source inspection, nested-table traversal, distance conversion, complete-loop recognition, rejection of partial distances, applicable time interpretation, difficulty fallback, official and estimated duration calculations, variant grouping, duplicate provenance, snapshot access classification, and invalid-record rejection.

The December 6 full suite passed all 131 tests in the student's environment. The manual loading check returned 63 park codes, 439 activities, 430 eligible activities, and 56 Yellowstone activities. Domain validation, time-slot rounding, access filtering and indexed loading are covered.

The exertion model was verified on December 6 with 145 passing tests in the full suite and ten manually checked Acadia activities.

Planner tests now exercise input boundaries, infeasible instances, mutual exclusion, both budgets, objectives and all tie priorities, greedy counterexample, watchdog, real data and independent small-instance oracle comparisons. The student confirmed all requested optimizer and regression tests passed on December 6 (expected full suite: 191 cases; exact terminal count not separately supplied). Controlled performance measurements remain pending.

## 10. Falsification line

If the standardized database contains a duplicate trail ID, a trail referencing an unsupported park, or an activity with nonpositive or nonfinite complete distance or planning duration, the implemented data contract is broken.

**Optimization falsification:** Any selected closed activity, repeated group, exceeded discrete budget, or difference between DP and a completed exhaustive/subset oracle result under the same full ranking contract falsifies the exact optimizer. Greedy need not agree with DP; the documented counterexample must demonstrate its limitation.

## 11. Guarantees and limitations

The current implementation produces and validates a reproducible standardized data snapshot from the acquired NPS sources. It does not guarantee that every extracted source value is semantically correct, every overlapping hike is grouped, or every activity in a park is present. Some route shapes may be imperfectly classified, some restriction notes may be incidental to the hike, and official and modeled times for different variants need not be monotonically ordered by distance.

Access status is historical snapshot evidence, not real-time clearance to hike. Unknown does not mean open. A Pessimistic time is a model or source-bound estimate, not a guarantee of completion within that time. Users must independently verify current conditions, permits, closures, transportation arrangements, and their own abilities.

The frozen pilot data pipeline and nationwide metadata acquisition script are implemented. Nationwide metadata retrieval, bounded hiking candidate acquisition, inspection, and normalization are implemented and accepted. The data pipeline is frozen for the demonstration. Core domain classes and loader are implemented and student-verified. Activity exertion scoring is implemented and student-verified. Core optimization is implemented and student-verified; controlled performance evaluation and interaction modes remain to be completed.

## 12. Outstanding decisions

The repository uses a unified raw/processed/reports layout and one set of processing scripts. The original pilot database is archived at `data/pilot/`, with a separate generated verification directory. The unified manifest references physical raw paths; the archived pilot retains historical relative paths, now resolved under `data/raw/hiking/`. The `fetch_hiking --parks ...` command supports reviewed pilot adapters and bounded generic discovery for other catalog codes. Recognized national detail and guide templates are supported; broader extraction is deferred.

- TBD: resolve shared administrative code handling for the user-facing catalog; the accepted data coverage is limited and no further routine acquisition is planned.

- Domain classes, invariants, relationships, and indexing implemented and verified.
- Activity exertion cost and unit rounding implemented and student-verified. Budget capacity conversion implemented; user interface pending.
- Optimization objectives, eligibility, budgets and tie-breaking implemented. Transfer time is outside the initial additive model; student verification complete.
- Grouped DP, greedy and exhaustive comparison implemented; performance evidence pending.
- TBD: three interaction modes and interface implementation.
- Algorithm falsification and discriminating tests defined; student regression verification complete; controlled performance results pending.

See `AI_LOG.md` for the chronology of design decisions and model assistance; this specification defines the system contract rather than duplicating that chronology.

### Nationwide hiking candidate discovery contract

The `fetch_hiking` command reads `data/processed/parks.json` and iterates all administrative codes by default. Selected runs accept `--parks` and write separate reports. Five pilot adapters retain their known snapshots; other codes start from their official catalog homepage. The generic crawler classifies official same-park planning links as gateways or hiking guides, recognizes relevant NPS trip ideas and Things To Do detail candidates, and uses explicit page-ID or park-scoped hiking-tag Solr queries only on hiking guides. It canonicalizes host aliases, strips query/fragment from HTML links, avoids external and unrelated park links, bounds redirects, delays HTTP requests by one second, and limits depth to four with default attempt caps of 35 guide/gateway pages, 150 detail pages, and 30 listings per non-pilot park. Limits are operational choices, not evidence of complete coverage. Generic candidates use `discovery/` and `candidate_details/` under the park raw directory; existing pilot paths remain unchanged. A per-park checkpoint report records successful pages, candidate URLs and discovery parents, failures and reached limits. Missing candidates are not proof of no hikes; partial/failed/no-candidate statuses cause a nonzero command exit. `--discover-only` saves guide/listing evidence without fetching generic detail pages. Existing raw snapshots are reused unless refreshed. Recognized generic candidates are consumed by the accepted inspection and normalization rules. Live acquisition and national template extraction have been reviewed; the dataset is accepted with documented coverage limitations.

**Live discovery refinement:** The Arches hiking guide exposes two `q=*` Solr queries restricted by `Sites_Codes_Item` and hiking-related `Tags_Item`, with `Type:"Place"`. The national crawler now preserves the observed filters and pages through each validated query with a default page size of 50, checking `numFound`, `start`, and actual returned document count. It accepts official Place, Article, Things To Do, and same-park planning result URLs as candidates, not validated hikes. Rejected query formats and result URLs are recorded per listing. The total listing-page attempts remain bounded. Generic gateway links are restricted to the park homepage and immediate planning navigation, and obvious safety and permit pages are excluded. Pilot listing behavior is unchanged. Five added offline tests exercise this refinement; the live Arches rerun was completed during acquisition review.
