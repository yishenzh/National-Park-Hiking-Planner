"""Acquire reviewed pilot sources and discover nationwide hiking candidates.

Run from the repository root: python3 -m scripts.fetch_hiking
No hiking attributes are normalized or estimated here.
"""

import argparse
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

import requests

from scripts.config import RAW_DIR, PROCESSED_DIR, REQUEST_DELAY, TIMEOUT, PILOT_CODES
from scripts.download_utils import fetch_html, save_manifest, save_snapshot, write_atomic
from scripts.hiking_discovery import discover_park, MAX_PAGES, MAX_DETAILS, MAX_LISTINGS
from scripts.pilot_sources import HIKING_PAGES

NPS_BASE = "https://www.nps.gov"
YELLOWSTONE_REGIONS = (
    "canyon", "lake", "madison", "mammoth", "old_faithful", "tower", "grant"
)
DYNAMIC_LISTINGS = {
    "zion/zion_canyon.html": ("easy", "moderate", "strenuous"),
    "zion/kolob_canyons.html": ("kolob_canyons",),
    "grsm/day_hikes.html": ("day_hikes",),
}


def activity_url(value):
    """Accept only official NPS Things To Do detail-page URLs."""
    if not isinstance(value, str):
        raise ValueError("Activity URL is not a string.")
    url = urlsplit(urljoin(NPS_BASE + "/", value))
    if (url.scheme != "https" or url.netloc not in ("www.nps.gov", "nps.gov", "home.nps.gov")
            or not re.fullmatch(r"/thingstodo/[A-Za-z0-9_-]+\.htm", url.path)):
        raise ValueError("Unexpected activity URL: " + value)
    return NPS_BASE + url.path


class ActivityLinks(HTMLParser):
    """Discover detail links only from the static activity-card title elements."""

    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if (tag == "a" and "ListingResults-titleLink" in
                (attributes.get("class") or "").split()):
            self.links.append(activity_url(attributes.get("href")))


def discover_static_links(html):
    """Return unique official activity links, preserving source order."""
    parser = ActivityLinks()
    parser.feed(html)
    return list(dict.fromkeys(parser.links))


def discover_listing_queries(html):
    """Read the public searchURLReady strings embedded in NPS listing scripts.

    Return (request URL, number of configured page IDs) for each listing.
    Request every configured ID at once; the inspected lists have at most 39.
    Never execute the embedded JavaScript.
    """
    result = []
    pattern = r'\bsearchURLReady\s*:\s*("(?:\\.|[^"\\])*")'
    for match in re.finditer(pattern, html):
        raw_url = json.loads(match.group(1))
        parts = urlsplit(raw_url)
        if parts.scheme or parts.netloc or parts.path != "/solr/":
            raise ValueError("Unexpected listing endpoint.")
        params = dict(parse_qsl(parts.query, keep_blank_values=True))
        query = params.get("q", "")
        ids = re.fullmatch(r"csPageID:\((\d+\^\d+(?: OR \d+\^\d+)*)\)", query)
        if not ids:
            raise ValueError("Unexpected listing page-ID query.")
        count = len(ids.group(1).split(" OR "))
        if count > 100:
            raise ValueError("Listing exceeds the supported acquisition limit.")
        params.update({"rows": str(count), "start": "0", "wt": "json"})
        result.append((NPS_BASE + "/solr/?" + urlencode(params), count))
    return result


def fetch_listing(session, url):
    """Download and preserve a valid JSON response without rewriting its fields."""
    response = session.get(url, timeout=TIMEOUT,
                           headers={"Accept": "application/json"})
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError("Unexpected search response status.")
    if not isinstance(json.loads(response.content), dict):
        raise ValueError("Expected a JSON object from the listing endpoint.")
    return response.content


def listing_links(content, expected_count):
    """Validate the Solr response and discover detail URLs.

    The expected standard shape is response.docs. An unfamiliar response
    or incomplete result is reported rather than silently treated as empty.
    """
    payload = json.loads(content)
    response = payload.get("response") if isinstance(payload, dict) else None
    docs = response.get("docs") if isinstance(response, dict) else None
    if not isinstance(docs, list):
        raise ValueError("Unrecognized listing JSON structure; inspect the saved response.")
    links = []
    for doc in docs:
        if not isinstance(doc, dict):
            raise ValueError("Unexpected listing record.")
        value = doc.get("PageURL")
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        links.append(activity_url(value))
    links = list(dict.fromkeys(links))
    if len(links) != expected_count or response.get("numFound", expected_count) != expected_count:
        raise ValueError(
            f"Expected {expected_count} configured activities; found {len(links)} unique links. "
            "Inspect the saved listing before treating it as complete."
        )
    return links


def run_pilot(refresh=False, raw_dir=RAW_DIR, parks=None):
    """Acquire supplementary sources, preserving failures for student review."""
    manifest_path = raw_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    if not isinstance(manifest, dict):
        raise ValueError("Expected a manifest JSON object.")
    if parks is None:
        catalog_path = raw_dir.parent / "processed" / "parks.json"
        if not catalog_path.exists():
            raise ValueError("Run fetch_parks first, or specify --parks for pilot acquisition.")
        parks = [entry["park_code"] for entry in json.loads(catalog_path.read_text(encoding="utf-8"))]
    parks = set(parks)
    unsupported = sorted(parks - set(HIKING_PAGES))
    if unsupported:
        print("No reviewed acquisition adapters yet:", ", ".join(unsupported))
    failures = len(unsupported)
    targets = {code: [] for code in ("yell", "zion", "grsm") if code in parks}

    def failed(label, error):
        nonlocal failures
        failures += 1
        print(f"FAILED {label}: {error}")

    with requests.Session() as session:
        session.headers["User-Agent"] = "NationalParkHikingPlanner/0.1 (academic project)"

        def acquire(relative_path, url, fetch):
            def download():
                try:
                    return fetch(session, url)
                finally:
                    time.sleep(REQUEST_DELAY)
            relative_path = Path("hiking") / relative_path
            save_snapshot(raw_dir, relative_path, url, download, manifest, refresh)
            save_manifest(raw_dir, manifest)
            return (raw_dir / relative_path).read_bytes()

        for park in sorted(parks & set(HIKING_PAGES)):
            for name, url in HIKING_PAGES[park].items():
                path = Path(park) / (name + ".html")
                try:
                    acquire(path, url, fetch_html)
                except (requests.RequestException, OSError, ValueError, TypeError) as error:
                    failed(path, error)

        for region in YELLOWSTONE_REGIONS if "yell" in parks else ():
            path = Path("yell") / (region + ".html")
            try:
                links = discover_static_links((raw_dir / "hiking" / path).read_text(encoding="utf-8"))
                if not links:
                    raise ValueError("No activity title links found.")
                targets["yell"].extend(links)
                print(f"FOUND {len(links)} activity links in {path}")
            except (OSError, ValueError, TypeError) as error:
                failed(path, error)

        for source, names in DYNAMIC_LISTINGS.items():
            if source.split("/")[0] not in parks:
                continue
            try:
                queries = discover_listing_queries((raw_dir / "hiking" / source).read_text(encoding="utf-8"))
                if len(queries) != len(names):
                    raise ValueError("Unexpected number of listing configurations.")
            except (OSError, ValueError, TypeError) as error:
                failed(source, error)
                continue
            park = source.split("/")[0]
            for name, (url, expected) in zip(names, queries):
                path = Path(park) / "listings" / (name + ".json")
                try:
                    content = acquire(path, url, fetch_listing)
                    links = listing_links(content, expected)
                    targets[park].extend(links)
                    print(f"FOUND {len(links)} activity links in {path}")
                except (requests.RequestException, OSError, ValueError, TypeError) as error:
                    failed(path, error)

        for park, links in targets.items():
            unique = list(dict.fromkeys(links))
            print(f"{park}: {len(unique)} unique detail-page targets")
            for url in unique:
                path = Path(park) / "details" / Path(urlsplit(url).path).name
                try:
                    acquire(path, url, fetch_html)
                except (requests.RequestException, OSError, ValueError, TypeError) as error:
                    failed(path, error)

    print(f"Supplementary acquisition finished: {failures} failed source(s).")
    return 1 if failures else 0


def run(refresh=False, raw_dir=RAW_DIR, parks=None, discover_only=False,
        max_pages=MAX_PAGES, max_details=MAX_DETAILS, max_listings=MAX_LISTINGS):
    """Use the formal catalog as the scope; preserve reviewed pilot adapters."""
    catalog_path = raw_dir.parent / "processed" / "parks.json"
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        index = {p["park_code"]: p for p in catalog}
        if len(index) != len(catalog):
            raise ValueError("Duplicate park catalog codes")
    elif parks and set(parks) <= set(PILOT_CODES):
        index = {code: {"source_url": NPS_BASE + "/" + code + "/index.htm"} for code in PILOT_CODES}
    else:
        raise ValueError("Run fetch_parks before nationwide hiking acquisition.")
    requested = sorted(set(parks) if parks else set(index))
    unknown = set(requested) - set(index)
    if unknown:
        raise ValueError("Unknown park codes: " + ", ".join(sorted(unknown)))
    if not requested:
        raise ValueError("Empty park catalog.")
    if min(max_pages, max_details, max_listings) < 1:
        raise ValueError("Acquisition limits must be positive.")
    report_path = raw_dir.parent / "reports" / (
        "hiking_acquisition.json" if parks is None else "hiking_acquisition_selected.json")
    report = {
        "definition": "Candidate source acquisition only; not validated trail coverage.",
        "mode": "discover_only" if discover_only else "acquire",
        "requested_park_codes": requested,
        "limits_per_park": {"pages": max_pages, "details": max_details, "listings": max_listings},
        "parks": {},
    }

    def checkpoint():
        statuses = {}
        for info in report["parks"].values():
            status = info["status"]
            statuses[status] = statuses.get(status, 0) + 1
        report["summary"] = statuses
        report["processed_park_codes"] = len(report["parks"])
        write_atomic(report_path, (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    checkpoint()
    with requests.Session() as session:
        session.headers["User-Agent"] = "NationalParkHikingPlanner/0.1 (academic project)"
        for number, park in enumerate(requested, 1):
            print(f"\n[{number}/{len(requested)}] {park}")
            try:
                if park in HIKING_PAGES:
                    # The frozen five-park sources are already reviewed; do not
                    # expand them during this nationwide discovery experiment.
                    if discover_only:
                        result = {"status": "reviewed_pilot", "failures": []}
                    else:
                        result = {"status": "reviewed_pilot" if run_pilot(refresh, raw_dir, [park]) == 0
                                  else "partial", "failures": []}
                    result["note"] = "Existing reviewed pilot sources; no new generic crawl."
                else:
                    manifest_path = raw_dir / "manifest.json"
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
                    if not isinstance(manifest, dict):
                        raise ValueError("Expected a manifest JSON object.")
                    result = discover_park(session, raw_dir, manifest, park, index[park]["source_url"],
                                           discover_listing_queries, listing_links, refresh, discover_only,
                                           max_pages, max_details, max_listings)
            except (requests.RequestException, OSError, ValueError, TypeError, KeyError) as error:
                result = {"status": "failed", "failures": [{"stage": "park", "error": str(error)}]}
                print(f"FAILED {park}: {error}")
            report["parks"][park] = result
            checkpoint()
            print(f"{park}: {result['status']}")
    print("Park acquisition status:", report["summary"])
    print(f"Report written to {report_path}")
    return 1 if any(info["status"] in {"partial", "failed", "no_candidates_found"}
                    for info in report["parks"].values()) else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Replace existing snapshots.")
    parser.add_argument("--parks", nargs="+", help="Limit discovery to specified catalog park codes.")
    parser.add_argument("--discover-only", action="store_true", help="Save guide/listing pages without downloading candidate details.")
    parser.add_argument("--max-pages", type=int, default=MAX_PAGES, help="Maximum guide/gateway page attempts per non-pilot park.")
    parser.add_argument("--max-details", type=int, default=MAX_DETAILS, help="Maximum detail download attempts per non-pilot park.")
    parser.add_argument("--max-listings", type=int, default=MAX_LISTINGS, help="Maximum listing attempts per non-pilot park.")
    args = parser.parse_args()
    try:
        return run(refresh=args.refresh, parks=args.parks, discover_only=args.discover_only,
                   max_pages=args.max_pages, max_details=args.max_details, max_listings=args.max_listings)
    except (OSError, ValueError) as error:
        print(f"Hiking acquisition could not start: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
