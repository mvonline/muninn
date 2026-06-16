"""
Tracks the last successful ingestion timestamp per space key.
Stored as JSON files in STATE_DIR (mounted as a Docker volume).
"""
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from config import cfg

log = logging.getLogger(__name__)


def get_last_run(space_key: str) -> datetime | None:
    """Return the UTC datetime of the last successful run for this space, or None."""
    path = _state_path(space_key)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        return datetime.fromisoformat(data["last_run"]).astimezone(timezone.utc)
    except Exception as exc:
        log.warning("Could not read state for %s: %s", space_key, exc)
        return None


def record_run(space_key: str) -> None:
    """Record the current UTC time as the last successful run for this space."""
    path = _state_path(space_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"last_run": datetime.now(timezone.utc).isoformat()}))
    log.debug("State saved for space %s", space_key)


def _state_path(space_key: str) -> Path:
    return Path(cfg.STATE_DIR) / f"confluence_{space_key}.json"
