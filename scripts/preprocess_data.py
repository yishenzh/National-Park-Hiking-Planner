"""Normalize saved NPS sources into a reproducible demo hiking database.

Run: python3 -m scripts.preprocess_data
No network requests; raw files remain unchanged. The inspection heuristics are
not treated as validated values. Named exceptions describe reviewed snapshots.
"""

import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re

from scripts.config import PROJECT_ROOT as ROOT, RAW_DIR, PROCESSED_DIR, REPORTS_DIR, PILOT_DIR, PILOT_CODES
from scripts.inspect_data import inspect, source_park

PARKS = PILOT_CODES

SPEEDS = {"easy": (3.0, 2.0), "normal": (2.5, 1.5),
          "hard": (2.0, 1.0), "unknown": (2.5, 1.5)}
NUMBER = r"(?:\d[\d,]*(?:\.\d+)?|\.\d+)"
MILES = re.compile(r"(?<![\d.])(" + NUMBER + r")\s*[- ]?\s*mi(?:les?)?\b", re.I)
YARDS = re.compile(r"(?<![\d.])(" + NUMBER + r")\s*[- ]?\s*(?:yards?|yds?)\b", re.I)
KM = re.compile(r"(?<![\d.])(" + NUMBER + r")\s*[- ]?\s*(?:km|kilomet(?:er|re)s?)\b", re.I)
TIME = re.compile(r"(" + NUMBER + r")(?:\s*[-–—]\s*(" + NUMBER +
                  r"))?\s*(hours?|hrs?|minutes?|mins?)\b", re.I)
FEET = re.compile(r"(" + NUMBER + r")\s*[- ]?\s*(?:feet|ft)\b", re.I)
ROUND = re.compile(r"round[\s-]*trip|there[\s-]+and[\s-]+back|out[\s-]+and[\s-]+back|(?:lake|falls) & back", re.I)
ONEWAY = re.compile(r"one[\s-]+way|through[\s-]+hike|through trail|from one end to the other|different trailheads", re.I)
LOOP = re.compile(r"\bloop\b", re.I)
RESTRICTION = re.compile(r"\b(?:closed|closure|permit|rockfall|washed out|seasonal(?:ly)?|no public access|inaccessible)\b", re.I)


@dataclass(frozen=True)
class Route:
    """A complete activity, with reviewed overrides where necessary.

    time: 'source' uses the inspected duration; None requests estimation;
    a pair contains explicitly scoped source minutes for this variant.
    """
    suffix: str
    miles: float
    kind: str
    time: object = "source"
    elevation: float | None = None
    difficulty: str | None = None
    trailhead: str | None = None
    status: str | None = None
    note: str = ""


# These exceptions are based on the inspected NPS snapshots, not outside
# estimates of distance. Distances below already describe complete activities.
# Unscoped variant durations are estimated rather than copied from another route.
R = Route
ROUTES = {
    ("grsm", "Hike to Alum Cave Bluffs"): [
        R("", 4.6, "out_and_back", None),
        R("Arch Rock", 2.8, "out_and_back", None, difficulty="normal")],
    ("grsm", "Hike Cooper Road Trail"): [R("", 21.8, "out_and_back", None, note="10.9 miles one way, doubled.")],
    ("grsm", "Hike Porters Creek Trail"): [R("Fern Branch Falls", 4, "out_and_back", None, difficulty="normal")],
    ("grsm", "Hike West Prong Trail"): [R("", 5.4, "out_and_back", None)],
    ("mora", "Emmons Vista & Silver Forest Trail"): [
        R("Emmons Vista", 0.8, "out_and_back", None, note="0.4 miles to overlooks, return by same route."),
        R("Silver Forest", 1.6, "out_and_back")],
    ("mora", "Sunrise Nature Trail"): [R("", 1.5, "loop", note="Distance column paired with round-trip hiking time.")],
    ("mora", "Glacier Basin Trail"): [R("", 7, "out_and_back", note="Distance column paired with round-trip hiking time.")],
    ("mora", "Hot Springs Nature Trail"): [R("", 0.5, "loop", status="closed")],
    ("mora", "Silver Falls Trail"): [
        R("Campground loop", 3, "loop", status="closed"),
        R("From Grove of the Patriarchs parking lot", 1, "out_and_back", (45, 45),
          trailhead="Grove of the Patriarchs parking lot via Eastside Trail",
          status="unknown", note="Alternate trailhead row beneath Silver Falls in the source table.")],
    ("yell", "Forces of the Northern Range Self-guided Trail"): [R("", 0.5, "unknown", note="Source describes a complete 0.5-mile boardwalk hike; shape is unspecified.")],
    ("yell", "Avalanche Peak Trail"): [R("", 4.2, "out_and_back", note="2.1-mile ascent; source directs hikers to return the same way.")],
    ("yell", "Fairy Falls Trail"): [
        R("5.4-mile route", 5.4, "out_and_back", None),
        R("6.7-mile route", 6.7, "out_and_back", None),
        R("5.4-mile route with geyser extension", 6.6, "out_and_back", None),
        R("6.7-mile route with geyser extension", 7.9, "out_and_back", None)],
    ("yell", "Howard Eaton Trail (Canyon Area)"): [
        R("Cascade Lake", 5.2, "out_and_back", None),
        R("Grebe Lake", 9, "out_and_back", None),
        R("Wolf Lake", 12.6, "out_and_back", None),
        R("Ice Lake", 21.4, "out_and_back", None)],
    ("yell", "Lava Creek Trail"): [R("", 8.4, "out_and_back", None, note="Source directs hikers to return by the same route; bridge access is restricted.")],
    ("yell", "Rescue Creek Trail"): [R("", 16, "out_and_back", None, note="Source directs hikers to return by the same route; bridge access is restricted.")],
    ("yell", "Mystic Falls Trail"): [
        R("", 2.4, "out_and_back"),
        R("Extended route", 3.9, "loop", None, note="Source adds 1.5 miles to the main route.")],
    ("yell", "Observation Point Trail"): [
        R("", 1.6, "out_and_back"),
        R("Via Solitary Geyser", 2.5, "loop", None)],
    ("yell", "Slough Creek Trail"): [
        R("First meadow", 3.4, "out_and_back"),
        R("Second meadow", 8.6, "out_and_back", None)],
    ("yose", "Smith Peak"): [
        R("From beyond entrance station", 13, "out_and_back", None, 3700,
          trailhead="Six miles beyond the entrance station"),
        R("From entrance station", 16, "out_and_back", None, 3300,
          trailhead="Hetch Hetchy entrance station")],
    ("yose", "Laurel/Vernon/Rancheria Loop"): [
        R("Short day hike", 8, "out_and_back", None, difficulty="hard",
          note="The 29-mile source itinerary is explicitly a multi-day hike and is excluded.")],
    ("yose", "Dog Lake & Lembert Dome"): [
        R("", 3.8, "out_and_back", "source", 850),
        R("Full loop", 5, "loop", None)],
    ("yose", "Mirror Lake Loop"): [
        R("Lake and back", 2, "out_and_back", None, 100),
        R("Full loop", 5, "loop", None, 200)],
    ("yose", "Valley Loop Trail"): [
        R("Half loop", 6.5, "loop", None),
        R("Full loop", 13, "loop", None)],
    ("yose", "Yosemite Falls Trail"): [
        R("Short route", 2, "out_and_back", None, 1000),
        R("Long route", 7.2, "out_and_back", None, 2700)],
    # Published ranges without identifiable endpoints are not variants.
    ("yose", "Vernal Fall and Nevada Fall Trails"): [],
    ("yose", "Half Dome Trail"): [],
    ("yose", "Alder Creek"): [
        R("", 12, "out_and_back", "source", 2500),
        R("From Mosquito Creek", 7.4, "out_and_back", None,
          trailhead="Mosquito Creek Trailhead on Wawona Road")],
    ("zion", "Canyon Overlook"): [R("", 1, "out_and_back")],
    ("zion", "Pa'rus Trail"): [R("", 7, "out_and_back", None, note="Saved detail page reports 3.5 miles from one end to the other; doubled per project rule.")],
    ("zion", "East Rim Trail"): [
        R("To Stave Spring", 11.8, "out_and_back", (360, 360)),
        R("To Observation Point", 21.2, "out_and_back", (480, 840))],
    ("zion", "East Mesa Trail to Observation Point"): [
        R("To East Rim Trail", 6, "out_and_back", None),
        R("To Observation Point", 6.8, "out_and_back", (180, 180))],
    ("zion", "Stave Spring Trail"): [R("", 0.6, "out_and_back", None)],
    ("zion", "Deertrap Mountain Trail"): [
        R("From East Rim Trailhead", 20.4, "out_and_back", None, trailhead="East Rim Trailhead"),
        R("From Stave Spring Trailhead", 9.8, "out_and_back", None, trailhead="Stave Spring Trailhead")],
    ("zion", "Cable Mountain Trail"): [
        R("From East Entrance", 17.6, "out_and_back", None, trailhead="East Entrance Trailhead"),
        R("From Stave Spring", 7, "out_and_back", None, trailhead="Stave Spring Trailhead")],
    ("zion", "Chinle Trail"): [
        R("To Coalpits Wash Trailhead", 23.4, "out_and_back", None),
        R("To Coalpits Spring", 16.4, "out_and_back", None)],
    ("zion", "Coalpits Wash Trail"): [
        R("To Coalpits Spring", 7.2, "out_and_back", (240, 240)),
        R("To Chinle Trailhead", 23.4, "out_and_back", None)],
}

# Known aliases and overlapping alternatives are intentionally limited to the
# reviewed dataset, not a claim to model all geographic overlap.
ALIASES = {("zion", "Canyon Overlook"): "Canyon Overlook Trail"}
GROUPS = {
    ("grsm", "Hike to Alum Cave Bluffs"): "Mount Le Conte and Alum Cave",
    ("grsm", "Hike to Mount Le Conte on Alum Cave Trail"): "Mount Le Conte and Alum Cave",
    ("grsm", "Hike to Mount Le Conte on the Appalachian Trail and Boulevard Trail"): "Mount Le Conte and Alum Cave",
    ("grsm", "Hike to Mount Le Conte on Bullhead Trail"): "Mount Le Conte and Alum Cave",
    ("grsm", "Hike to Mount Le Conte on Rainbow Falls Trail"): "Mount Le Conte and Alum Cave",
    ("grsm", "Hike to Mount Le Conte on Trillium Gap Trail"): "Mount Le Conte and Alum Cave",
    ("yell", "Chittenden Road - Mount Washburn Trail"): "Mount Washburn",
    ("yell", "Dunraven Pass - Mount Washburn Trail"): "Mount Washburn",
    ("yell", "Mount Washburn Spur Trail"): "Mount Washburn",
    ("yose", "Tioga Road to Lukens Lake"): "Lukens Lake",
    ("yose", "White Wolf to Lukens Lake"): "Lukens Lake",
    ("zion", "Chinle Trail"): "Chinle and Coalpits Wash",
    ("zion", "Coalpits Wash Trail"): "Chinle and Coalpits Wash",
}
CLOSED = {
    ("grsm", "Hike to Laurel Falls"): "Source states trail is closed for rehabilitation.",
    ("mora", "Grove of the Patriarchs Trail"): "Source states closed to public entry until bridge replacement.",
}
CARBON = {"Carbon River Rain Forest Nature Trail", "Old Mine Trail",
          "Chenuis Falls Trail", "Green Lake Trail", "Tolmie Peak Trail"}


def number(value):
    return float(value.replace(",", ""))


def evidence(row, field):
    return row["fields"].get(field, {}).get("evidence", "")


def explicit(row, field):
    return row["fields"].get(field, {}).get("status") == "explicit"


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def parse_distance(text):
    """Return one unambiguous imperial mileage (or converted metric value).

    Multiple unequal mileage values require a route-specific rule.
    """
    for pattern, factor in ((MILES, 1.0), (YARDS, 1 / 1760), (KM, 1 / 1.609344)):
        values = {number(m.group(1)) * factor for m in pattern.finditer(text)}
        if values:
            return next(iter(values)) if len(values) == 1 else None
    return None


def parse_duration(text):
    matches = list(TIME.finditer(text))
    if len(matches) != 1:
        return None
    m = matches[0]
    factor = 60 if m.group(3).lower().startswith("h") else 1
    lo = number(m.group(1)) * factor
    hi = number(m.group(2) or m.group(1)) * factor
    return (lo, hi) if 0 < lo <= hi else None


def difficulty(row):
    text = evidence(row, "difficulty").lower()
    # Narrative candidates are accepted only when they actually rate a hike.
    # A moderate grade, climb, or unrelated alternative is not a hike rating.
    if not explicit(row, "difficulty"):
        if not re.search(r"\b(?:easy|moderate(?:ly)?|strenuous|challenging|difficult)\s+(?:hike|trail)\b|(?:hike|trail)\s+is\s+(?:easy|moderate|strenuous|challenging|difficult)\b|^(?:moderately (?:easy|strenuous)|easy|moderate|strenuous)(?:[,. ]|$)", text):
            return "unknown"
        if re.search(r"alternative|turning around|option to continue|return hike|return route", text):
            return "unknown"
    if re.search(r"\b(?:hard|strenuous|difficult|challenging)\b", text):
        return "hard"
    if re.search(r"\bmoderate(?:ly)?\b", text) and "moderately easy" not in text:
        return "normal"
    if re.search(r"\beasy\b", text):
        return "easy"
    return "unknown"


def estimate_duration(miles, level):
    avg_speed, pess_speed = SPEEDS[level]
    return miles / avg_speed * 60, miles / pess_speed * 60


def duration_values(route, row, level):
    bounds = (parse_duration(evidence(row, "duration"))
              if route.time == "source" and explicit(row, "duration")
              else route.time if isinstance(route.time, tuple) else None)
    if bounds:
        lo, hi = bounds
        return (lo + hi) / 2, hi, "official", lo, hi
    avg, pess = estimate_duration(route.miles, level)
    return avg, pess, "estimated", None, None



# Match a stated mileage with an attached complete-route qualifier, not
# an arbitrary "loop" or "round trip" elsewhere in a page.
NATIONAL_LOOP = re.compile(r"\b(?:loop|circuit)\b", re.I)
SCOPED_MILEAGE = re.compile(
    r"(?<![\d./])" + NUMBER +
    r"\s*[- ]?\s*(?:mi(?:les?)?|km|kilomet(?:er|re)s?|yards?|yds?)\b"
    r"(?:\s*\([^)]*\))?\s*[- ]?\s*(?:round[\s-]*trip|out[\s-]+and[\s-]+back|there[\s-]+and[\s-]+back|loop|circuit)\b",
    re.I)


def supplementary_complete_scope(row, miles):
    """Find matching complete-distance evidence in the same source record."""
    candidates = list(row.get("supplementary_route_evidence", []))
    desc = evidence(row, "description")
    candidates += [m.group(0) for m in SCOPED_MILEAGE.finditer(desc)]
    # A name can intervene between the mileage and the route shape, e.g.
    # "3.2 mile Serviceberry Loop" on the Serviceberry Trail detail page.
    # Require the activity's own name stem rather than an arbitrary loop.
    stem = re.sub(r"^hike\s+(?:(?:to|the)\s+)*", "", evidence(row, "name"), flags=re.I)
    stem = re.sub(r"\s+(?:trail|loop|circuit)$", "", stem, flags=re.I).strip()
    if stem and stem.casefold() not in {"trail", "loop", "circuit", "hike", "route", "test"}:
        named_loop = re.compile(
            r"(?<![\d./])" + NUMBER +
            r"\s*[- ]?\s*(?:mi(?:les?)?|km|kilomet(?:er|re)s?|yards?|yds?)\b"
            r"(?:\s*\([^)]*\))?\s+" + re.escape(stem) +
            r"\s+(?:loop|circuit)\b", re.I)
        for match in named_loop.finditer(desc):
            value = parse_distance(match.group(0))
            if value is not None and math.isclose(value, miles, rel_tol=1e-6):
                return match.group(0)
    for candidate in candidates:
        for match in SCOPED_MILEAGE.finditer(candidate):
            value = parse_distance(match.group(0))
            if value is not None and math.isclose(value, miles, rel_tol=1e-6):
                return match.group(0)
    return ""


def national_routes(row):
    """Conservatively normalize new sources; keep the reviewed pilot separate."""
    text = evidence(row, "distance")
    name = evidence(row, "name")
    desc = evidence(row, "description")
    if not text or not name:
        return []
    # A generic guide section heading is not an activity identity.
    if row.get("national_source") == "guide_section" and name.strip().rstrip(":").casefold() in {
            "description", "overview", "trail description", "trail overview",
            "general information", "general location", "notices", "safety",
            "camping", "trail conditions", "accessibility information"}:
        return []
    # A total network length is not an independently selectable hike.
    if re.search(r"\b(?:whole|entire|total)\s+(?:trail\s+)?network\b|\bnetwork\s+(?:total|length)\b", text, re.I):
        return []
    # Reject an explicit multi-day duration, not mere mentions of campsites
    # or overnight permits on otherwise valid day hikes.
    raw_duration = row.get("source_duration_label", "") + " " + evidence(row, "duration")
    multi_day = r"\b(?:\d+(?:\s*[-–—]\s*\d+)?\s*days?|multi[- ]day)\b"
    if re.search(multi_day, raw_duration, re.I) or re.search(
            r"\b(?:approximate time|estimated hiking time|duration|time)\s*:\s*" + multi_day, desc, re.I) or re.search(
            r"\b(?:duration|approximate time|estimated hiking time|time estimate)\s*:\s*(?:a\s+)?minimum of\s+(?:one|two|three|\d+)\s+nights?\b", desc, re.I):
        return []
    if not explicit(row, "distance"):
        # A candidate may identify mileage of the hike itself. Do not
        # promote arbitrary directions or distances to other landmarks.
        if not (re.match(r"^\s*(?:distance|length|round[ -]*trip distance|one[ -]*way distance)\s*:", text, re.I)
                or re.match(r"^\s*" + NUMBER + r"\s*[- ]?\s*(?:mi(?:les?)?|km|yards?|yds?)\s*(?:round[ -]*trip|one[ -]*way|loop|circuit|out[ -]+and[ -]+back|there[ -]+and[ -]+back)?\s*[.]?\s*$", text, re.I)
                or re.search(r"\b(?:this|the)\s+(?:hike|trail|loop|route)\s+(?:is|measures|extends for)\s+" + NUMBER + r"\s*[- ]?\s*(?:mi(?:les?)?|km|yards?|yds?)\b", text, re.I)
                or re.search(r"^\s*This is an?\s+" + NUMBER + r"\s*[- ]?\s*(?:mi(?:les?)?|km|yards?|yds?)\s*[- ]?\s*(?:(?:round[ -]*trip|one[ -]*way|loop|circuit|out[ -]+and[ -]+back)\s+)?(?:hike|trail|loop|route)\b", text, re.I)):
            return []
    # Do not interpret a range as its upper endpoint, a distance from a
    # parking lot as a route length, or a multi-option label as one route.
    if (re.search(r"\d\s*/\s*\d", text) or re.search(
            r"\d\s*(?:[-–—]|\bto\b)\s*\d|\b(?:partial|segment|section only|up to|or|between|connector|shortcut)\b",
            text, re.I)):
        return []
    distance_parts = text.split(" | ")
    distances = [parse_distance(part) for part in distance_parts]
    if any(value is None for value in distances) or len(set(distances)) != 1:
        return []
    miles = distances[0]
    if miles is None or not math.isfinite(miles) or miles <= 0:
        return []
    if re.search(r"\b(?:distance|duration)\s+(?:only\s+)?(?:accounts for|covers|includes)\s+(?:only\s+)?(?:a portion|part|the first|the last|a segment)\b", desc, re.I):
        return []
    route_evidence = evidence(row, "trail_type") if explicit(row, "trail_type") else ""
    scope = text + " " + route_evidence
    loop = bool(NATIONAL_LOOP.search(scope))
    out_back = bool(re.search(r"\b(?:out[ -]+and[ -]+back|there[ -]+and[ -]+back)\b", scope, re.I))
    one_way = bool(ONEWAY.search(scope) or re.search(r"point[ -]+to[ -]+point", scope, re.I))
    round_trip = bool(ROUND.search(scope))
    supporting_scope = ""
    if not (one_way or round_trip or loop or out_back):
        # The distance may be repeated with a qualifier in the description
        # or accessibility block. Only use evidence with matching mileage.
        supporting_scope = supplementary_complete_scope(row, miles)
        round_trip = bool(ROUND.search(supporting_scope))
        loop = bool(NATIONAL_LOOP.search(supporting_scope))
        out_back = bool(re.search(r"\b(?:out[ -]+and[ -]+back|there[ -]+and[ -]+back)\b", supporting_scope, re.I))
    if not (one_way or round_trip or loop or out_back):
        # A named loop describes a circuit even if the distance label
        # does not repeat the route type.
        loop = bool(NATIONAL_LOOP.search(name))
        out_back = bool(re.search(r"\b(?:out[ -]+and[ -]+back|there[ -]+and[ -]+back)\b", name, re.I))
    duration = evidence(row, "duration")
    # Only accept a single explicit, applicable time or range. Narrative
    # time and unscoped one-way time are not complete-activity durations.
    clean_time = re.sub(r"^(?:estimated hiking time|time|duration)\s*:?\s*", "", duration, flags=re.I)
    clean_time = re.sub(r"\s*(?:round[ -]*trip|out[ -]+and[ -]+back|one[ -]+way)\.?$", "", clean_time, flags=re.I)
    bounds = parse_duration(clean_time) if explicit(row, "duration") and TIME.fullmatch(clean_time.strip()) else None
    if re.search(r"\b(?:duration|hiking time)\s+(?:only|does not include|excludes|accounts for only)\b", desc, re.I):
        bounds = None
    time = bounds if bounds and not ONEWAY.search(duration) else None
    if one_way and (round_trip or loop or out_back):
        return []
    if loop and out_back:
        return []
    if one_way or not (round_trip or loop or out_back):
        # Student-approved fallback: unspecified mileage is treated as
        # one-way. Model a return over the same distance unless the
        # source explicitly indicates that this is not feasible.
        if re.search(r"\b(?:one-way only|no return|must (?:take|use) (?:a |the )?shuttle|return is prohibited|not possible to return|cannot return)\b", scope + " " + desc, re.I):
            return []
        if bounds and ONEWAY.search(duration):
            time = (bounds[0] * 2, bounds[1] * 2)
        elif bounds and ROUND.search(duration):
            time = bounds
        else:
            time = None
        note = ("One-way distance doubled for assumed return by same route."
                if one_way else
                "One-way distance assumed from unspecified source mileage; doubled for assumed return by same route.")
        return [R("", miles * 2, "out_and_back", time, note=note)]
    if loop or (round_trip and not out_back and NATIONAL_LOOP.search(name)):
        kind = "loop"
    elif out_back or re.search(r"\b(?:out[ -]+and[ -]+back|there[ -]+and[ -]+back)\b", name, re.I):
        kind = "out_and_back"
    else:
        kind = "unknown"
    note = ("Complete distance corroborated by source: " + supporting_scope
            if supporting_scope else "")
    return [R("", miles, kind, time, note=note)]


def routes_for(row):
    if row.get("national_source"):
        return national_routes(row)
    park, name = evidence(row, "park_code"), evidence(row, "name")
    key = (park, name)
    if key in ROUTES:
        return ROUTES[key]
    text = evidence(row, "distance")
    if not explicit(row, "distance"):
        # Yellowstone's duration accordion usually contains a sentence of
        # the form "This is a ... trail that begins and ends ...".
        # Do not take mileage from trailhead directions or safety warnings.
        if park == "yell":
            candidates = [s for s in text.split(" | ") if re.search(
                r"^This is (?:a|an)\b.*\btrail(?:\s+of\b[^.!?]*?)?\s+that begins and ends\b", s, re.I)]
            if len(candidates) != 1:
                return []
            text = candidates[0]
        elif park == "zion" and name in ("Grotto Trail", "Middle Emerald Pools Trail", "Watchman Trail"):
            pass  # reviewed narrative statements give complete round-trip distance
        else:
            return []
    miles = parse_distance(text)
    if miles is None or miles <= 0:
        return []
    # A loop can have distinct entrances in the same parking lot.
    # An explicitly shared start/end location takes precedence over that phrase.
    if LOOP.search(text) and re.search(r"\bbegins and ends at the same\b", text, re.I):
        return [R("", miles, "loop")]
    if ONEWAY.search(text):
        # A one-way source time is not automatically a round-trip time.
        bounds = parse_duration(evidence(row, "duration"))
        if ROUND.search(evidence(row, "duration")):
            time = "source"
        elif ONEWAY.search(evidence(row, "duration")) and bounds:
            time = (bounds[0] * 2, bounds[1] * 2)
        else:
            time = None
        return [R("", miles * 2, "out_and_back", time,
                  note="One-way distance doubled for return by same route.")]
    if LOOP.search(text) or LOOP.search(name):
        return [R("", miles, "loop")]
    if ROUND.search(text):
        return [R("", miles, "out_and_back")]
    # Unlabeled distances cannot establish a complete hike.
    return []


def access(row, route):
    key = (evidence(row, "park_code"), evidence(row, "name"))
    desc = evidence(row, "description")
    head = evidence(row, "trailhead")
    notes = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\s+\|\s+", desc)
             if RESTRICTION.search(s)]
    if RESTRICTION.search(head):
        notes.append(head)
    status = route.status or "unknown"
    if row.get("national_source") and re.search(
            r"(?:^|[.!?]\s+)(?:this trail|the trail|" + re.escape(key[1]) +
            r")\s+is\s+(?:currently\s+|temporarily\s+)?closed(?:\s+(?:to (?:all )?(?:hikers|visitors|public entry)|for (?:repairs|rehabilitation|construction))|(?=[.!?]|$))", desc, re.I):
        status = "closed"
    if key in CLOSED:
        status = "closed"
        notes.append(CLOSED[key])
    if key[0] == "mora" and key[1] in CARBON:
        status = "closed"
        notes.append("Regional source states no public access via SR 165 and no alternate route.")
    # Accept only a direct affirmative statement with no recognized restriction.
    if status == "unknown" and not notes:
        direct = r"(?:this trail|" + re.escape(key[1]) + r")\s+is\s+(?:currently\s+)?open(?:\s+to\s+hikers|\s+for\s+hiking)?[.!]?"
        if any(re.fullmatch(direct, sentence.strip(), re.I)
               for sentence in re.split(r"(?<=[.!?])\s+|\s+\|\s+", desc)):
            status = "open"
    return status, " | ".join(dict.fromkeys(notes)) or None


def elevation(row, route):
    if route.elevation is not None:
        return route.elevation
    text = evidence(row, "elevation")
    if row.get("national_source") and (not re.match(r"^\s*(?:total\s+)?(?:elevation gain|ascent)\s*:", text, re.I)
                                      or " | " in text or re.search(r"\d\s*[-–—]\s*\d", text)):
        return None
    if (route.suffix or not explicit(row, "elevation")
            or route.note.startswith("One-way")
            or re.search(r"elevation change|does not include|loss", text, re.I)):
        # A net elevation change or a partial segment is not total ascent.
        return None
    values = {number(m.group(1)) for m in FEET.finditer(text)}
    return next(iter(values)) if len(values) == 1 else None


def normalize(row, route):
    park, original = evidence(row, "park_code"), evidence(row, "name")
    key = (park, original)
    base = ALIASES.get(key, original)
    name = base + (" — " + route.suffix if route.suffix else "")
    group = GROUPS.get(key, base)
    level = route.difficulty or difficulty(row)
    avg, pess, source, lo, hi = duration_values(route, row, level)
    status, notes = access(row, route)
    return {
        "trail_id": park + "_" + slug(name),
        "trail_group_id": park + "_" + slug(group),
        "park_code": park, "name": name,
        "region": evidence(row, "region") or None,
        "distance_miles": round(route.miles, 6),
        "trail_type": route.kind, "difficulty": level,
        "duration_average_min": round(avg, 6),
        "duration_pessimistic_min": round(pess, 6),
        "duration_source": source,
        "duration_source_min": lo, "duration_source_max": hi,
        "elevation_gain_ft": elevation(row, route),
        "trailhead": route.trailhead or (evidence(row, "trailhead")
                     if not row.get("national_source") or explicit(row, "trailhead") else None) or None,
        "access_status": status, "access_notes": notes,
        "description": evidence(row, "description") or None,
        "source_urls": [evidence(row, "source_url")],
        "source_records": [{"file": row["source_file"], "name": original,
                            "distance_evidence": evidence(row, "distance"),
                            "duration_evidence": evidence(row, "duration"),
                            "difficulty_evidence": evidence(row, "difficulty"),
                            "elevation_evidence": evidence(row, "elevation")}],
        "processing_notes": [route.note] if route.note else [],
    }


def merge(existing, incoming):
    """Stable priority: structured regional distance, then first valid value.

    The only automatic cross-source aliases are reviewed duplicates.
    Preserve both source URLs. Prefer official duration over estimation.
    """
    existing["source_urls"] = sorted(set(existing["source_urls"] + incoming["source_urls"]))
    existing["source_records"].extend(incoming["source_records"])
    if existing["distance_miles"] != incoming["distance_miles"]:
        existing["processing_notes"].append("Conflicting distances; kept first valid distance.")
        return existing
    for field in ("region", "elevation_gain_ft", "trailhead", "description"):
        if existing[field] is None:
            existing[field] = incoming[field]
    if existing["difficulty"] == "unknown":
        existing["difficulty"] = incoming["difficulty"]
    if existing["duration_source"] == "estimated" and incoming["duration_source"] == "official":
        for field in ("duration_average_min", "duration_pessimistic_min", "duration_source",
                      "duration_source_min", "duration_source_max"):
            existing[field] = incoming[field]
    if existing["duration_source"] == "estimated":
        avg, pess = estimate_duration(existing["distance_miles"], existing["difficulty"])
        existing["duration_average_min"] = round(avg, 6)
        existing["duration_pessimistic_min"] = round(pess, 6)
    if incoming["access_status"] == "closed":
        existing["access_status"] = "closed"
    elif existing["access_status"] == "unknown":
        existing["access_status"] = incoming["access_status"]
    existing["access_notes"] = " | ".join(dict.fromkeys(
        n for n in (existing["access_notes"], incoming["access_notes"]) if n)) or None
    existing["processing_notes"].extend(incoming["processing_notes"])
    return existing


def validate(trails, park_codes):
    ids = set()
    for trail in trails:
        key = trail["trail_id"]
        if key in ids or not key or not trail["trail_group_id"] or trail["park_code"] not in park_codes:
            raise ValueError(f"Invalid identity: {key}")
        ids.add(key)
        if trail["difficulty"] not in SPEEDS or trail["trail_type"] not in {"out_and_back", "loop", "unknown"}:
            raise ValueError(f"Invalid route type or difficulty: {key}")
        if trail["access_status"] not in {"open", "closed", "unknown"}:
            raise ValueError(f"Invalid access status: {key}")
        d, a, p = (trail[f] for f in ("distance_miles", "duration_average_min", "duration_pessimistic_min"))
        if not all(math.isfinite(v) and v > 0 for v in (d, a, p)) or a > p:
            raise ValueError(f"Invalid distance or duration: {key}")
        if trail["duration_source"] not in {"official", "estimated"}:
            raise ValueError(f"Invalid duration provenance: {key}")
        if not trail["name"] or not trail["source_urls"] or not all(trail["source_urls"]):
            raise ValueError(f"Missing name or provenance: {key}")



def add_national_trail(by_id, trail):
    """Merge matching named routes only; keep conflicting records as grouped alternatives."""
    base = trail["trail_id"]
    variants = [old for old in by_id.values() if old["trail_group_id"] == trail["trail_group_id"]]
    matches = [old for old in variants
               if old["name"].casefold() == trail["name"].casefold()
               and old["distance_miles"] == trail["distance_miles"]
               and (old["trail_type"] == trail["trail_type"]
                    or "unknown" in (old["trail_type"], trail["trail_type"]))
               and (not old["trailhead"] or not trail["trailhead"]
                    or old["trailhead"].casefold() == trail["trailhead"].casefold())]
    if len(matches) == 1:
        old = matches[0]
        if old["trail_type"] == "unknown":
            old["trail_type"] = trail["trail_type"]
        merge(old, trail)
        return
    if base in by_id:
        n = 2
        while f"{base}_variant_{n}" in by_id:
            n += 1
        trail["trail_id"] = f"{base}_variant_{n}"
        trail["processing_notes"].append("Same-name or ID collision; retained as a separate grouped alternative.")
    by_id[trail["trail_id"]] = trail


def build(raw_dir, parks=None):
    """Build against the supplied catalog; the legacy fixture format is supported."""
    if parks is None:
        raw_parks = json.loads((raw_dir / "parks.json").read_text(encoding="utf-8"))["data"]
        parks = [{"park_code": p["parkCode"], "name": p["fullName"], "states": p["states"],
                  "description": p["description"], "source_url": p["url"]} for p in raw_parks]
    parks = sorted(parks, key=lambda p: p["park_code"])
    codes = {p["park_code"] for p in parks}
    if not codes or len(parks) != len(codes) or not all(codes):
        raise ValueError("Empty or duplicate park catalog.")
    rows, warnings = inspect(raw_dir, codes)
    if warnings:
        raise ValueError("Raw inspection warnings: " + "; ".join(warnings))
    manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
    listing_sources = {}
    for path, meta in sorted(manifest.items()):
        if "/listings/" not in path:
            continue
        for doc in json.loads((raw_dir / path).read_text(encoding="utf-8"))["response"]["docs"]:
            url = doc["PageURL"]
            if isinstance(url, list):
                url = url[0]
            key = (source_park(path), url.rsplit("/", 1)[-1])
            listing_sources.setdefault(key, []).append((path, meta))
    by_id, excluded = {}, []
    for row in rows:
        routes = routes_for(row)
        if not routes:
            reason = ("Published distance range does not identify separate complete routes."
                      if (evidence(row, "park_code"), evidence(row, "name")) in ROUTES
                      else "No reliable complete-activity distance recognized.")
            excluded.append({"park_code": evidence(row, "park_code"), "name": evidence(row, "name"),
                             "source_file": row["source_file"], "reason": reason,
                             "distance_evidence": evidence(row, "distance")})
        for route in routes:
            trail = normalize(row, route)
            source = trail["source_records"][0]
            source["retrieved_at"] = manifest.get(row["source_file"], {}).get("retrieved_at")
            lookup = (trail["park_code"], Path(row["source_file"]).name)
            for path, meta in listing_sources.get(lookup, []):
                trail["source_records"].append({"file": path, "retrieved_at": meta.get("retrieved_at")})
                trail["source_urls"].append(meta["source_url"])
            key = trail["trail_id"]
            if row.get("national_source"):
                add_national_trail(by_id, trail)
            elif key in by_id:
                merge(by_id[key], trail)
            else:
                by_id[key] = trail
    trails = sorted(by_id.values(), key=lambda t: t["trail_id"])
    validate(trails, codes)
    report = {"source_records": len(rows), "activities": len(trails),
              "activities_by_park": dict(Counter(t["park_code"] for t in trails)),
              "duration_sources": dict(Counter(t["duration_source"] for t in trails)),
              "access_statuses": dict(Counter(t["access_status"] for t in trails)),
              "excluded_source_records": excluded,
              "limitations": ["Reviewed snapshot-specific exceptions, not a general-purpose route parser.",
                              "Source availability is not real-time; unknown does not mean open.",
                              "Only recognized complete activities and explicitly quantified variants are retained.",
                              "No geographic overlap detection, exertion model, or recommendation algorithm."]}
    if codes - set(PILOT_CODES):
        report["activities_by_park"] = {code: report["activities_by_park"].get(code, 0) for code in sorted(codes)}
        report["trail_types"] = dict(Counter(t["trail_type"] for t in trails))
        report["difficulty_counts"] = dict(Counter(t["difficulty"] for t in trails))
        report["parks_without_activities"] = [code for code, count in report["activities_by_park"].items() if count == 0]
        report["limitations"].append("New sources exclude identified network totals and explicit multi-day durations; matching complete-route evidence takes priority. Otherwise unambiguous mileage with unspecified direction is treated as one-way and assumes a same-distance return unless explicitly prohibited. This is a modeling assumption, not verified accessibility. Same-name matching is heuristic, not geographic deduplication.")
    return parks, trails, report


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--report-dir", type=Path, default=None)
    parser.add_argument("--pilot", action="store_true", help="Rebuild the pilot into a separate verification directory.")
    args = parser.parse_args()
    args.output_dir = args.output_dir or (PILOT_DIR / "verification" if args.pilot else PROCESSED_DIR)
    args.report_dir = args.report_dir or (PILOT_DIR / "verification" if args.pilot else REPORTS_DIR)
    for destination in (args.output_dir, args.report_dir):
        if destination.resolve().is_relative_to(args.raw_dir.resolve()):
            parser.error("Output directory cannot be inside raw data.")
    if args.pilot:
        catalog_path = PILOT_DIR / "parks.json"
    else:
        catalog_path = PROCESSED_DIR / "parks.json"
    if not catalog_path.is_file():
        parser.error("Park catalog missing; run fetch_parks first, or use --pilot.")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    parks, trails, report = build(args.raw_dir, catalog)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.report_dir.mkdir(parents=True, exist_ok=True)
    write_json(args.output_dir / "parks.json", parks)
    write_json(args.output_dir / "trails.json", trails)
    write_json(args.report_dir / "preprocessing_report.json", report)
    print(f"Source records: {report['source_records']}; standardized activities: {len(trails)}")
    print(f"Excluded source records: {len(report['excluded_source_records'])}")
    print("By park:", report["activities_by_park"])
    print("Duration sources:", report["duration_sources"])
    print("Access statuses:", report["access_statuses"])
    print(f"Results written to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
