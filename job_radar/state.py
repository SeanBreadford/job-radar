"""Remembers which jobs were already posted, in state/seen.json (committed by the workflow)."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

KEEP_DAYS = 120  # forget jobs this long after we last saw them, so the file stays small


def load(path: Path) -> dict[str, str] | None:
    """Job key -> date last seen. None means there is no state yet (first run)."""
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, seen: dict[str, str], today: date | None = None) -> None:
    cutoff = ((today or date.today()) - timedelta(days=KEEP_DAYS)).isoformat()
    seen = {k: v for k, v in sorted(seen.items()) if v >= cutoff}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, indent=1) + "\n", encoding="utf-8")
