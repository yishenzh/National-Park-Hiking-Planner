"""Shared snapshot acquisition helpers; no park-specific logic."""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from scripts.config import TIMEOUT

def write_atomic(path, content):
    """Replace a file only after its complete byte content has been written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary_path = Path(temporary.name)
        try:
            temporary.write(content)
            temporary.flush()
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def fetch_html(session, url):
    """Return original HTML bytes, not a parsed or rewritten document."""
    response = session.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "").lower()
    if response.status_code != 200 or "text/html" not in content_type:
        raise ValueError("Expected an HTTP 200 HTML response.")
    if b"<html" not in response.content.lower():
        raise ValueError("Response does not appear to contain an HTML document.")
    return response.content


def save_snapshot(raw_dir, relative_path, source_url, download, manifest, refresh):
    """Keep existing files by default; record provenance only when known.

    A failed download or validation leaves an existing snapshot untouched.
    Older manually downloaded files have an unknown retrieval timestamp.
    """
    path = raw_dir / relative_path
    key = relative_path.as_posix()
    if not refresh and path.is_file() and path.stat().st_size > 0:
        manifest.setdefault(key, {"source_url": source_url, "retrieved_at": None})
        print(f"SKIP  {key} (existing file)")
        return False

    content = download()
    write_atomic(path, content)
    manifest[key] = {
        "source_url": source_url,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
    print(f"SAVED {key} ({len(content)} bytes)")
    return True


def save_manifest(raw_dir, manifest):
    """Save the source URLs and retrieval timestamps separately from raw data."""
    content = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    write_atomic(raw_dir / "manifest.json", content)


