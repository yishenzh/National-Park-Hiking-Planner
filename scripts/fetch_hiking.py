"""Acquire reviewed hiking pages, listings, and activity details.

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
from scripts.download_utils import fetch_html, save_manifest, save_snapshot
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


def run(refresh=False, raw_dir=RAW_DIR, parks=None):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Replace existing supplementary snapshots.")
    parser.add_argument("--parks", nargs="+", help="Limit acquisition to selected park codes.")
    args = parser.parse_args()
    try:
        return run(refresh=args.refresh, parks=args.parks)
    except (OSError, ValueError) as error:
        print(f"Supplementary acquisition could not start: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
