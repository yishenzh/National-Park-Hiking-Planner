"""Offline interactive console for the National Park Hiking Planner."""

from math import isfinite
from time import perf_counter

from . import HikingPlanner, ParkDatabase


MAIN_MENU = """=== National Park Hiking Planner ===

1. Explore National Parks
2. Browse Hiking Trails
3. Plan a Hike
0. Exit"""

EXPLORE_MENU = """=== Explore National Parks ===

1. List all national parks
2. Search parks by name
3. Search parks by state
4. View park details
0. Back to main menu"""

BROWSE_MENU = """=== Browse Hiking Trails ===

1. List all trails
2. Search trails by name
3. Filter trails
4. View trail details
0. Back to main menu"""

NO_DATA = "No trail data collected for this park in the saved snapshot."
ACCESS_NOTICE = "Access status is historical, not live. Unknown does not mean open."


class _Back(Exception):
    """Cancel the current action without exiting the application."""


def _ask(prompt):
    answer = input(prompt).strip()
    if answer.casefold() == "back":
        raise _Back
    return answer


def _choice(prompt, choices, *, default=None, cancellable=True):
    while True:
        answer = _ask(prompt) if cancellable else input(prompt).strip()
        if not answer and default is not None:
            return default
        if answer in tuple(choices):
            return answer
        print("Invalid choice. Please try again.")


def _keyword(prompt):
    while True:
        answer = _ask(prompt)
        if answer:
            return answer.casefold()
        print("Enter a nonempty search keyword.")


def _number(prompt, *, maximum=None, optional=False):
    while True:
        answer = _ask(prompt)
        if optional and not answer:
            return None
        try:
            number = float(answer)
            if isfinite(number) and number >= 0 and (maximum is None or number <= maximum):
                return number
        except ValueError:
            pass
        bound = f" between 0 and {maximum:g}" if maximum is not None else " (0 or greater)"
        print(f"Enter a finite number{bound}.")


def _optional_enum(prompt, choices):
    while True:
        answer = _ask(prompt).casefold()
        if not answer:
            return None
        if answer in tuple(choices):
            return answer
        print("Choose one of: " + ", ".join(choices) + ", or leave blank.")


def _park(db):
    while True:
        code = _ask("Park code (or back; use Explore to find codes): ").casefold()
        try:
            return db.get_park(code)
        except KeyError:
            print("Unknown park code. Please try again.")


def _fmt(value):
    """Display source-scale quantities without unnecessary trailing zeros."""
    return f"{value:.6f}".rstrip("0").rstrip(".")


def _show_parks(parks):
    parks = sorted(parks, key=lambda p: (p.name.casefold(), p.park_code))
    print(f"Parks found: {len(parks)}")
    for park in parks:
        count = len(park.get_trails())
        coverage = f"{count} collected trails" if count else "No trail data collected"
        print(f"[{park.park_code}] {park.name} | {park.states or 'Unknown state'} | {coverage}")


def _show_park(park):
    print(f"\n{park.name} [{park.park_code}]")
    print(f"States: {park.states or 'Unknown'}")
    print(f"Official park page: {park.source_url}")
    print(f"Description: {park.description or 'Not available'}")
    print(f"Collected trails: {len(park.get_trails())}")
    print(f"Eligible trails (under snapshot policy): {len(park.get_eligible_trails())}")
    if not park.get_trails():
        print(NO_DATA)
    print(ACCESS_NOTICE)


def _state():
    while True:
        state = _ask("Two-letter state/territory abbreviation: ").upper()
        if len(state) == 2 and state.isascii() and state.isalpha():
            return state
        print("Enter a two-letter abbreviation, such as WY or CA.")


def _explore(db):
    while True:
        print("\n" + EXPLORE_MENU)
        choice = _choice("Select an option: ", "01234", cancellable=False)
        if choice == "0":
            return
        print("Enter back at an input prompt to cancel the action.")
        try:
            if choice == "1":
                _show_parks(db.list_parks())
            elif choice == "2":
                _show_parks(db.search_parks(_keyword("Park name (or part of name): ")))
            elif choice == "3":
                state = _state()
                _show_parks(p for p in db.list_parks()
                            if state in {s.strip().upper() for s in p.states.split(",")})
            else:
                _show_park(_park(db))
        except _Back:
            continue


def _show_trails(trails):
    trails = sorted(trails, key=lambda t: (t.name.casefold(), t.trail_id))
    print(f"Trails found: {len(trails)}")
    for trail in trails:
        print(f"[{trail.trail_id}] {trail.name} | {_fmt(trail.distance_miles)} mi"
              f" | {trail.difficulty} | avg {_fmt(trail.get_duration())} min"
              f" | pess {_fmt(trail.get_duration('pessimistic'))} min"
              f" | {trail.access_status}")
    print(ACCESS_NOTICE)


def _show_trail(trail):
    print(f"\n{trail.name} [{trail.trail_id}]")
    print(f"Group: {trail.trail_group_id}")
    print(f"Distance (complete hike): {_fmt(trail.distance_miles)} mi")
    print(f"Route type: {trail.trail_type}")
    print(f"Difficulty: {trail.difficulty}")
    for title, mode in (("Average", "average"), ("Pessimistic", "pessimistic")):
        print(f"{title} duration: {_fmt(trail.get_duration(mode))} min "
              f"(budgeted: {trail.get_time_slots(mode) * 30} min)")
    print(f"Duration source: {trail.duration_source}")
    print(f"Relative exertion: {_fmt(trail.get_exertion_points())} points "
          f"(budgeted: {_fmt(trail.get_exertion_units() / 2)} points)")
    elevation = "Not available" if trail.elevation_gain_ft is None else f"{_fmt(trail.elevation_gain_ft)} ft"
    print(f"Elevation gain: {elevation}")
    print(f"Region: {trail.region or 'Not available'}")
    print(f"Trailhead: {trail.trailhead or 'Not available'}")
    print(f"Access: {trail.access_status}")
    print(f"Access notes: {trail.access_notes or 'Not available'}")
    print(f"Description: {trail.description or 'Not available'}")
    for url in trail.source_urls:
        print(f"Source: {url}")
    for note in trail.processing_notes:
        print(f"Processing note: {note}")
    print(ACCESS_NOTICE)


def _trail(park):
    while True:
        trail_id = _ask("Trail ID (as shown in the list): ")
        try:
            return park.get_trail(trail_id)
        except KeyError:
            print("Unknown trail ID in this park. Please try again.")


def _duration_mode():
    print("\nDuration mode:\n1. Average\n2. Pessimistic")
    return {"1": "average", "2": "pessimistic"}[_choice("Select duration mode: ", "12")]


def _filter(park):
    """Inclusive AND filters on individual hikes, without optimization."""
    print("Leave a filter blank to skip it.")
    difficulty = _optional_enum("Difficulty (easy/normal/hard/unknown): ",
                                ("easy", "normal", "hard", "unknown"))
    distance = _number("Maximum complete distance (miles): ", optional=True)
    minutes = _number("Maximum modeled hiking time (minutes): ", optional=True)
    mode = _duration_mode() if minutes is not None else "average"
    access = _optional_enum("Access status (open/closed/unknown): ",
                            ("open", "closed", "unknown"))
    _show_trails(t for t in park.get_trails()
                 if (difficulty is None or t.difficulty == difficulty)
                 and (distance is None or t.distance_miles <= distance)
                 and (minutes is None or t.get_duration(mode) <= minutes)
                 and (access is None or t.access_status == access))


def _browse(db):
    print("\n=== Browse Hiking Trails ===")
    park = _park(db)
    if not park.get_trails():
        print(NO_DATA)
        return
    while True:
        print("\n" + BROWSE_MENU)
        print(f"Selected park: {park.name} [{park.park_code}]")
        choice = _choice("Select an option: ", "01234", cancellable=False)
        if choice == "0":
            return
        print("Enter back at an input prompt to cancel the action.")
        try:
            if choice == "1":
                _show_trails(park.get_trails())
            elif choice == "2":
                keyword = _keyword("Trail name (or part of name): ")
                _show_trails(t for t in park.get_trails() if keyword in t.name.casefold())
            elif choice == "3":
                _filter(park)
            else:
                _show_trail(_trail(park))
        except _Back:
            continue


def _show_plan(plan, elapsed):
    print("\n=== Hiking Plan ===")
    print(f"Duration mode: {plan.duration_mode} | Objective: {plan.objective} | Algorithm: {plan.algorithm}")
    if plan.algorithm == "greedy":
        print("Greedy is an approximate heuristic, not a guarantee of optimality.")
    else:
        print("Optimal under the discrete planning model.")
    if not plan.trails:
        print("No feasible nonempty trail combination fits the selected constraints.")
    for trail in plan.trails:
        print(f"- {trail.name} [{trail.trail_id}] | {_fmt(trail.distance_miles)} mi"
              f" | {trail.get_time_slots(plan.duration_mode) * 30} budgeted min"
              f" | {_fmt(trail.get_exertion_units() / 2)} budgeted points"
              f" | time source: {trail.duration_source} | access: {trail.access_status}")
        for url in trail.source_urls:
            print(f"  Source: {url}")
        if trail.access_notes:
            print(f"  Access notes: {trail.access_notes}")
    print(f"Trail count: {plan.trail_count}")
    print(f"Total distance: {_fmt(plan.total_distance_miles)} mi")
    print(f"Modeled hiking time: {_fmt(plan.estimated_time_min)} min")
    print(f"Budgeted time: {plan.total_time_min} / {_fmt(plan.time_budget_min)} min")
    print(f"Raw relative exertion: {_fmt(plan.raw_exertion_points)} points")
    print(f"Budgeted exertion: {_fmt(plan.total_exertion_points)} / {_fmt(plan.exertion_budget_points)} points")
    print(f"Recommendation runtime: {elapsed * 1000:.3f} ms")
    if plan.unknown_access_trails:
        print(f"Warning: {len(plan.unknown_access_trails)} selected trail(s) have unknown access.")
    print(ACCESS_NOTICE)
    print("This is a selection, not an itinerary. Transfer time is excluded; check current NPS conditions.")


def _plan(db):
    print("\n=== Plan a Hike ===")
    print("Enter back at any input prompt to return to the main menu.")
    park = _park(db)
    if not park.get_trails():
        print(NO_DATA)
        return
    print(f"Selected park: {park.name} [{park.park_code}]")
    minutes = _number("Available time (minutes, 0-1440): ", maximum=1440)
    print("Relative exertion = complete miles x difficulty weight (easy 1, normal/unknown 1.5, hard 2).")
    print("Planning rounds each hike up to 30-minute and 0.5-point units.")
    points = _number("Exertion budget (relative points, >= 0): ")
    mode = _duration_mode()
    print("\nOptimization objective:\n1. Maximize trail count\n2. Maximize total distance")
    objective = {"1": "count", "2": "distance"}[_choice("Select objective: ", "12")]
    print("\nAlgorithm:\n1. Dynamic programming (recommended)\n2. Greedy\n3. Brute force (5-second watchdog)")
    algorithm = {"1": "dp", "2": "greedy", "3": "brute_force"}[
        _choice("Select algorithm [1]: ", "123", default="1")]
    planner = HikingPlanner(park)
    start = perf_counter()
    try:
        plan = planner.recommend(minutes, points, duration_mode=mode,
                                 objective=objective, algorithm=algorithm)
    except TimeoutError:
        print("TIMEOUT: exhaustive search did not complete. No exact result is available; try DP.")
        print(f"Elapsed runtime: {(perf_counter() - start) * 1000:.3f} ms")
        return
    elapsed = perf_counter() - start
    _show_plan(plan, elapsed)


def run_cli(db):
    """Run the three interaction modes against an already loaded database."""
    print("Offline NPS snapshot. Trail coverage is incomplete.")
    try:
        while True:
            print("\n" + MAIN_MENU)
            choice = _choice("Select an option: ", "0123", cancellable=False)
            if choice == "0":
                break
            try:
                if choice == "1":
                    _explore(db)
                elif choice == "2":
                    _browse(db)
                else:
                    _plan(db)
            except _Back:
                continue
    except (EOFError, KeyboardInterrupt):
        print()
    print("Goodbye!")


def main():
    """Load the committed database once and launch the interactive application."""
    try:
        db = ParkDatabase.load()
    except (OSError, ValueError) as exc:
        print(f"Could not load the hiking database: {exc}")
        return 1
    run_cli(db)
    return 0
