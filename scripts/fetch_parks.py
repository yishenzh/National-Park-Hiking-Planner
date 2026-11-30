"""Acquire the nationwide National Park catalog, independently of the pilot.

Run from the repository root: python3 -m scripts.fetch_parks
Official roster establishes membership; the NPS parks API supplies metadata.
No hiking pages are downloaded by this stage.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode, urljoin, urlsplit

import requests
from dotenv import load_dotenv

from scripts.config import PROJECT_ROOT, DATA_DIR, PARKS_URL, TIMEOUT
from scripts.download_utils import fetch_html, write_atomic
from scripts.inspect_data import parse

ROSTER_URL = "https://www.nps.gov/aboutus/national-park-system.htm"
PAGE_SIZE = 50
HEADING = re.compile(r"National Parks\s*\(\s*(\d+)\s*\)", re.I)
DESIGNATION_HEADING = re.compile(r".+\(\s*\d+\s*\)$")
PARK_CODE = re.compile(r"[a-z0-9]{3,4}")


def park_code_from_url(url):
    """Extract an NPS administrative code from an official park URL."""
    parsed = urlsplit(urljoin(ROSTER_URL, url))
    if parsed.scheme != "https" or parsed.hostname not in {"www.nps.gov", "home.nps.gov", "nps.gov"}:
        return None
    code = parsed.path.strip("/").split("/")[0].lower()
    return code if PARK_CODE.fullmatch(code) else None


def parse_roster(content):
    """Read only the National Parks designation section, not all NPS units.

    Require the published heading count to equal the number of named entries.
    Multiple official parks can link to the same administrative code.
    """
    root = parse(content.decode("utf-8"))
    expected = None
    entries = []
    for node in root.nodes():
        if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6", "button"}:
            title = node.text()
            match = HEADING.fullmatch(title)
            if match:
                if expected is None:
                    expected = int(match.group(1))
                continue
            if expected is not None and (
                node.tag.startswith("h") or DESIGNATION_HEADING.fullmatch(title)
            ):
                break
        if expected is not None and node.tag == "a":
            name = node.text().strip()
            code = park_code_from_url(node.attrs.get("href", ""))
            if name and code:
                entries.append({"name": name, "park_code": code})
    if expected is None or expected <= 0 or len(entries) != expected:
        raise ValueError(f"Official roster count mismatch: heading={expected}, extracted={len(entries)}.")
    names = {entry["name"] for entry in entries}
    if len(names) != len(entries):
        raise ValueError("Duplicate named park in official roster.")
    return entries


def decode_page(content, start):
    """Validate the pagination metadata and record structure."""
    payload = json.loads(content)
    try:
        records = payload["data"]
        total = int(payload["total"])
        returned_start = int(payload["start"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Invalid API pagination response.") from error
    if not isinstance(records, list) or not records or returned_start != start:
        raise ValueError("Empty, malformed, or unexpected API page.")
    if total <= 0 or start + len(records) > total:
        raise ValueError("API page exceeds its reported total.")
    for record in records:
        if not isinstance(record, dict) or not PARK_CODE.fullmatch(str(record.get("parkCode", ""))):
            raise ValueError("API record has no valid park code.")
    return records, total


def collect_pages(session, api_key):
    """Retrieve all API pages without filtering by designation or fixed count."""
    if not api_key:
        raise ValueError("NPS_API_KEY is missing; configure the local .env file.")
    start, total = 0, None
    snapshots = {}
    seen = set()
    while total is None or start < total:
        params = {"start": start, "limit": PAGE_SIZE}
        response = session.get(PARKS_URL, params=params, headers={"X-Api-Key": api_key},
                               timeout=TIMEOUT, allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Unexpected parks API status.")
        records, page_total = decode_page(response.content, start)
        if total is not None and page_total != total:
            raise ValueError("API total changed during pagination; rerun acquisition.")
        total = page_total
        for record in records:
            code = record["parkCode"]
            if code in seen:
                raise ValueError(f"Duplicate API park code: {code}")
            seen.add(code)
        path = f"parks_pages/start_{start:06d}.json"
        snapshots[path] = (response.content, PARKS_URL + "?" + urlencode(params))
        start += len(records)
    return snapshots


def make_catalog(roster, pages):
    """Join official park membership to API records; fail on missing coverage."""
    index = {}
    offset, total = 0, None
    for path, content in sorted(pages.items()):
        expected_path = f"parks_pages/start_{offset:06d}.json"
        if path != expected_path:
            raise ValueError(f"Missing or unexpected API page: {path}")
        records, page_total = decode_page(content, offset)
        if total is not None and page_total != total:
            raise ValueError("Inconsistent API totals.")
        total = page_total
        for record in records:
            code = record["parkCode"]
            if code in index:
                raise ValueError(f"Duplicate API park code: {code}")
            index[code] = record
        offset += len(records)
    if not pages or offset != total:
        raise ValueError("Incomplete API pagination.")

    grouped = {}
    for entry in roster:
        grouped.setdefault(entry["park_code"], []).append(entry["name"])
    missing = sorted(set(grouped) - set(index))
    if missing:
        raise ValueError("Official roster park codes absent from API: " + ", ".join(missing))
    catalog = []
    for code, names in sorted(grouped.items()):
        record = index[code]
        for field in ("fullName", "states", "description", "url"):
            if not isinstance(record.get(field), str):
                raise ValueError(f"Missing or invalid API field {code}.{field}")
        if not record["fullName"] or park_code_from_url(record["url"]) != code:
            raise ValueError(f"Invalid API name or URL: {code}")
        catalog.append({"park_code": code, "name": record["fullName"],
                        "states": record["states"], "description": record["description"],
                        "source_url": record["url"]})
    report = {
        "official_roster_url": ROSTER_URL,
        "official_national_parks": len(roster),
        "api_records_scanned": len(index),
        "catalog_records": len(catalog),
        "official_park_membership": sorted(roster, key=lambda entry: entry["name"]),
        "shared_administrative_codes": {code: names for code, names in grouped.items() if len(names) > 1},
        "missing_api_codes": missing,
        "hiking_data_status": "not yet acquired for nationwide scope",
    }
    return catalog, report


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def run(root=DATA_DIR, refresh=False):
    """Reuse a completed raw batch by default; acquire a new batch on refresh."""
    raw = root / "raw"
    processed = root / "processed"
    reports = root / "reports"
    manifest_path = raw / "manifest.json"
    prefix = "parks/"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    if not isinstance(manifest, dict):
        raise ValueError("Expected a manifest JSON object.")
    if prefix + "national_park_system.html" in manifest and not refresh:
        roster_content = (raw / prefix / "national_park_system.html").read_bytes()
        pages = {path[len(prefix):]: (raw / path).read_bytes() for path in manifest
                 if re.fullmatch(r"parks/parks_pages/start_\d{6}\.json", path)}
        catalog, report = make_catalog(parse_roster(roster_content), pages)
    else:
        load_dotenv(PROJECT_ROOT / ".env")
        with requests.Session() as session:
            session.headers["User-Agent"] = "NationalParkHikingPlanner/0.1 (academic project)"
            roster_content = fetch_html(session, ROSTER_URL)
            roster = parse_roster(roster_content)
            snapshots = collect_pages(session, os.getenv("NPS_API_KEY"))
        pages = {path: content for path, (content, _) in snapshots.items()}
        catalog, report = make_catalog(roster, pages)
        # Validate the complete batch before replacing snapshots or catalog.
        snapshots["national_park_system.html"] = (roster_content, ROSTER_URL)
        manifest = {path: meta for path, meta in manifest.items() if not path.startswith(prefix)}
        retrieved_at = datetime.now(timezone.utc).isoformat()
        for path, (content, url) in snapshots.items():
            write_atomic(raw / prefix / path, content)
            manifest[prefix + path] = {"source_url": url, "retrieved_at": retrieved_at}
        write_atomic(manifest_path, json_bytes(manifest))
    write_atomic(processed / "parks.json", json_bytes(catalog))
    write_atomic(reports / "park_coverage.json", json_bytes(report))
    print(f"Official National Parks: {report['official_national_parks']}")
    print(f"NPS API records scanned: {report['api_records_scanned']}")
    print(f"Catalog records (unique administrative codes): {report['catalog_records']}")
    print("Shared administrative codes:", report["shared_administrative_codes"])
    print("Missing official park codes:", report["missing_api_codes"])
    print(f"Catalog written to {processed}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Retrieve fresh official roster and API pages.")
    args = parser.parse_args()
    try:
        return run(refresh=args.refresh)
    except (OSError, ValueError, requests.RequestException) as error:
        print(f"Nationwide catalog failed: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
