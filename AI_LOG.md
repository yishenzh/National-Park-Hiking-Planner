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

### Pending decisions
- Successfully retrieve real trail records and verify the available fields and data quality.
- Define the physical exertion model, including how trail distance and difficulty contribute to it.
- Define what makes one combination preferable to another.
- Decide how to account for travel between trailheads and other time constraints.
- Select the data structure and algorithm, justify them against a straightforward alternative, and define the evaluation strategy.

No application source code or tests were implemented during this session. The algorithm, data model, and final implementation scope remain open.

