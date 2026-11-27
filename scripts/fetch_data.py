"""Download raw NPS park metadata and official hiking webpages.

This module does not extract trails, normalize fields, or calculate hiking costs.
Existing snapshots are kept unless --refresh is explicitly requested.
"""

import argparse
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PARK_CODES = ("yell", "yose", "mora", "zion", "grsm")
PARKS_URL = "https://developer.nps.gov/api/v1/parks"
TIMEOUT = 30
REQUEST_DELAY = 1.0

# Explicit, reviewed official URLs; no recursive crawling.
# Keys become filenames inside the corresponding park directory.
HIKING_PAGES = {
    "yell": {
        "hiking": "https://www.nps.gov/yell/planyourvisit/hiking.htm",
        "canyon": "https://www.nps.gov/tripideas/day-hikes-in-the-canyon-area.htm",
        "lake": "https://www.nps.gov/tripideas/day-hikes-in-the-lake-area.htm",
        "madison": "https://www.nps.gov/tripideas/day-hikes-in-the-madison-area.htm",
        "mammoth": "https://www.nps.gov/tripideas/day-hikes-in-the-mammoth-area.htm",
        "old_faithful": "https://www.nps.gov/tripideas/day-hikes-in-the-old-faithful-area.htm",
        "tower": "https://www.nps.gov/tripideas/day-hikes-in-the-tower-area.htm",
        "grant": "https://www.nps.gov/tripideas/day-hikes-in-the-grant-area.htm",
    },
    "yose": {
        "hiking": "https://home.nps.gov/yose/planyourvisit/hiking.htm",
        "valley": "https://home.nps.gov/yose/planyourvisit/valleyhikes.htm",
        "glacier_point": "https://home.nps.gov/yose/planyourvisit/glacierhikes.htm",
        "wawona": "https://home.nps.gov/yose/planyourvisit/wawonahikes.htm",
        "hetch_hetchy": "https://home.nps.gov/yose/planyourvisit/hetchhetchy.htm",
        "crane_flat_white_wolf": "https://home.nps.gov/yose/planyourvisit/whitewolf.htm",
        "tuolumne_meadows": "https://home.nps.gov/yose/planyourvisit/tmhikes.htm",
    },
    "mora": {
        "day_hiking": "https://www.nps.gov/mora/planyourvisit/day-hiking-at-mount-rainier.htm",
    },
    "zion": {
        "hiking": "https://www.nps.gov/zion/planyourvisit/hiking-in-zion.htm",
        "zion_canyon": "https://www.nps.gov/zion/planyourvisit/zion-canyon-trail-descriptions.htm",
        "kolob_canyons": "https://www.nps.gov/zion/planyourvisit/kolob-canyons-wilderness-hiking-trails.htm",
        "kolob_terrace": "https://www.nps.gov/zion/planyourvisit/kolob-terrace-wilderness-trail-descriptions.htm",
        "east_rim": "https://www.nps.gov/zion/planyourvisit/east-rim-wilderness-trail-descriptions.htm",
        "southwest_desert": "https://www.nps.gov/zion/planyourvisit/southwest-desert-wilderness-hiking-trails.htm",
    },
    "grsm": {
        "day_hikes": "https://www.nps.gov/grsm/planyourvisit/day-hikes.htm",
    },
}


def write_atomic(path, content):
    """Replace a file only after its complete byte content has been written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(content)
            temporary.flush()
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def validate_parks(content):
    """Require valid JSON with exactly one record for each selected park."""
    payload = json.loads(content)
    records = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(records, list) or not all(isinstance(p, dict) for p in records):
        raise ValueError("Expected a JSON object containing a data list.")
    codes = [p.get("parkCode") for p in records]
    if len(codes) != len(PARK_CODES) or set(codes) != set(PARK_CODES):
        raise ValueError("Park metadata does not match the five selected parks.")


def fetch_parks(session, api_key):
    """Return the original API response bytes after basic validation."""
    if not api_key:
        raise ValueError("NPS_API_KEY is missing; configure the local .env file.")
    response = session.get(
        PARKS_URL,
        params={"parkCode": ",".join(PARK_CODES), "limit": 50},
        headers={"X-Api-Key": api_key},
        timeout=TIMEOUT,
        allow_redirects=False,
    )
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError("Unexpected API response status.")
    validate_parks(response.content)
    return response.content


def fetch_html(session, url):
    """Return original HTML bytes, not a parsed or rewritten document."""
    response = session.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").lower()
    if response.status_code != 200 or "text/html" not in content_type:
        raise ValueError("Expected an HTTP 200 HTML response.")
    if b"<html" not in response.content.lower():
        raise ValueError("Response does not appear to contain an HTML document.")
    return response.content


def save_snapshot(raw_dir, relative_path, source_url, download, manifest, refresh):
    """Keep existing files by default; record provenance only when known.

    A failed download or validation leaves an existing snapshot untouched.
    Older manually downloaded files have an unknown retrieval timestamp.
    """
    path = raw_dir / relative_path
    key = relative_path.as_posix()
    if not refresh and path.is_file() and path.stat().st_size > 0:
        manifest.setdefault(key, {"source_url": source_url, "retrieved_at": None})
        print(f"SKIP  {key} (existing file)")
        return False

    content = download()
    write_atomic(path, content)
    manifest[key] = {
        "source_url": source_url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
    print(f"SAVED {key} ({len(content)} bytes)")
    return True


def save_manifest(raw_dir, manifest):
    """Save the source URLs and retrieval timestamps separately from raw data."""
    content = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    write_atomic(raw_dir / "manifest.json", content)


def run(refresh=False, skip_api=False, raw_dir=RAW_DIR):
    """Attempt each configured source; return 1 if any acquisition fails."""
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("NPS_API_KEY")
    manifest_path = raw_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    if not isinstance(manifest, dict):
        raise ValueError("The existing manifest must be a JSON object.")

    failures = 0
    with requests.Session() as session:
        session.headers["User-Agent"] = "NationalParkHikingPlanner/0.1 (academic project)"

        def acquire(path, url, download, is_html=False):
            nonlocal failures
            try:
                saved = save_snapshot(raw_dir, path, url, download, manifest, refresh)
                save_manifest(raw_dir, manifest)
                if is_html and saved:
                    time.sleep(REQUEST_DELAY)
            except (requests.RequestException, OSError, ValueError, TypeError) as error:
                failures += 1
                print(f"FAILED {path}: {type(error).__name__}: {error}")
                if is_html:
                    time.sleep(REQUEST_DELAY)

        if not skip_api:
            api_source = PARKS_URL + "?parkCode=" + ",".join(PARK_CODES) + "&limit=50"
            acquire(Path("parks.json"), api_source, lambda: fetch_parks(session, api_key))

        for park_code, pages in HIKING_PAGES.items():
            for name, url in pages.items():
                acquire(Path(park_code) / (name + ".html"), url,
                        lambda url=url: fetch_html(session, url), is_html=True)

    print(f"Acquisition finished: {failures} failed source(s).")
    return 1 if failures else 0


def main():
    """Parse command-line options and start acquisition."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Replace existing snapshots after validation.")
    parser.add_argument("--skip-api", action="store_true", help="Download only hiking webpages.")
    args = parser.parse_args()
    try:
        return run(refresh=args.refresh, skip_api=args.skip_api)
    except (OSError, ValueError) as error:
        print(f"Acquisition could not start: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
