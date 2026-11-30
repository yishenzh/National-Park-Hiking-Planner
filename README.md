# National-Park-Hiking-Planner
SI 507 Fall 2026 Final Project

## Setup

Run commands from the repository root using Python 3.10 or later.

```bash
python3 -m pip install -r requirements.txt
```

A virtual environment is optional. For initial national park API acquisition, obtain an API key at https://www.nps.gov/subjects/developer/get-started.htm and set `NPS_API_KEY` in the environment or in a local, ignored `.env` file. Never commit the key. Saved data can be inspected and processed offline.

## Data organization

```text
data/
  raw/
    parks/                 # national roster and original API pages
    hiking/<park_code>/    # hiking HTML, detail pages and listing responses
    manifest.json          # source URLs and retrieval timestamps relative to raw/
  processed/               # formal national parks.json and trails.json
  reports/                 # national coverage and processing reports
  pilot/                   # frozen 5-park reference database and original API snapshot
    parks.json
    trails.json
    preprocessing_report.json
    parks_raw.json
    manifest.json          # original pilot provenance; hiking paths now under raw/hiking/
    verification/          # generated pilot replay, ignored
    reports/               # generated pilot inspection, ignored
```

The five pilot parks' raw hiking snapshots are moved, not duplicated. The archived pilot JSON and its historical manifest are unchanged: historical source paths such as `yell/details/...` now resolve under `data/raw/hiking/`. National output uses actual raw-relative paths prefixed with `hiking/`. Raw and processed reference data and final compact reports are intended to be committed. Generated inspection CSV/coverage and pilot replay outputs are ignored.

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
- `preprocess_data` uses the local national catalog and saved hiking sources by default; it is not a complete national hiking database until acquisition is completed and coverage reviewed. `--pilot` reads the archived pilot catalog and writes to `data/pilot/verification/`, not the frozen reference or national outputs. A regression test compares the full replay to the frozen 198 activities, allowing only the changed source path prefix.
- `scripts/config.py` centralizes paths; `scripts/download_utils.py` provides atomic file writes and raw snapshot/manifest management.

No automatic refresh, navigation graph, live access checking, or recommendation algorithm is implemented. Nationwide hiking discovery is implemented; live verification, broader source extraction and final coverage acceptance are pending. See SPEC.md for rules and limitations.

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

Generic guide/listing snapshots are stored under `data/raw/hiking/<park_code>/discovery/`; unreviewed detail candidates are stored under `candidate_details/`. These files are raw evidence, not validated hikes. Existing inspection and preprocessing deliberately do not accept these new candidate directories until the next stage implements and validates their source templates. No guarantee of exhaustive hiking coverage, park identity within shared units, or valid complete activities is made.
