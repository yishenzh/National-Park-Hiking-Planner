# AI Usage Log

> This log was drafted with ChatGPT's assistance based on the actual project discussions and is subject to student review.

## Session 1 — 2026-11-26

**AI tool:** ChatGPT

### Request
I asked ChatGPT to interpret the SI 507 capstone specification, propose a code maintenance workflow, investigate real National Park Service (NPS) trail data sources, and help refine the project's scope and user-facing requirements.

### AI assistance
- Explained the course's AI-assisted development expectations, including SPEC.md, pytest, and AI_LOG.md.
- Proposed a GitHub-based development workflow and a preliminary modular repository structure.
- Identified the NPS Data API and public trail GIS datasets as potential sources. Dataset metadata was discussed, but actual trail records were not successfully downloaded or validated during the session.
- Compared graph-based routing with a trail-combination optimization problem and suggested exhaustive search, greedy algorithms, and dynamic programming as candidate approaches.

### What I kept, changed, and why
- Kept GitHub as the central project repository and connected it to ChatGPT to support collaborative development.
- Changed the original scope from graph-based routing across trails to recommending combinations of independent trails. I chose not to include cross-trail routing to reduce unnecessary geographic and implementation complexity.
- Defined the primary interaction: users select a national park, an available time window, and an acceptable level of physical exertion; the system recommends suitable trail combinations.
- Proposed dividing a day into 48 half-hour intervals to simplify time-budget representation. The exact rounding policy is not yet decided.
- Considered constrained optimization instead of shortest-path algorithms because the revised goal is to select combinations under resource constraints, rather than find a path through connected trails.
- Kept park identifiers, trail identifiers and names, distance, difficulty, and estimated duration as the preliminary data requirements. Difficulty and duration may be derived rather than directly supplied by the data source.

### Follow-up discussion: database structure and trail semantics
I asked ChatGPT to help determine what information the database should maintain and how to represent a trail as an independent hiking activity.

**AI assistance:** ChatGPT proposed organizing trails by national park, using nested dictionaries and domain objects (`ParkDatabase`, `NationalPark`, and `Trail`), separating source data from derived values, and using local JSON for persistence. It also explained the difference between a physical trail and a complete hiking activity, using out-and-back, loop, and point-to-point examples.

**Accepted decision:** I agreed that each `Trail` should represent one complete, independently selectable hiking activity. For an out-and-back hike, the distance, estimated duration, and exertion must include both directions; for a loop, they must cover one complete circuit. If a source already reports a round-trip distance, it must not be doubled again. Point-to-point hikes may require transportation arrangements, so their inclusion remains undecided. This distinction prevents underestimating the costs of a recommended combination.

**Preliminary fields:** trail ID, trail name, park code, trail type, source-reported distance, complete hiking distance, difficulty, elevation gain, estimated duration, and exertion cost. The final schema depends on the available data. The proposed dictionary-based organization, class structure, JSON persistence, and separation of raw and derived values remain design suggestions rather than finalized decisions.

### Pending decisions
- Confirm the database schema, storage format, and in-memory organization.
- Decide whether to include point-to-point hiking activities.
- Successfully retrieve real trail records and verify the available fields and data quality.
- Define the physical exertion model, including how trail distance and difficulty contribute to it.
- Define what makes one combination preferable to another.
- Decide how to account for travel between trailheads and other time constraints.
- Select the data structure and algorithm, justify them against a straightforward alternative, and define the evaluation strategy.

No application source code or tests were implemented during this session. The complete-hiking-activity representation has been agreed upon; the detailed data model, algorithm, and final implementation scope remain open.

