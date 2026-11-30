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

**Preliminary fields:** trail ID, trail name, park code, trail type, source-reported distance, complete hiking distance, difficulty, elevation gain, estimated duration, and exertion cost. The final schema depends on the available data. At this stage of the discussion, the proposed dictionary-based organization, class structure, JSON persistence, and separation of raw and derived values were design suggestions rather than finalized decisions.

### Follow-up discussion: initial dataset and acquisition workflow
I selected five national parks for the initial dataset and asked ChatGPT to propose a data acquisition workflow for my review.

**Initial dataset scope:** Yellowstone (`yell`), Yosemite (`yose`), Mount Rainier (`mora`), Zion (`zion`), and Great Smoky Mountains (`grsm`).

**AI assistance:** ChatGPT proposed using the NPS Data API for park metadata and scraping official NPS day-hiking pages for visitor-oriented trail information. It explained why these pages are better suited to complete hiking activities than GIS records of physical trail segments, and recommended a semi-automated acquisition process with human review when needed.

**Accepted decisions:**
- Prioritize official NPS sources; use the NPS API for park information and official hiking webpages for trail records. Do not use GIS data in the first version.
- Preserve unmodified API responses and downloaded webpages locally. Retain source URLs and retrieval dates for traceability.
- Use a semi-automated acquisition workflow and a common interface for the five parks, allowing park-specific extraction where necessary.
- Use JSON for the eventual standardized dataset, and keep data acquisition and updates independent of the user-facing planner.
- Focus on reliably identifiable complete day hikes rather than claiming exhaustive coverage of every physical trail. Do not invent missing source values.
- Keep exertion calculations and conversion to half-hour planning intervals outside the acquisition module.

**Deferred decisions:** I agreed with the general acquisition approach but explicitly postponed discussion of data cleaning and preprocessing until we have inspected real downloaded data. Specific parsing rules, missing-value handling, duplicate detection, unit conversion, distance interpretation, validation rules, and the final database schema are not yet finalized.

**Rationale and status:** The revised approach matches the complete-hiking-activity model and avoids unnecessary GIS topology processing. Official hiking webpages were identified and sample records were discussed, but bulk retrieval and field coverage for all five parks have not yet been validated. No downloader has been implemented. The next step is to obtain NPS API access and download raw API responses and hiking webpages; API credentials must not be committed to the repository.

### Pending decisions
- Confirm the database schema and in-memory organization; JSON is accepted as the planned persistence format.
- Define data cleaning and preprocessing rules after inspecting the raw data.
- Decide whether to include point-to-point hiking activities.
- Successfully retrieve real trail records and verify the available fields and data quality.
- Define the physical exertion model, including how trail distance and difficulty contribute to it.
- Define what makes one combination preferable to another.
- Decide how to account for travel between trailheads and other time constraints.
- Select the data structure and algorithm, justify them against a straightforward alternative, and define the evaluation strategy.

No application source code or tests were implemented during this session. The complete-hiking-activity representation has been agreed upon; the detailed data model, algorithm, and final implementation scope remain open.

## Session 2 — 2026-11-27

**AI tool:** ChatGPT

### Request
I asked ChatGPT to guide the initial NPS API connection, help configure local API credentials in WSL, and inspect the actual park metadata returned by the API.

### AI assistance
- Recommended storing the API key in a local `.env` file and excluding it from Git using `.gitignore`, rather than entering the key in every terminal session or embedding it in source code.
- Provided shell commands to load the credentials, request park metadata from the NPS `/parks` endpoint using an HTTP authentication header, format the response as JSON, and verify the returned park codes and names.
- Suggested storing the response in `data/raw/parks.json` and inspected the committed JSON through the GitHub connection.
- Confirmed that the response contains five park records with a consistent set of 28 fields. Identified candidate metadata fields for the future database and noted that the `activities` field describes activity categories, not individual hiking trails.

### What I kept, changed, and why
- Obtained an NPS API key and chose to store it in a local `.env` file in the repository root for convenient reuse. Created and pushed a `.gitignore` containing the `.env` exclusion. ChatGPT verified the committed ignore rule; it did not inspect the key or verify the entire Git history for accidental credential exposure.
- Ran the API request locally in WSL, saved the formatted JSON response, and verified that all five selected park codes (`grsm`, `mora`, `yell`, `yose`, `zion`) were returned.
- Moved the response to `data/raw/parks.json` and committed it to GitHub. The JSON was formatted for readability but its data fields were not cleaned or removed.
- Retained the previously agreed API-plus-web-scraping approach because the retrieved park metadata does not contain individual trail distances, difficulties, estimated durations, or elevation gains.
- Kept the final metadata field selection and preprocessing rules undecided until the raw hiking data is also available.

### Follow-up discussion: initial hiking webpage acquisition

**Request:** I asked ChatGPT to guide the next data acquisition step and help verify whether trail information is available directly in the official NPS HTML.

**AI assistance:**
- Suggested starting with Mount Rainier's official day-hiking page (https://www.nps.gov/mora/planyourvisit/day-hiking-at-mount-rainier.htm) before attempting bulk retrieval for all five parks.
- Provided WSL commands using `curl` to download the page and `grep` to inspect a representative trail record and its surrounding HTML.
- Identified the five table cells in the Naches Peak Loop Trail record: trail name (with a detail-page link), description, trailhead, distance, and estimated duration.
- Suggested using ordinary HTTP requests and BeautifulSoup for static HTML parsing, without browser automation for this verified example.

**What I kept, changed, and why:**
- Downloaded the original webpage in WSL to `data/raw/mora/day_hiking.html`, inspected the HTML using the suggested commands, and committed the file to GitHub. ChatGPT subsequently verified the relevant lines in the committed file.
- Confirmed that the Naches Peak Loop Trail record contains a trailhead of Chinook Pass/Tipsoo Lake, a round-trip distance of 3.5 miles (5.6 km), and an estimated duration of 2 hours. The explicit round-trip distance supports the previously accepted complete-hiking-activity representation.
- Retained the static HTML acquisition approach because the required name, distance, and duration for this example are present in the downloaded HTML rather than requiring JavaScript execution.
- Continued to defer parsing and cleaning rules until more raw data are available. Difficulty and elevation gain were not present in this inspected table row; their availability elsewhere has not yet been established.

### Follow-up discussion: first automated downloader implementation

**Request:** I asked ChatGPT to start implementing the raw data acquisition module and to consult me about decisions requiring further requirements.

**AI assistance and implementation:**
- Checked the official hiking indexes and their linked regional pages for the five selected parks. Created `scripts/fetch_data.py` with an explicit initial list of 23 HTML URLs: eight for Yellowstone, seven for Yosemite, one for Mount Rainier, six for Zion, and one for Great Smoky Mountains.
- Implemented retrieval of park metadata with the NPS API key read from the local environment or `.env`, basic response validation, raw response-body storage, source and UTC retrieval timestamp tracking, and per-source error handling.
- Chose conservative implementation defaults: skip existing nonempty snapshots unless `--refresh` is supplied, use temporary files before replacing snapshots, keep credentials out of URLs, and make webpage requests sequentially with a short delay. Older manual snapshots have unknown retrieval timestamps. These defaults are proposed implementation choices and can be revised after student review.
- Added `requirements.txt`, `.env.example`, README instructions, and ignore rules for Python caches and the local virtual environment.
- Wrote six offline pytest tests for park-code validation, snapshot preservation, failed refreshes, raw-byte preservation and provenance, API authentication, and rejection of non-HTML responses.

**Status and review:** ChatGPT committed the initial implementation and tests to GitHub. I have not yet run or reviewed the new code. The tests and live automated downloads have not been executed or verified. No actual API key was shared with ChatGPT. The URL list is an initial collection of indexes and regional pages, not a complete inventory of individual hiking activities. Yellowstone may require detail pages for distance and difficulty; Great Smoky Mountains may require another official data endpoint for its dynamically loaded list. The decision about collecting individual detail pages and dynamic content remains open. Data extraction, cleaning, normalization, exertion modeling, and route-combination optimization are still deferred.

### Current status and next steps
- NPS API connectivity, the five-park metadata dataset, and a representative Mount Rainier static HTML trail record have been verified manually.
- The initial downloader and six offline tests have been implemented and committed, but not executed.
- Next, run the tests and downloader in WSL, inspect the acquired pages and failures, and review the need for additional trail-detail sources.
- The final database schema, data cleaning rules, and planning algorithm remain open.

## Session 3 — 2026-11-30

**AI tool:** ChatGPT

### Request
I asked ChatGPT to check the project's progress, guide the first batch acquisition of official hiking webpages, and inspect the downloaded data before designing the preprocessing stage.

### AI assistance
- Reviewed the repository and previous development log to identify the outstanding downloader verification work.
- Suggested checking the number of downloaded HTML files against the configured source list and committing the raw snapshots.
- Inspected the committed acquisition manifest and all 23 HTML files, comparing their structure and identifying the availability and limitations of trail-related fields.

### What I kept, changed, and why
- Ran the previously implemented downloader in WSL. It reported `Acquisition finished: 0 failed source(s).` I confirmed that 23 HTML files were present and committed the raw data to GitHub.
- Retained the snapshot-based acquisition workflow. The manifest records the configured source URLs and retrieval timestamps for newly downloaded pages; the earlier manually downloaded park metadata and Mount Rainier page have unknown timestamps.
- Kept data acquisition separate from preprocessing, since a successful HTTP download does not guarantee that the desired hiking information is present.

### Data inspection findings
- **Yellowstone:** The seven regional pages contain 49 listed hiking activities in total. Their static activity cards contain names, estimated duration ranges, descriptions, and links to individual activity pages. Distance and difficulty often require the detail pages.
- **Yosemite:** The pages contain both tables and structured text, with varying availability of distance, difficulty, elevation gain, and duration. Some records describe multiple route variants or one-way distances that require careful interpretation.
- **Mount Rainier:** Five regional tables contain 22 named hiking entries and two additional alternative-route information rows. Distance and estimated duration are generally available, while difficulty and elevation gain are not standard table fields. Some entries or access routes have closure notices.
- **Zion:** Several wilderness pages provide distance, elevation change, and duration as static text, but the Zion Canyon and Kolob Canyons listings use JavaScript-populated results. Some distances and times refer to one-way trips.
- **Great Smoky Mountains:** The downloaded day-hikes page contains an empty results list intended to be populated by JavaScript, so the static HTML alone does not supply the desired trail records.

These findings are preliminary inspections, not a finalized trail inventory or a measured field-completeness report.

### Proposed next steps (pending my approval)
- Download the Yellowstone activity detail pages to supplement the regional listings.
- Investigate official data endpoints for the dynamic Zion and Great Smoky Mountains listings before considering browser automation or manual extraction as alternatives.
- Retain the existing Yosemite and Mount Rainier snapshots for the initial extraction experiments.
- Finalize extraction, validation, and preprocessing rules after obtaining the supplementary data.

### Current status
The first batch acquisition has completed successfully, and ChatGPT inspected the committed raw files. The six offline pytest test results have not been confirmed. No new application code or preprocessing rules were implemented in this session. The supplementary acquisition strategy, final schema, exertion model, and planning algorithm remain undecided.

### Follow-up discussion: supplementary acquisition implementation

**Request:** I asked ChatGPT to continue supplementary data acquisition following the first inspection of the 23 raw webpages.

**AI assistance and implementation:**
- Rediscovered 49 Yellowstone activity detail links from the seven downloaded regional pages and checked the official Cascade Lake Trail detail page, which reports a 4.4-mile there-and-back hike, a 2–3 hour duration, and an easy difficulty.
- Found the public `/solr/` listing query configurations embedded in the downloaded Zion and Great Smoky Mountains HTML. The configured page-ID counts are 14 for Zion Canyon, 3 for Kolob Canyons, and 39 for Great Smoky Mountains. These are query targets, not confirmed returned records.
- Implemented `scripts/fetch_supplementary.py` as a separate acquisition stage. It discovers links from local snapshots, attempts to retrieve listing JSON, validates the expected record count and official detail URLs, downloads linked activity pages, and extends the existing provenance manifest.
- Reused the existing snapshot-preservation behavior and request delay. Added seven offline pytest cases in `tests/test_fetch_supplementary.py` and documented the command in README.md.

**What I kept and why:** I authorized continuation of supplementary acquisition. The implementation retains official NPS sources, raw snapshots, and separation of acquisition from preprocessing. ChatGPT selected direct HTTP access to the public website search endpoint as the first attempt, avoiding browser automation and additional Python dependencies. No data normalization or exertion model was introduced.

**Limitations:** The live `/solr/` response could not be verified in ChatGPT's browsing environment. The expected `response.docs` JSON structure is an implementation assumption that must be tested in WSL. The script preserves valid JSON for inspection and reports unrecognized or incomplete responses rather than silently accepting them. The new code and tests have not yet been executed. The 105 combined activity targets are not a verified final trail count.

### Updated status
The initial batch acquisition is complete and the supplementary downloader has been implemented and committed. The next step is to run the offline tests and supplementary acquisition locally, review the listing responses and any failures, and commit the resulting snapshots. Final preprocessing rules, database schema, exertion model, and planning algorithm remain open.

### Follow-up discussion: supplementary acquisition verification

**Request:** I asked ChatGPT to record the completed supplementary download after running the program locally and pushing the raw data to GitHub.

**What I completed:** I ran the supplementary acquisition workflow in WSL, reported that it succeeded, and committed the resulting raw snapshots to the project repository.

**AI assistance and verification:**
- Checked the committed `data/raw/manifest.json` and confirmed that it lists 105 supplementary activity detail HTML files: 49 for Yellowstone, 17 for Zion, and 39 for Great Smoky Mountains.
- Retrieved and parsed all five committed dynamic-listing JSON files. Each contained the expected number of records in `response.docs`, matching `response.numFound`: 5 easy, 6 moderate, and 3 strenuous Zion Canyon activities; 3 Kolob Canyons activities; and 39 Great Smoky Mountains activities.
- Confirmed that the website's public `/solr/` endpoint returned usable JSON in the local acquisition workflow. The previously unverified response-format assumption is therefore supported by the actual saved responses, without requiring browser automation.
- Verified that the manifest now contains 134 source entries: 1 park metadata JSON, 23 initial hiking HTML pages, 5 supplementary listing JSON files, and 105 supplementary detail HTML files.

**What I kept and why:** The supplementary acquisition results are retained as raw snapshots with provenance, consistent with the previously agreed design. There is no immediate need to introduce Selenium or Playwright for these listings. The 105 activity detail pages are source records, not necessarily 105 distinct, eligible complete hiking activities.

**Current limitations and next steps:** The first and supplementary acquisition runs have been reported successful. The manifest counts and all five listing responses were verified through GitHub; the contents and field completeness of all 105 detail pages have not yet been systematically inspected. The exact pytest output has not been provided, so the status of the 13 offline tests is not independently confirmed. Next, inspect the complete raw dataset, quantify field availability, and agree on extraction and preprocessing rules before implementing them. The final database schema, exertion model, optimization objective, and algorithm remain undecided.
