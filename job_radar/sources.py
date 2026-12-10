"""Readers for each kind of job source. Each returns a list of Job."""
from __future__ import annotations

import csv
import io
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timezone

from .models import Job

USER_AGENT = "Mozilla/5.0 (compatible; job-radar/1.0; +https://github.com/SeanBreadford/job-radar)"


def fetch(url: str, data: dict | None = None, tries: int = 3,
          headers: dict | None = None) -> bytes:
    """GET (or POST JSON when data is given), retrying briefly on network errors."""
    body = json.dumps(data).encode() if data is not None else None
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/html, */*",
               **(headers or {})}
    if body is not None:
        headers["Content-Type"] = "application/json"
    for attempt in range(1, tries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            # 429 (rate limited) and 5xx are worth waiting out; other 4xx won't change.
            if attempt == tries or not (err.code == 429 or err.code >= 500):
                raise
            wait = err.headers.get("Retry-After", "")
            time.sleep(min(int(wait), 120) if wait.isdigit() else 20 * attempt)
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries:
                raise
            time.sleep(2 * attempt)
    raise AssertionError("unreachable")


# --- Google Sheet --------------------------------------------------------------

# Column positions in the listings sheet (every other column is a blank spacer).
SHEET_COLS = {"studio": 0, "city": 2, "region": 4, "country": 6, "title": 8,
              "level": 10, "mode": 12, "date": 14, "link": 16}


def parse_sheet(text: str, source_name: str) -> list[Job]:
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0] if rows else []
    if len(header) <= SHEET_COLS["link"] or "Job Title" not in header[SHEET_COLS["title"]]:
        raise ValueError("Sheet layout has changed: column 9 is no longer 'Job Title'.")
    jobs = []
    for r in rows[1:]:
        if len(r) <= SHEET_COLS["link"] or not r[SHEET_COLS["title"]].strip():
            continue
        get = lambda k: r[SHEET_COLS[k]].strip()  # noqa: E731
        try:
            posted = datetime.strptime(get("date"), "%B %d, %Y").date()
        except ValueError:
            posted = None
        mode = get("mode").lower()
        jobs.append(Job(
            source=source_name,
            company=get("studio"),
            title=get("title"),
            url=get("link").split()[0] if get("link") else "",
            location=", ".join(x for x in (get("city"), get("region"), get("country")) if x),
            level=get("level"),
            posted=posted,
            remote="remote" in mode,
        ))
    return jobs


def read_sheet(src: dict) -> list[Job]:
    url = (f"https://docs.google.com/spreadsheets/d/{src['sheet_id']}"
           f"/gviz/tq?tqx=out:csv&gid={src.get('gid', '0')}")
    return parse_sheet(fetch(url).decode("utf-8"), src["name"])


# --- Workable ------------------------------------------------------------------

def parse_workable(payload: dict, src: dict) -> list[Job]:
    jobs = []
    for j in payload.get("jobs", []):
        location = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        posted = j.get("published_on")
        jobs.append(Job(
            source=src["name"], company=src["name"], title=j["title"], url=j["url"],
            location=location, level=j.get("experience") or "",
            posted=date.fromisoformat(posted) if posted else None,
            remote=bool(j.get("telecommuting")),
        ))
    return jobs


def read_workable(src: dict) -> list[Job]:
    url = f"https://apply.workable.com/api/v1/widget/accounts/{src['account']}"
    return parse_workable(json.loads(fetch(url)), src)


# --- BambooHR ------------------------------------------------------------------

def parse_bamboohr(payload: dict, src: dict) -> list[Job]:
    jobs = []
    for j in payload.get("result", []):
        loc = j.get("location") or {}
        location = ", ".join(x for x in (loc.get("city"), loc.get("state")) if x) or "UK"
        jobs.append(Job(
            source=src["name"], company=src["name"], title=j["jobOpeningName"],
            url=f"https://{src['subdomain']}.bamboohr.com/careers/{j['id']}",
            location=location, remote=bool(j.get("isRemote")),
        ))
    return jobs


def read_bamboohr(src: dict) -> list[Job]:
    url = f"https://{src['subdomain']}.bamboohr.com/careers/list"
    return parse_bamboohr(json.loads(fetch(url)), src)


# --- Workday -------------------------------------------------------------------

def parse_workday(postings: list[dict], src: dict) -> list[Job]:
    base = f"https://{src['host']}/{src['site']}"
    # Workday sometimes includes stub entries with no title or link; skip them.
    return [
        Job(source=src["name"], company=src["name"], title=p["title"],
            url=base + p["externalPath"], location=p.get("locationsText", ""))
        for p in postings
        if p.get("title") and p.get("externalPath")
    ]


def read_workday(src: dict) -> list[Job]:
    url = f"https://{src['host']}/wday/cxs/{src['tenant']}/{src['site']}/jobs"
    postings, offset, total = [], 0, None
    while True:
        page = json.loads(fetch(url, {"limit": 20, "offset": offset,
                                      "searchText": "", "appliedFacets": {}}))
        batch = page.get("jobPostings", [])
        postings += batch
        offset += len(batch)
        if total is None:  # Workday only reports the total on the first page
            total = page.get("total", 0)
        if not batch or offset >= total or offset >= 500:
            break
    return parse_workday(postings, src)


# --- Any careers page (regular expression) ---------------------------------------

def parse_page(html: str, src: dict) -> list[Job]:
    """A (?P<location>...) group in the pattern, if present, beats the fixed location."""
    seen, jobs = set(), []
    for m in re.finditer(src["pattern"], html, re.S):
        job_id, title = m.group("id"), re.sub(r"\s+", " ", m.group("title")).strip()
        if job_id in seen:
            continue
        seen.add(job_id)
        found = m.groupdict().get("location")
        location = re.sub(r"\s+", " ", found).strip() if found else src.get("location", "")
        jobs.append(Job(source=src["name"], company=src["name"], title=title,
                        url=src["link"].format(id=job_id), location=location))
    return jobs


def read_page(src: dict) -> list[Job]:
    raw = fetch(src["url"])
    try:
        html = raw.decode("utf-8")
    except UnicodeDecodeError:  # some careers pages are still Windows-1252
        html = raw.decode("cp1252", "replace")
    return parse_page(html, src)


# --- Greenhouse ----------------------------------------------------------------

def _iso_date(value) -> date | None:
    return date.fromisoformat(str(value)[:10]) if value else None


def parse_greenhouse(payload: dict, src: dict) -> list[Job]:
    return [
        Job(source=src["name"], company=src["name"], title=j["title"], url=j["absolute_url"],
            location=(j.get("location") or {}).get("name", ""),
            posted=_iso_date(j.get("first_published")),
            closes=_iso_date(j.get("application_deadline")))
        for j in payload.get("jobs", [])
    ]


def read_greenhouse(src: dict) -> list[Job]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{src['board']}/jobs"
    return parse_greenhouse(json.loads(fetch(url)), src)


# --- Lever ---------------------------------------------------------------------

def parse_lever(postings: list[dict], src: dict) -> list[Job]:
    jobs = []
    for j in postings:
        cats = j.get("categories") or {}
        location = ", ".join(x for x in (cats.get("location"), j.get("country")) if x)
        created = j.get("createdAt")
        jobs.append(Job(
            source=src["name"], company=src["name"], title=j["text"], url=j["hostedUrl"],
            location=location.replace(", GB", ", United Kingdom"),
            posted=datetime.fromtimestamp(created / 1000, timezone.utc).date() if created else None,
            remote=j.get("workplaceType") == "remote",
        ))
    return jobs


def read_lever(src: dict) -> list[Job]:
    host = "api.eu.lever.co" if src.get("eu") else "api.lever.co"
    return parse_lever(json.loads(fetch(f"https://{host}/v0/postings/{src['site']}?mode=json")), src)


# --- Recruitee -----------------------------------------------------------------

def parse_recruitee(payload: dict, src: dict) -> list[Job]:
    return [
        Job(source=src["name"], company=src["name"], title=j["title"], url=j["careers_url"],
            location=j.get("location") or "", level=(j.get("experience_code") or "").replace("_", " "),
            posted=_iso_date(j.get("published_at")), closes=_iso_date(j.get("close_at")),
            remote=bool(j.get("remote")))
        for j in payload.get("offers", [])
    ]


def read_recruitee(src: dict) -> list[Job]:
    url = f"https://{src['subdomain']}.recruitee.com/api/offers/"
    return parse_recruitee(json.loads(fetch(url)), src)


# --- HiBob ---------------------------------------------------------------------

def parse_hibob(payload: dict, src: dict) -> list[Job]:
    base = f"https://{src['subdomain']}.careers.hibob.com/jobs/"
    return [
        Job(source=src["name"], company=src["name"], title=j["title"], url=base + j["id"],
            location=", ".join(x for x in (j.get("site"), j.get("country")) if x),
            posted=_iso_date(j.get("publishedAt")),
            remote=(j.get("workspaceType") or "").lower() == "remote")
        for j in payload.get("jobAdDetails", [])
    ]


def read_hibob(src: dict) -> list[Job]:
    url = f"https://{src['subdomain']}.careers.hibob.com/api/job-ad"
    return parse_hibob(json.loads(fetch(url, headers={"companyidentifier": src["subdomain"]})), src)


READERS = {
    "sheet": read_sheet,
    "workable": read_workable,
    "bamboohr": read_bamboohr,
    "workday": read_workday,
    "page": read_page,
    "greenhouse": read_greenhouse,
    "lever": read_lever,
    "recruitee": read_recruitee,
    "hibob": read_hibob,
}
