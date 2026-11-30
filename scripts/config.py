"""Central data paths. Pilot and nationwide outputs must never overlap."""
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
RAW_PARKS_DIR = RAW_DIR / "parks"
RAW_HIKING_DIR = RAW_DIR / "hiking"
PROCESSED_DIR = DATA_DIR / "processed"
REPORTS_DIR = DATA_DIR / "reports"
PILOT_DIR = DATA_DIR / "pilot"
PILOT_CODES = ("yell", "yose", "mora", "zion", "grsm")
PARKS_URL = "https://developer.nps.gov/api/v1/parks"
TIMEOUT = 30
REQUEST_DELAY = 1.0
