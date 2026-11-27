# National-Park-Hiking-Planner
SI507 2026FA Final Project

## Raw data acquisition

Run these commands from the repository root in WSL (Python 3.10 or later).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Keep the NPS API key in a local `.env` file (see `.env.example`). Never commit the real key.

```bash
python scripts/fetch_data.py
```

The script retrieves the five selected parks from the NPS parks API and downloads an explicit initial set of 23 official hiking pages. Existing nonempty snapshots are skipped by default. Use `--refresh` to explicitly replace snapshots, or `--skip-api` to retrieve only public hiking webpages. A failed request or basic response validation does not overwrite the existing data. The process returns a nonzero exit code when any configured source fails.

The response bodies are saved under `data/raw/`, with source URLs and UTC retrieval timestamps in `data/raw/manifest.json`. Older manually downloaded snapshots have an unknown timestamp unless refreshed. Basic response validation does not establish that each webpage contains all desired trail fields.

```bash
python -m pytest -q
```

The initial tests use mock responses and temporary files; they do not require API access. Full trail detail-page coverage, dynamically loaded hiking lists, data cleaning, and the final planning algorithm are outside this initial downloader.
