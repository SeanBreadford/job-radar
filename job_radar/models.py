from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Job:
    source: str  # the [[sources]] name it came from
    company: str
    title: str
    url: str
    location: str = ""
    level: str = ""  # experience level, when the source gives one
    posted: date | None = None
    closes: date | None = None  # application deadline, when the source gives one
    remote: bool = False
    starred: bool = field(default=False, compare=False)

    @property
    def key(self) -> str:
        """Stable id used to remember which jobs were already posted.

        Built from the cleaned-up link, so the same job listed in the sheet and on
        the studio's own board counts once. Jobs without a link fall back to
        company and title.
        """
        raw = normalise_url(self.url) or f"{self.company.lower()}|{self.title.lower()}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def normalise_url(url: str) -> str:
    """Strip the parts of a job link that vary between listings of the same job."""
    url = url.strip().lower()
    url = re.sub(r"^https?://(www\.)?", "", url).split("#")[0].rstrip("/")
    # Workable links come as apply.workable.com/<account>/j/<code> or apply.workable.com/j/<code>.
    url = re.sub(r"^apply\.workable\.com/[^/]+/j/", "apply.workable.com/j/", url)
    # Blue Zoo links a vacancy both as .../vacancies/<id>/<slug> and ...?vacancyid=<id>.
    m = re.match(r"(careers\.blue-zoo\.co\.uk)/vacancies/(?:(\d+)/|.*vacancyid=(\d+))", url)
    if m:
        return f"{m.group(1)}/vacancies/{m.group(2) or m.group(3)}"
    if "?" in url and "vacancyid=" not in url:  # keep ids that live in the query string
        url = url.split("?")[0]
    return url
