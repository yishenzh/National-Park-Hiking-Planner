"""Bounded, source-preserving discovery of candidate hiking pages.

The crawler does not infer trail lengths, eligibility, or geographic identity.
Only official NPS HTML and the existing supported Solr listing format are used.
"""
from collections import deque
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit

import requests

from scripts.config import REQUEST_DELAY, TIMEOUT
from scripts.download_utils import save_snapshot, save_manifest

HOSTS = {"www.nps.gov", "home.nps.gov", "nps.gov"}
BASE = "https://www.nps.gov"
HIKING = re.compile(r"\b(?:hik(?:e|es|ing)|trail(?:s|head|heads)?|walk(?:s|ing)?|boardwalks?)\b", re.I)
EXCLUDE = re.compile(r"\b(?:trail conditions?|trail closures?|trail safety|hiking safety|hike safely|winter safety|backcountry permits?|trail etiquette|trail maintenance|volunteer|bik(?:e|ing)|horseback|equestrian|snowmobil(?:e|ing))\b", re.I)
GATEWAYS = {"index.htm", "planyourvisit.htm", "thingstodo.htm", "things-to-do.htm",
            "placestogo.htm", "places-to-go.htm", "outdooractivities.htm", "outdoor-activities.htm",
            "activities.htm"}
MAX_DEPTH = 4
MAX_PAGES = 35
MAX_DETAILS = 150
MAX_LISTINGS = 30


def official_url(value, base=BASE + "/"):
    """Canonicalize NPS HTML links; discard queries, fragments and other hosts."""
    if not value or not isinstance(value, str):
        return None
    try:
        parts = urlsplit(urljoin(base, value))
        if (parts.scheme != "https" or parts.hostname not in HOSTS
                or parts.username or parts.password or parts.port is not None):
            return None
    except ValueError:
        return None
    path = parts.path
    if not re.fullmatch(r"/[A-Za-z0-9_/-]+(?:\.htm[l]?)?", path):
        return None
    if not path.endswith((".htm", ".html")):
        if re.fullmatch(r"/[a-z0-9]{4}/?", path):
            path = path.rstrip("/") + "/index.htm"
        else:
            return None
    return BASE + path


def classify(url, label, park, hiking_context=False):
    """Classify a link as a park gateway, candidate guide, or activity detail."""
    if url is None:
        return None
    path = urlsplit(url).path
    name = Path(path).stem.replace("-", " ").replace("_", " ")
    words = label + " " + name
    if EXCLUDE.search(words):
        return None
    if re.fullmatch(r"/thingstodo/[A-Za-z0-9_-]+\.htm", path):
        return "detail" if hiking_context or HIKING.search(words) else None
    if path.startswith("/tripideas/"):
        return "guide" if HIKING.search(words) else None
    if not path.startswith("/" + park + "/"):
        return None
    if Path(path).name in GATEWAYS:
        return "gateway"
    if HIKING.search(words) and path.startswith("/" + park + "/planyourvisit/"):
        return "guide"
    return None


class Links(HTMLParser):
    """Collect link text (including nested spans and image alt text)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active = None
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.active = [attrs.get("href"), [attrs.get("title") or "", attrs.get("aria-label") or ""]]
        elif tag == "img" and self.active is not None:
            self.active[1].append(attrs.get("alt") or "")

    def handle_data(self, data):
        if self.active is not None:
            self.active[1].append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.active is not None:
            href, words = self.active
            self.links.append((href, " ".join(words)))
            self.active = None


def discover_links(html, page_url, park, hiking_context=False):
    parser = Links()
    parser.feed(html)
    result = {}
    for href, text in parser.links:
        url = official_url(href, page_url)
        kind = classify(url, text, park, hiking_context)
        if kind:
            result[url] = kind
    return sorted(result.items(), key=lambda item: ({"guide": 0, "detail": 1, "gateway": 2}[item[1]], item[0]))


def bounded_fetch(session, url, is_json=False, park=None):
    """Follow at most three safe redirects, never contacting an external host."""
    current = url
    for _ in range(4):
        try:
            response = session.get(current, timeout=TIMEOUT, allow_redirects=False)
        finally:
            time.sleep(REQUEST_DELAY)
        if response.status_code in (301, 302, 303, 307, 308):
            if is_json:
                raise ValueError("Unexpected listing redirect")
            target = official_url(response.headers.get("Location"), current)
            if not target:
                raise ValueError("Redirect outside approved NPS HTML scope")
            path = urlsplit(target).path
            original_path = urlsplit(url).path
            if path.startswith(("/thingstodo/", "/tripideas/")):
                if path != original_path:
                    raise ValueError("Redirect changed shared activity or trip-idea identity")
            elif not park or not path.startswith("/" + park + "/"):
                raise ValueError("Redirect changed park identity")
            # Preserve the redirect host for NPS home/www aliases.
            absolute = urlsplit(urljoin(current, response.headers["Location"]))
            current = "https://" + absolute.hostname + path
            continue
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Unexpected HTTP status")
        if is_json:
            if not isinstance(json.loads(response.content), dict):
                raise ValueError("Expected listing JSON object")
        elif ("text/html" not in response.headers.get("Content-Type", "").lower()
              or b"<html" not in response.content.lower()):
            raise ValueError("Expected an HTML page")
        return response.content
    raise ValueError("Too many redirects")


def page_path(park, url):
    """Use deterministic filenames; hashes avoid unrelated basename collisions."""
    name = Path(urlsplit(url).path).stem
    digest = sha256(url.encode()).hexdigest()[:12]
    return Path("hiking") / park / "discovery" / f"{name}-{digest}.html"


def discover_park(session, raw_dir, manifest, park, home_url, listing_queries,
                  listing_links, refresh=False, discover_only=False,
                  max_pages=MAX_PAGES, max_details=MAX_DETAILS, max_listings=MAX_LISTINGS):
    """Search one park; persist snapshots and report gaps, bounds, and errors."""
    start = official_url(home_url)
    if not start or not urlsplit(start).path.startswith("/" + park + "/"):
        raise ValueError("Catalog URL does not match park code")
    queue = deque([(start, "gateway", 0)])
    queued = {start}
    details = {}
    guide_urls, gateway_urls, listing_urls, failures = [], [], [], []
    depth_limited = 0
    listing_limited = 0
    listing_attempts = 0
    page_attempts = 0
    detail_attempts = 0
    detail_saved = []

    def acquire(path, url, is_json=False):
        save_snapshot(raw_dir, path, url,
                      lambda: bounded_fetch(session, url, is_json, park),
                      manifest, refresh)
        save_manifest(raw_dir, manifest)
        return (raw_dir / path).read_bytes()

    def failure(url, stage, error):
        failures.append({"url": url, "stage": stage,
                         "error": f"{type(error).__name__}: {error}"})
        print(f"FAILED {park} {stage}: {url}: {error}")

    def add_detail(url, parent):
        details.setdefault(url, parent)

    while queue and page_attempts < max_pages:
        url, kind, depth = queue.popleft()
        page_attempts += 1
        try:
            html = acquire(page_path(park, url), url).decode("utf-8")
        except (requests.RequestException, OSError, ValueError, TypeError) as error:
            failure(url, "page", error)
            continue
        if kind == "guide":
            guide_urls.append(url)
        else:
            gateway_urls.append(url)

        for target, target_kind in discover_links(html, url, park, kind == "guide"):
            if target_kind == "detail":
                add_detail(target, url)
            elif target not in queued:
                queued.add(target)
                if depth >= MAX_DEPTH:
                    depth_limited += 1
                else:
                    queue.append((target, target_kind, depth + 1))

        # Only parse dynamic listings from hiking-specific guides, not general
        # things-to-do gateways that may list boating, museums, or other activities.
        if kind != "guide":
            continue
        try:
            queries = listing_queries(html)
        except (ValueError, TypeError) as error:
            failure(url, "listing_discovery", error)
            continue
        for listing_url, expected in queries:
            if listing_url in listing_urls:
                continue
            if listing_attempts >= max_listings:
                listing_limited += 1
                continue
            listing_attempts += 1
            digest = sha256(listing_url.encode()).hexdigest()[:16]
            # Candidate listing snapshots are separate from the pilot parser's
            # reviewed listings until national inspection is extended.
            path = Path("hiking") / park / "discovery" / f"listing-{digest}.json"
            try:
                content = acquire(path, listing_url, True)
                links = listing_links(content, expected)
                listing_urls.append(listing_url)
                for target in links:
                    add_detail(target, url)
            except (requests.RequestException, OSError, ValueError, TypeError) as error:
                failure(listing_url, "listing", error)

    if not discover_only:
        for url in sorted(details)[:max_details]:
            detail_attempts += 1
            # Store separately so the pilot-normalization regression remains
            # stable and unreviewed candidates do not become accepted trails.
            path = Path("hiking") / park / "candidate_details" / Path(urlsplit(url).path).name
            try:
                acquire(path, url)
                detail_saved.append(url)
            except (requests.RequestException, OSError, ValueError, TypeError) as error:
                failure(url, "detail", error)

    limits = {"queued_pages_remaining": len(queue), "depth_skipped": depth_limited,
              "listings_skipped": listing_limited,
              "details_over_limit": max(0, len(details) - max_details)}
    if failures or any(limits.values()):
        status = "partial"
    elif not guide_urls and not details:
        status = "no_candidates_found"
    elif discover_only:
        status = "discovered"
    else:
        status = "candidates_acquired"
    return {"status": status, "page_attempts": page_attempts,
            "gateway_pages": gateway_urls, "guide_pages": guide_urls,
            "listing_urls": listing_urls, "listing_attempts": listing_attempts,
            "detail_candidates": [{"url": url, "discovered_from": details[url]} for url in sorted(details)],
            "detail_attempts": detail_attempts, "detail_snapshots": detail_saved,
            "limits": limits, "failures": failures}
