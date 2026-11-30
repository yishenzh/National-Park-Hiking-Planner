# National-Park-Hiking-Planner
SI507 2026FA Final Project

## Setup and reuse

Run commands from the repository root using Python 3.10 or later. Install the dependencies listed in the committed `requirements.txt` in your Python environment:

```bash
python3 -m pip install -r requirements.txt
```

A virtual environment is optional. The repository already contains the original data snapshots and their provenance manifest under `data/raw/`. To inspect these snapshots or run the offline tests, no additional data files, API key, or network access are required once the dependencies are available.

### Additional local file for API access

If you want to retrieve or refresh park metadata from the NPS Data API, obtain your own API key at https://www.nps.gov/subjects/developer/get-started.htm and create a file named `.env` in the repository root with the following content:

```dotenv
NPS_API_KEY=your_own_api_key
```

Replace the placeholder with your actual key. The `.env` file is intentionally excluded from Git. Alternatively, set the `NPS_API_KEY` environment variable directly. Do not commit or share your real key.

The credential is only needed when actually requesting park metadata from the API; public hiking webpage downloads and supplementary listings do not require it. Use `--skip-api` if you only need to retrieve hiking webpages. Generated inspection reports are not included in Git and can be recreated locally.

## Raw data acquisition

```bash
python3 scripts/fetch_data.py
```

The script retrieves the five selected parks from the NPS parks API and downloads an explicit initial set of 23 official hiking pages. Existing nonempty snapshots are skipped by default. Use `--refresh` to explicitly replace snapshots, or `--skip-api` to retrieve only public hiking webpages. A failed request or basic response validation does not overwrite the existing data. The process returns a nonzero exit code when any configured source fails.

The response bodies are saved under `data/raw/`, with source URLs and UTC retrieval timestamps in `data/raw/manifest.json`. Older manually downloaded snapshots have an unknown timestamp unless refreshed. Basic response validation does not establish that each webpage contains all desired trail fields.

```bash
python3 -m pytest -q
```

The initial tests use mock responses and temporary files; they do not require API access. Full trail detail-page coverage, dynamically loaded hiking lists, data cleaning, and the final planning algorithm are outside this initial downloader.

## Supplementary raw data acquisition

After downloading the initial hiking webpages, run this command from the repository root:

```bash
python3 -m scripts.fetch_supplementary
```

This separate stage discovers Yellowstone's linked activity pages from saved regional HTML. It also reads the public NPS search query configurations embedded in the Zion Canyon, Kolob Canyons, and Great Smoky Mountains webpages, saves their JSON responses, and attempts to download the returned official activity pages. It does not require an API key for these public webpages or search requests.

Results are saved under each park's `details/` and (where applicable) `listings/` directories. The existing manifest is extended. Existing snapshots are skipped by default; `--refresh` explicitly replaces them. An unfamiliar listing response or a discrepancy in the number of returned records is reported as a failure, and any valid JSON response remains available for inspection. The NPS search endpoint is separate from the documented NPS Data API. Its response format was verified against the five committed listing snapshots; future availability and format are not guaranteed.

Run the offline checks using `python3 -m pytest -q`. They do not establish live endpoint availability or trail field completeness.

## Raw data inspection

To regenerate the inspection reports from the committed snapshots without downloading data again:

```bash
python3 -m scripts.inspect_data
```

This generates `data/inspection/coverage.json` (field coverage counts) and `data/inspection/records.csv` (source-record evidence). These files are excluded from Git and do not need to be supplied separately. Inspection results are preliminary and are not a cleaned trail database.

## Data preprocessing

Generate the standardized database from the committed raw snapshots:

```bash
python3 -m scripts.preprocess_data
python3 -m pytest -q
```

No API key, network requests, or saved inspection reports are needed. The preprocessor invokes the inspector directly and writes:

- `data/processed/parks.json`: selected park metadata.
- `data/processed/trails.json`: complete hiking activities with unique IDs, mutual-exclusion group IDs, miles, difficulty, Average and Pessimistic durations in minutes, source/estimation indicators, snapshot access status, and source provenance.
- `data/processed/preprocessing_report.json`: activity counts and excluded source records with reasons.

The preprocessor uses general field parsing plus named, snapshot-specific rules for ambiguous route variants. It prioritizes explicit distances and imperial units, excludes records without a reliable complete-activity distance, and merges reviewed duplicate sources. An official time range gives its mean and upper bound; missing or inapplicable times are estimated using the agreed distance/difficulty speed model. Unknown difficulty is retained and uses Normal speed for calculation. The minute values are not discretized here: rounding each activity upward to a half-hour slot belongs to the planner.

The database is a demo, not a live hiking or safety advisory. Source access statements are snapshots; Unknown does not establish that an activity is open. Named exceptions and known duplicate/group relationships are specific to the currently committed sources and must be reviewed if the raw data is refreshed. Distance ranges without identifiable complete routes and partial-route distances are excluded rather than invented. The preprocessing report should be reviewed before the processed database is used by the planner. The exertion model and recommendation algorithm are not yet implemented.


## Nationwide National Park catalog

The original five-park dataset (198 activities) is a frozen pilot for testing the data acquisition and preprocessing workflow. The final dataset targets every formally designated U.S. National Park, not every NPS-managed site.

Run from the repository root:

```bash
python3 -m scripts.fetch_national_parks
python3 -m pytest -q
```

The first command uses the same local `NPS_API_KEY` described above. It retrieves the official NPS National Park System roster and all pages of the parks API, validates the roster count and pagination, and matches park codes. It does not hardcode the number of National Parks. Shared administrative codes (such as Sequoia and Kings Canyon) are preserved and explicitly reported. The initial metadata-only output is separate from the pilot:

```text
data/nationwide/
├── raw/
│   ├── national_park_system.html
│   ├── parks_pages/
│   └── manifest.json
└── processed/
    ├── parks.json
    └── park_coverage.json
```

Subsequent runs reuse the completed raw batch offline. Use `--refresh` to request a fresh official roster and API batch. If roster extraction or API coverage fails, the command reports an error rather than silently omitting official parks. The national catalog contains one record per unique NPS administrative code; the coverage report separately lists each formally designated park name and its code. Nationwide hiking source discovery and standardized trail records have not yet been implemented. Do not treat this catalog as a complete hiking database. The existing pilot commands and paths are unchanged.
