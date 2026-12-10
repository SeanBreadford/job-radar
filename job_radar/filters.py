"""Decides which jobs are worth posting, using the [filters] table in config.toml."""
from __future__ import annotations

import re
from datetime import date, timedelta

from .models import Job


def _has(text: str, words: list[str]) -> bool:
    """True if any of the words appears in text (case-insensitive).

    Words of three letters or fewer ("uk", "vp") must match whole words, so "uk"
    doesn't match "duke". Longer entries match anywhere, so "anim" catches
    "animator" and "animation".
    """
    text = text.lower()
    for w in words:
        w = w.lower().strip()
        if not w:
            continue
        if len(w) <= 3:
            if re.search(rf"\b{re.escape(w)}\b", text):
                return True
        elif w in text:
            return True
    return False


def in_uk(job: Job, f: dict) -> bool:
    # Titles count too: international boards post things like "Freelance: CG - Chicago"
    # with the location just "Remote".
    if _has(job.location + " " + job.title, f.get("non_uk_locations", [])):
        return False
    return _has(job.location, f["uk_locations"])


def keep(job: Job, f: dict) -> bool:
    """Rules for every source: has a link, is UK or remote, and isn't too senior."""
    if not job.title or not job.url:
        return False
    level = job.level
    if level and _has(level, f.get("exclude_levels", [])) and not _has(level, f["sheet_levels"]):
        return False
    if _has(job.title, f["exclude_title"]) and not _has(job.title, f.get("always_keep_title", [])):
        return False
    return in_uk(job, f)


def keep_sheet(job: Job, f: dict, today: date | None = None) -> bool:
    """Extra rules for the listings sheet, which covers every country and level."""
    if not keep(job, f) or not _has(job.level, f["sheet_levels"]):
        return False
    max_age = timedelta(days=f.get("sheet_max_age_days", 21))
    return job.posted is None or (today or date.today()) - job.posted <= max_age


def star(job: Job, f: dict) -> Job:
    """Mark the best fits, so they stand out in Discord."""
    job.starred = _has(job.title, f.get("star_title", []))
    return job
