"""Inspect raw NPS hiking sources; do not normalize or create Trail objects.

Run from the project root: python3 -m scripts.inspect_data
Coverage describes source records and evidence, not validated hiking activities.
"""

import argparse
import csv
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from scripts.config import PROJECT_ROOT as ROOT, RAW_DIR, REPORTS_DIR, PILOT_DIR, PILOT_CODES

PARKS = PILOT_CODES


def logical_hiking_path(path):
    """Return the park-relative portion of a raw hiking source path."""
    return path.removeprefix("hiking/")


def source_park(path):
    return logical_hiking_path(path).split("/")[0]
FIELDS = ("name", "park_code", "region", "distance", "trail_type",
          "difficulty", "elevation", "duration", "trailhead", "description", "source_url")
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
HEADINGS = {"h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | {"p", "li", "div", "br", "tr", "td", "th"}
DISTANCE = re.compile(r"\b\d[\d,.]*(?:\s*[-–]\s*\d[\d,.]*)?\s*[- ]?\s*(?:mi(?:les?)?|km|kilomet(?:er|re)s?|yards?|yds?)\b", re.I)
DURATION = re.compile(r"\b\d[\d,.]*(?:\s*[-–]\s*\d[\d,.]*)?\s*[- ]?\s*(?:hours?|hrs?|minutes?|mins?)\b", re.I)
ROUTE = re.compile(r"\b(?:round[\s-]*trip|out[\s-]+and[\s-]+back|there[\s-]+and[\s-]+back|one[\s-]+way|point[\s-]+to[\s-]+point|loop|from one end to the other|return by the same route|(?:lake|falls) & back)\b", re.I)
DIFFICULTY = re.compile(r"\b(?:easy|moderate(?:ly)?|strenuous|difficult|challenging|hard)\b", re.I)
ELEVATION = re.compile(r"\b(?:elevation (?:gain(?:/loss)?|change|loss)|ascent|climb)\b", re.I)


class Node:
    """Minimal HTML tree for the inspected NPS templates."""

    def __init__(self, tag="", attrs=()):
        self.tag = tag
        self.attrs = dict(attrs)
        self.children = []

    def nodes(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.nodes()

    def classes(self, name):
        return [n for n in self.nodes() if name in n.attrs.get("class", "").split()]

    def lines(self):
        parts = []
        def visit(node):
            for child in node.children:
                if isinstance(child, str):
                    parts.append(child)
                elif child.tag not in ("script", "style", "svg"):
                    if child.tag in BLOCKS:
                        parts.append("\n")
                    visit(child)
                    if child.tag in BLOCKS:
                        parts.append("\n")
        visit(self)
        return [" ".join(s.split()) for s in "".join(parts).splitlines() if s.strip()]

    def text(self):
        return " ".join(self.lines())


class TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, attrs))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse(html):
    parser = TreeParser()
    parser.feed(html)
    parser.close()
    return parser.root


def record(park, path, url, name, region=""):
    result = {"source_file": path, "fields": {}}
    for field, value in (("park_code", park), ("source_url", url),
                         ("name", name), ("region", region)):
        put(result, field, value)
    return result


def put(row, field, value, status="explicit"):
    """Keep original evidence; explicit structured evidence outranks prose clues."""
    value = " ".join(str(value or "").split())
    if not value:
        return
    old = row["fields"].get(field)
    if old is None or (old["status"] == "candidate" and status == "explicit"):
        row["fields"][field] = {"status": status, "evidence": value}
    elif old["status"] == status and value not in old["evidence"]:
        old["evidence"] += " | " + value


def clues(row, text):
    """Only identify possible evidence in prose, not confirmed field values."""
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        for field, pattern in (("distance", DISTANCE), ("duration", DURATION),
                               ("difficulty", DIFFICULTY), ("elevation", ELEVATION),
                               ("trail_type", ROUTE)):
            if pattern.search(sentence):
                put(row, field, sentence, "candidate")
        if re.search(r"\b(?:trailheads?|starting point|begin hike at)\b", sentence, re.I):
            put(row, "trailhead", sentence, "candidate")


def route_clue(row, value, status="candidate"):
    if ROUTE.search(value):
        put(row, "trail_type", value, status)


def labels(row, lines):
    """Recognize explicit source labels without converting units or ranges."""
    for line in lines:
        rules = (
            ("distance", r"^(?:round[\s-]*trip\s+)?(?:distance|length)(?:\s*\([^)]*\))?\s*:?\s+"),
            ("duration", r"^(?:estimated hiking time|time|duration)\s*:?\s+"),
            ("elevation", r"^elevation (?:gain(?:/loss)?|change|loss)\s*:?\s+"),
            ("difficulty", r"^difficulty\s*:?\s+"),
            ("trailhead", r"^(?:trailhead(?:s| location)?|starting point|parking & trailhead)\s*:?\s+"),
        )
        for field, pattern in rules:
            match = re.match(pattern, line, re.I)
            if match:
                value = line[match.end():].strip()
                if field == "distance" and not DISTANCE.search(value):
                    continue
                if field == "duration" and not DURATION.search(value):
                    continue
                put(row, field, line)
                if field == "distance":
                    route_clue(row, line, "explicit")
                break


def first_text(node, cls):
    matches = node.classes(cls)
    return matches[0].text() if matches else ""


def detail_record(park, path, url, root, listing, region):
    headings = [n for n in root.nodes() if n.tag == "h1"]
    name = headings[0].text() if headings else listing.get("Title", "")
    row = record(park, path, url, name, region)
    metadata = root.classes("ThingsToDo__Metadata")
    if not metadata:
        row["warning"] = "Missing ThingsToDo__Metadata; review page template."
        return row
    body = metadata[0]
    articles = body.classes("ArticleTextGroup")
    for article in articles:
        lines = article.lines()
        put(row, "description", article.text())
        labels(row, lines)
        # Some Smokies pages place Length / Parking & Trailhead in headings.
        for i, line in enumerate(lines[:-1]):
            if re.fullmatch(r"length|distance|difficulty|elevation gain|parking & trailhead", line, re.I):
                labels(row, [line + ": " + lines[i + 1]])
        clues(row, "\n".join(lines))
    for item in body.classes("InfoAccordian__Item"):
        title = first_text(item, "InfoAccordian__Item__Title").lower()
        value = first_text(item, "InfoAccordian__Item__Value")
        desc = first_text(item, "InfoAccordian__Item__Description")
        if title == "duration":
            if DURATION.search(value):
                put(row, "duration", value)
            # Duration descriptions commonly include the route mileage.
            # Keep as candidate unless a structured distance label exists.
            clues(row, desc)
        elif title == "activity":
            if DIFFICULTY.search(desc):
                put(row, "difficulty", desc, "candidate")
        elif title == "location":
            put(row, "trailhead", value, "candidate")
    if listing:
        if DURATION.search(str(listing.get("Duration", ""))):
            put(row, "duration", listing["Duration"])
        put(row, "description", listing.get("Abstract", ""))
        put(row, "trailhead", listing.get("Location", ""), "candidate")
        if listing.get("_difficulty"):
            put(row, "difficulty", listing["_difficulty"] + " (source listing category)")
    route_clue(row, name)
    return row


def table_records(park, path, url, root):
    rows = []
    region = ""
    for table in root.nodes():
        if park == "mora" and table.tag in HEADINGS and table.text() in (
            "Longmire Area", "Paradise Area", "Ohanapecosh Area", "Sunrise Area",
            "Carbon River & Mowich Area",
        ):
            region = table.text()
        if table.tag != "table":
            continue
        # Only rows owned by this table, not by nested layout/content tables.
        trs = []
        for child in table.children:
            if not isinstance(child, Node):
                continue
            if child.tag == "tr":
                trs.append(child)
            elif child.tag in ("thead", "tbody", "tfoot"):
                trs.extend(n for n in child.children if isinstance(n, Node) and n.tag == "tr")
        if not trs:
            continue
        header_cells = [n for n in trs[0].children if isinstance(n, Node) and n.tag in ("td", "th")]
        if len(header_cells) != (5 if park == "mora" else 4):
            continue
        header = " ".join(n.text() for n in header_cells).lower()
        if "trail" not in header or "distance" not in header:
            continue
        if park == "mora" and "hiking time" not in header:
            continue
        if park == "yose" and "difficulty" not in header:
            continue
        for tr in trs[1:]:
            cells = [n.text() for n in tr.children if isinstance(n, Node) and n.tag in ("td", "th")]
            if len(cells) != (5 if park == "mora" else 4):
                continue  # e.g. Rainier alternate-access note rows
            if not cells[0]:
                continue
            if park == "mora":
                name, description, trailhead, distance, duration = cells
                vals = {"description": description, "trailhead": trailhead,
                        "distance": distance, "duration": duration}
            else:
                name, difficulty, distance, elevation = cells
                vals = {"difficulty": difficulty, "distance": distance, "elevation": elevation}
            row = record(park, path, url, name, "valley" if park == "yose" else region)
            for key, value in vals.items():
                put(row, key, value)
            route_clue(row, distance, "explicit")
            route_clue(row, name)
            if park == "mora":
                clues(row, description)
            rows.append(row)
    return rows


def section_records(park, path, url, root):
    """Inspect regional trail headings and their associated text."""
    rows = []
    region = Path(path).stem
    groups = root.classes("ArticleTextGroup")
    for group in groups:
        # A heading and its text may be in a shared group or an individual group.
        current = None
        body = []
        def flush():
            if current is None:
                return
            text = "\n".join(body)
            if not DISTANCE.search(text):
                return
            row = record(park, path, url, current, region)
            put(row, "description", text)
            labels(row, body)
            if region == "hetch_hetchy" and body and DISTANCE.match(body[0]):
                put(row, "distance", body[0])
                route_clue(row, body[0], "explicit")
            clues(row, text)
            route_clue(row, current)
            # Avoid headings for regional introductory and safety material.
            if ("distance" in row["fields"] and
                    (row["fields"]["distance"]["status"] == "explicit"
                     or region == "hetch_hetchy")):
                rows.append(row)

        def visit(node):
            nonlocal current, body
            for child in node.children:
                if isinstance(child, Node):
                    if child.tag in HEADINGS:
                        flush()
                        current, body = child.text(), []
                    elif child.tag in ("p", "li"):
                        body.extend(child.lines())
                    elif child.tag == "br":
                        body.append("")
                    elif child.tag in ("script", "style", "svg"):
                        continue
                    else:
                        visit(child)
                elif current is not None and child.strip():
                    # Some labels are not wrapped in paragraphs. Join inline
                    # fragments until a br or block boundary.
                    if body and body[-1] and inline[0]:
                        body[-1] += " " + " ".join(child.split())
                    else:
                        body.append(" ".join(child.split()))
                    inline[0] = True
                if isinstance(child, Node) and child.tag in HEADINGS | {"br", "p", "li"}:
                    inline[0] = False
        inline = [False]
        visit(group)
        flush()
    return rows



def national_labels(row, lines):
    """Identify bounded labels, including the observed Place/guide variants."""
    for line in lines:
        # A Big Bend trail section can put Difficulty and Distance on one line.
        for part in re.split(r";\s*(?=(?:distance|length|difficulty|time|duration|elevation)\b)", line, flags=re.I):
            part = part.strip()
            match = re.match(
                r"^(?:(?:round[\s-]*trip|one[\s-]*way)\s+)?(?:distance|length)"
                r"(?:\s*\([^)]*\))?\s*:\s*(.+)$", part, re.I)
            if match and DISTANCE.search(match.group(1)):
                put(row, "distance", part)
                route_clue(row, part, "explicit")
            else:
                labels(row, [part])


def national_row(park, path, url, name, lines, kind):
    """An evidence record, not a claim of a valid complete hiking route."""
    row = record(park, path, url, name)
    row["national_source"] = kind
    put(row, "description", "\n".join(lines))
    national_labels(row, lines)
    clues(row, "\n".join(lines))
    route_clue(row, name)
    return row


def national_detail_records(park, path, url, root):
    """Read only recognized content containers, not navigation or footer text."""
    name = next((n.text() for n in root.nodes() if n.tag == "h1"), "")
    if not name:
        return []
    metadata = root.classes("ThingsToDo__Metadata")
    if metadata:
        body = metadata[0]
        activity = [
            first_text(item, "InfoAccordian__Item__Value")
            for item in body.classes("InfoAccordian__Item")
            if first_text(item, "InfoAccordian__Item__Title").lower() == "activity"
        ]
        # Explicit non-hiking activities cannot become hiking records merely
        # because their description mentions a nearby trail.
        if activity and not any(re.search(r"\b(?:hiking|walking)\b", a, re.I) for a in activity):
            return []
        if not activity and not re.search(r"\b(?:hik\w*|trail|walk\w*|loop|path)\b", name, re.I):
            return []
        lines = [line for group in body.classes("ArticleTextGroup") for line in group.lines()]
        row = national_row(park, path, url, name, lines, "things_to_do")
        # The accessibility block is outside ArticleTextGroup on some NPS
        # pages. Retain bounded length labels separately for scope checks.
        row["supplementary_route_evidence"] = [
            line for node in body.classes("AccessibilityInfo__Body")
            for line in node.lines()
            if re.match(r"^(?:length|distance|round[\s-]*trip distance)\s*:", line, re.I)
        ]
        for item in body.classes("InfoAccordian__Item"):
            title = first_text(item, "InfoAccordian__Item__Title").lower()
            value = first_text(item, "InfoAccordian__Item__Value")
            desc = first_text(item, "InfoAccordian__Item__Description")
            if title == "duration":
                row["source_duration_label"] = value
                if DURATION.search(value):
                    put(row, "duration", value)
                clues(row, desc)
            elif title == "location":
                put(row, "trailhead", value, "candidate")
        return [row]
    places = root.classes("Place__Content")
    if places:
        lines = places[0].lines()
        row = national_row(park, path, url, name, lines, "place")
        # A Place can be a parking lot, viewpoint, or other landmark.
        # Require a labeled distance and a route/hike indication.
        if (row["fields"].get("distance", {}).get("status") == "explicit"
                and re.search(r"\b(?:hik\w*|trail|walk\w*|loop|path)\b",
                              name + " " + " ".join(lines), re.I)):
            return [row]
    return []


def national_guide_records(park, path, url, root):
    """Find heading-bounded trail descriptions with directly labeled mileage.

    No whole-page mileage inference: introductions, safety advice and distances
    to a trailhead must not become independent hiking activities.
    """
    rows = []
    for group in root.classes("ArticleTextGroup"):
        headings = {n.text() for n in group.nodes() if n.tag in HEADINGS}
        current, body = None, []
        def flush():
            if not current or not body:
                return
            row = national_row(park, path, url, current, body, "guide_section")
            if row["fields"].get("distance", {}).get("status") == "explicit":
                rows.append(row)
        for line in group.lines():
            if line in headings:
                flush()
                current, body = line, []
            elif current is not None:
                body.append(line)
        flush()
    return rows


def national_source_kind(path, url):
    logical = logical_hiking_path(path)
    if "/candidate_details/" in logical and Path(path).suffix in (".htm", ".html"):
        return "detail"
    if ("/discovery/" in logical and Path(path).suffix in (".htm", ".html")
            and re.search(r"\b(?:hik\w*|trail\w*|walk\w*)\b", url.replace("_", " ").replace("-", " "), re.I)):
        return "guide"
    return None


def inspect(raw_dir, park_codes=None):
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    allowed = set(park_codes) if park_codes is not None else None
    listings, regions, warnings, rows = {}, {}, [], []
    def load(path):
        return (raw_dir / path).read_text(encoding="utf-8")
    for path in sorted(manifest):
        park = source_park(path)
        if allowed is not None and park not in allowed:
            continue
        try:
            if "/listings/" in path:
                park = source_park(path)
                name = Path(path).stem
                for doc in json.loads(load(path))["response"]["docs"]:
                    url = doc["PageURL"]
                    if isinstance(url, list):
                        url = url[0]
                    key = (park, url.rsplit("/", 1)[-1])
                    doc = dict(doc)
                    if park == "zion" and name in ("easy", "moderate", "strenuous"):
                        doc["_difficulty"] = name
                    listings[key] = doc
                    if park == "zion":
                        regions[key] = "kolob_canyons" if name == "kolob_canyons" else "zion_canyon"
            elif logical_hiking_path(path).startswith("yell/") and "/details/" not in path and logical_hiking_path(path) != "yell/hiking.html":
                for link in parse(load(path)).classes("ListingResults-titleLink"):
                    key = ("yell", link.attrs.get("href", "").rsplit("/", 1)[-1])
                    regions[key] = Path(path).stem
        except (OSError, ValueError, KeyError, TypeError) as exc:
            warnings.append(f"{path}: {exc}")
    for path, meta in sorted(manifest.items()):
        park = source_park(path)
        if allowed is not None and park not in allowed:
            continue
        logical = logical_hiking_path(path)
        is_detail = "/details/" in logical
        is_table = logical in ("mora/day_hiking.html", "yose/valley.html")
        is_section = (park == "yose" and logical not in ("yose/hiking.html", "yose/valley.html")
                      or logical in ("zion/east_rim.html", "zion/kolob_terrace.html", "zion/southwest_desert.html"))
        national_kind = national_source_kind(path, meta.get("source_url", "")) if park not in PILOT_CODES else None
        if not (is_detail or is_table or is_section or national_kind):
            continue
        try:
            root = parse(load(path))
            url = meta.get("source_url", "")
            if national_kind:
                found = (national_detail_records if national_kind == "detail" else national_guide_records)(park, path, url, root)
                # Unrecognized candidate templates are expected coverage gaps,
                # not corrupt inputs. Record their absence in the coverage report.
                rows.extend(found)
                continue
            if is_detail:
                key = (park, Path(path).name)
                found = [detail_record(park, path, url, root, listings.get(key, {}), regions.get(key, ""))]
            elif is_table:
                found = table_records(park, path, url, root)
            else:
                found = section_records(park, path, url, root)
            if not found:
                warnings.append(f"{path}: no trail records recognized")
            for row in found:
                if row.get("warning"):
                    warnings.append(f"{path}: {row['warning']}")
            rows.extend(found)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            warnings.append(f"{path}: {exc}")
    return rows, warnings


def summarize(rows, park_codes=None):
    result = {}
    codes = park_codes if park_codes is not None else sorted({r["fields"]["park_code"]["evidence"] for r in rows})
    for park in codes:
        group = [r for r in rows if r["fields"]["park_code"]["evidence"] == park]
        counts = {}
        for field in FIELDS:
            status = [r["fields"].get(field, {}).get("status", "missing") for r in group]
            counts[field] = {s: status.count(s) for s in ("explicit", "candidate", "missing")}
        result[park] = {"records": len(group), "fields": counts}
    return result


def write_reports(out, rows, warnings, park_codes=None, national_sources=None):
    out.mkdir(parents=True, exist_ok=True)
    summary = summarize(rows, park_codes)
    report = {
        "definition": "Source-record evidence only; not validated trail count or final field coverage.",
        "statuses": {"explicit": "Structured or directly labeled evidence (may be ambiguous)",
                     "candidate": "Possible evidence in prose or title; requires review",
                     "missing": "No evidence recognized by this inspector"},
        "parks": summary, "warnings": warnings,
        "national_sources": national_sources or {},
    }
    (out / "coverage.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (out / "records.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["source_file"] + [col for f in FIELDS for col in (f + "_status", f + "_evidence")])
        for row in rows:
            writer.writerow([row["source_file"]] + [v for f in FIELDS for v in (
                row["fields"].get(f, {}).get("status", "missing"),
                row["fields"].get(f, {}).get("evidence", ""))])
    print("Source record counts (not unique validated hikes)")
    print("Park     Records   " + "  ".join(f"{f:>12}" for f in ("distance", "duration", "difficulty", "elevation", "trail_type")))
    print("Field columns: explicit/candidate/missing")
    for park, info in summary.items():
        cells = ["/".join(str(info["fields"][f][s]) for s in ("explicit", "candidate", "missing"))
                 for f in ("distance", "duration", "difficulty", "elevation", "trail_type")]
        print(f"{park:<8} {info['records']:>7}   " + "  ".join(f"{v:>12}" for v in cells))
    for warning in warnings:
        print("WARNING:", warning)
    print(f"Reports written to {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--pilot", action="store_true", help="Inspect only the five pilot parks.")
    args = parser.parse_args()
    args.output_dir = args.output_dir or (PILOT_DIR / "reports" if args.pilot else REPORTS_DIR)
    if args.output_dir.resolve().is_relative_to(args.raw_dir.resolve()):
        parser.error("Inspection output must not be inside raw data.")
    codes = PILOT_CODES if args.pilot else None
    manifest = json.loads((args.raw_dir / "manifest.json").read_text(encoding="utf-8"))
    catalog = args.raw_dir.parent / "processed" / "parks.json"
    if not args.pilot and catalog.is_file():
        codes = [p["park_code"] for p in json.loads(catalog.read_text(encoding="utf-8"))]
    rows, warnings = inspect(args.raw_dir, codes)
    national_sources = {}
    if not args.pilot:
        eligible = {p: national_source_kind(p, m.get("source_url", ""))
                    for p, m in manifest.items() if source_park(p) not in PILOT_CODES
                    and (codes is None or source_park(p) in codes)}
        eligible = {p: k for p, k in eligible.items() if k}
        represented = {r["source_file"] for r in rows}
        national_sources = {
            "inspected_detail_pages": sum(k == "detail" for k in eligible.values()),
            "inspected_guide_pages": sum(k == "guide" for k in eligible.values()),
            "pages_with_records": sum(p in represented for p in eligible),
            "pages_without_records": sorted(p for p in eligible if p not in represented),
        }
        print("National source pages:", {k: v for k, v in national_sources.items() if k != "pages_without_records"})
    write_reports(args.output_dir, rows, warnings, codes, national_sources)
    return 1 if warnings else 0


if __name__ == "__main__":
    raise SystemExit(main())
