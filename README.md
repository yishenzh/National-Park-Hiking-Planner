# National-Park-Hiking-Planner
SI507 2026FA Final Project

## Raw data acquisition

Run these commands from the repository root in WSL (Python 3.10 or later).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Keep the NPS API key in a local `.env` file using the setting `NPS_API_KEY`. Never commit the real key.

```bash
python scripts/fetch_data.py
```

The script retrieves the five selected parks from the NPS parks API and downloads an explicit initial set of 23 official hiking pages. Existing nonempty snapshots are skipped by default. Use `--refresh` to explicitly replace snapshots, or `--skip-api` to retrieve only public hiking webpages. A failed request or basic response validation does not overwrite the existing data. The process returns a nonzero exit code when any configured source fails.

The response bodies are saved under `data/raw/`, with source URLs and UTC retrieval timestamps in `data/raw/manifest.json`. Older manually downloaded snapshots have an unknown timestamp unless refreshed. Basic response validation does not establish that each webpage contains all desired trail fields.

```bash
python -m pytest -q
```

The initial tests use mock responses and temporary files; they do not require API access. Full trail detail-page coverage, dynamically loaded hiking lists, data cleaning, and the final planning algorithm are outside this initial downloader.

## Supplementary raw data acquisition

After downloading the initial hiking webpages, run this command from the repository root:

```bash
python3 -m scripts.fetch_supplementary
```

This separate stage discovers Yellowstone's linked activity pages from saved regional HTML. It also reads the public NPS search query configurations embedded in the Zion Canyon, Kolob Canyons, and Great Smoky Mountains webpages, saves their JSON responses, and attempts to download the returned official activity pages. It does not require an API key for these public webpages or search requests.

Results are saved under each park's `details/` and (where applicable) `listings/` directories. The existing manifest is extended. Existing snapshots are skipped by default; `--refresh` explicitly replaces them. An unfamiliar listing response or a discrepancy in the number of returned records is reported as a failure, and any valid JSON response remains available for inspection. The NPS search endpoint is not the documented NPS Data API and its live response format has not yet been verified.

Run the offline checks using `python3 -m pytest -q`. They do not establish live endpoint availability or trail field completeness.
