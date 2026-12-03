"""Bounded, source-preserving discovery of candidate hiking pages.

The crawler does not infer trail lengths, eligibility, or geographic identity.
Only official NPS HTML and validated Solr listing queries are used.
"""
from collections import deque
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

import requests

from scripts.config import REQUEST_DELAY, TIMEOUT
from scripts.download_utils import save_snapshot, save_manifest

HOSTS = {"www.nps.gov", "home.nps.gov", "nps.gov"}
BASE = "https://www.nps.gov"
HIKING = re.compile(r"\b(?:hik(?:e|es|ing)|trail(?:s|head|heads)?|walk(?:s|ing)?|boardwalks?)\b", re.I)
EXCLUDE = re.compile(r"\b(?:trail conditions?|trail closures?|trail safety|hiking safety|hike safely|winter safety|backcountry permits?|trail etiquette|trail maintenance|volunteer|bik(?:e|ing)|horseback|equestrian|snowmobil(?:e|ing))\b", re.I)
GATEWAYS = {"index.htm", "planyourvisit.htm", "thingstodo.htm", "things-to-do.htm", "things2do.htm",
            "placestogo.htm", "places-to-go.htm", "outdooractivities.htm", "outdoor-activities.htm",
            "activities.htm"}
MAX_DEPTH = 4
MAX_PAGES = 35
MAX_DETAILS = 150
MAX_LISTINGS = 30
LISTING_PAGE_SIZE = 50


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
    if EXCLUDE.search(words) or re.search(r"\b(?:safety|permits?|closures?|regulations?|conditions?)\b", name, re.I):
        return None
    if re.fullmatch(r"/(?:thingstodo|places|articles)/[A-Za-z0-9_-]+\.htm", path):
        return "detail" if hiking_context or HIKING.search(words) else None
    if path.startswith("/tripideas/"):
        return "guide" if HIKING.search(words) else None
    if not path.startswith("/" + park + "/"):
        return None
    relative = path.removeprefix("/" + park + "/")
    if relative == "index.htm" or (
        relative.startswith("planyourvisit/") and relative.count("/") == 1
        and Path(relative).name in GATEWAYS
    ):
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
            if path.startswith(("/thingstodo/", "/tripideas/", "/places/", "/articles/")):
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



def listing_specs(html, park):
    """Yield independently validated query specifications or a diagnostic.

    Support explicit page-ID lists and site-scoped hiking-tag filters.
    Never execute embedded JavaScript or send unrestricted wildcard searches.
    Preserve repeated fq values and the source field selection.
    """
    pattern = r'\bsearchURLReady\s*:\s*("(?:\\.|[^"\\])*")'
    for match in re.finditer(pattern, html):
        try:
            original = json.loads(match.group(1))
            parts = urlsplit(original)
            if parts.scheme or parts.netloc or parts.path != "/solr/" or parts.fragment:
                raise ValueError("Unexpected listing endpoint.")
            pairs = parse_qsl(parts.query, keep_blank_values=True)
            q = [value for key, value in pairs if key == "q"]
            if len(q) != 1:
                raise ValueError("Expected one Solr q parameter.")
            ids = re.fullmatch(r"csPageID:\((\d+\^\d+(?: OR \d+\^\d+)*)\)", q[0])
            if ids:
                expected = len(set(ids.group(1).split(" OR ")))
            elif q[0] == "*":
                filters = " AND ".join(value for key, value in pairs if key == "fq")
                # Require positive site restriction and hiking tags; reject
                # other sites and ambiguous negated site constraints.
                sites = re.findall(r'(?<![\w-])Sites_Codes_Item\s*:\s*"([a-z0-9]+)"', filters, re.I)
                all_sites = re.findall(r'\bSites_Codes_Item\s*:', filters, re.I)
                tags = re.findall(r'\bTags_Item\s*:\s*"([^"]+)"', filters, re.I)
                if not sites or set(sites) != {park} or len(sites) != len(all_sites):
                    raise ValueError("Wildcard listing is not explicitly scoped to this park.")
                if not tags or not any(HIKING.search(tag) for tag in tags):
                    raise ValueError("Wildcard listing lacks a hiking-related tag.")
                # Only accept the observed constrained form: site term as
                # its own AND clause (not inside an OR or negation).
                site_clause = re.compile(r'(?:^|\sAND\s)Sites_Codes_Item\s*:\s*"' + re.escape(park) + r'"(?=\sAND\s|$)', re.I)
                if not site_clause.search(filters):
                    raise ValueError("Wildcard listing site restriction is ambiguous.")
                expected = None
            else:
                raise ValueError("Unsupported listing query format.")
            allowed = {"q", "fq", "fl", "defType", "sort"}
            if any(key not in allowed | {"start", "rows", "wt"} for key, _ in pairs):
                raise ValueError("Unexpected Solr parameter.")
            pairs = [(key, value) for key, value in pairs if key in allowed]
            fields = [value for key, value in pairs if key == "fl"]
            if len(fields) != 1 or "PageURL" not in fields[0].split(","):
                raise ValueError("Listing does not request PageURL.")
            yield (pairs, expected, None)
        except (ValueError, TypeError) as error:
            yield (None, None, str(error))


def listing_page_url(pairs, start):
    """Create one deterministic paginated public Solr request."""
    return BASE + "/solr/?" + urlencode(pairs + [
        ("start", str(start)), ("rows", str(LISTING_PAGE_SIZE)), ("wt", "json")])


def parse_listing_page(content, start, park):
    """Return total, number of raw docs, candidate URLs, and rejected URLs."""
    try:
        response = json.loads(content)["response"]
        total = int(response["numFound"])
        actual_start = int(response["start"])
        docs = response["docs"]
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Malformed Solr response or pagination metadata.") from error
    if (not isinstance(docs, list) or actual_start != start or total < 0
            or len(docs) > LISTING_PAGE_SIZE or start + len(docs) > total
            or (start < total and not docs)):
        raise ValueError("Inconsistent or incomplete Solr page.")
    urls, rejected = [], []
    for doc in docs:
        value = doc.get("PageURL") if isinstance(doc, dict) else None
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        url = official_url(value)
        path = urlsplit(url).path if url else ""
        if url and (re.fullmatch(r"/(?:thingstodo|places|articles)/[A-Za-z0-9_-]+\.htm", path)
                    or path.startswith("/" + park + "/planyourvisit/")):
            urls.append(url)
        else:
            rejected.append(value)
    return total, len(docs), urls, rejected


def detail_path(park, url):
    """Avoid collisions between Place, Article, and Things To Do pages."""
    path = urlsplit(url).path
    name = Path(path).name
    if not path.startswith("/thingstodo/"):
        name = path.strip("/").replace("/", "--")
    return Path("hiking") / park / "candidate_details" / name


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
    listing_reports = []
    seen_queries = set()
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
        for pairs, expected, error in listing_specs(html, park):
            if error:
                failure(url, "listing_discovery", ValueError(error))
                continue
            key = tuple(pairs)
            if key in seen_queries:
                continue
            seen_queries.add(key)
            offset, total = 0, None
            accepted, rejected, pages = [], [], []
            complete = False
            while total is None or offset < total:
                if listing_attempts >= max_listings:
                    listing_limited += 1
                    break
                listing_attempts += 1
                listing_url = listing_page_url(pairs, offset)
                digest = sha256(listing_url.encode()).hexdigest()[:16]
                path = Path("hiking") / park / "discovery" / f"listing-{digest}.json"
                try:
                    content = acquire(path, listing_url, True)
                    page_total, count, links, skipped = parse_listing_page(content, offset, park)
                    if total is not None and total != page_total:
                        raise ValueError("Listing total changed during pagination.")
                    total = page_total
                    if expected is not None and total != expected:
                        raise ValueError(f"Expected {expected} configured page IDs; found {total}.")
                    listing_urls.append(listing_url)
                    pages.append(listing_url)
                    accepted.extend(links)
                    rejected.extend(skipped)
                    for target in links:
                        add_detail(target, url)
                    offset += count
                    if offset == total:
                        complete = True
                except (requests.RequestException, OSError, ValueError, TypeError) as error:
                    failure(listing_url, "listing", error)
                    break
            if rejected:
                failure(url, "listing_urls", ValueError(f"{len(rejected)} unsupported result URLs"))
            if complete and len(set(accepted)) != len(accepted):
                failure(url, "listing_urls", ValueError("Duplicate result URLs within a listing"))
            listing_reports.append({"source_guide": url, "expected_ids": expected,
                                    "num_found": total, "docs_read": offset,
                                    "complete": complete, "pages": pages,
                                    "candidate_count": len(set(accepted)), "rejected_urls": rejected})

    if not discover_only:
        for url in sorted(details)[:max_details]:
            detail_attempts += 1
            # Store separately so the pilot-normalization regression remains
            # stable and unreviewed candidates do not become accepted trails.
            path = detail_path(park, url)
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
            "listings": listing_reports,
            "detail_candidates": [{"url": url, "discovered_from": details[url]} for url in sorted(details)],
            "detail_attempts": detail_attempts, "detail_snapshots": detail_saved,
            "limits": limits, "failures": failures}
