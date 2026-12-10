"""Posts jobs to a Discord channel through a webhook."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from .models import Job
from .sources import USER_AGENT

EMBEDS_PER_MESSAGE = 10  # Discord's limit
ORANGE, GREY = 0xF0380A, 0x615E55


def embed(job: Job) -> dict:
    details = [job.location or "Location not given"]
    if job.level:
        details.append(job.level)
    if job.remote:
        details.append("remote")
    if job.closes:
        details.append(f"**closes {job.closes.day} {job.closes:%b}**")
    e = {
        "title": (("⭐ " if job.starred else "") + job.title)[:256],
        "url": job.url,
        "description": f"**{job.company}**\n" + " · ".join(details),
        "color": ORANGE if job.starred else GREY,
        "footer": {"text": job.source},
    }
    if job.posted:
        e["timestamp"] = f"{job.posted.isoformat()}T09:00:00Z"
    return e


def messages(jobs: list[Job]) -> list[dict]:
    """Starred jobs first, split into messages of at most ten embeds."""
    jobs = sorted(jobs, key=lambda j: (not j.starred, j.company.lower(), j.title.lower()))
    out = []
    for i in range(0, len(jobs), EMBEDS_PER_MESSAGE):
        batch = jobs[i:i + EMBEDS_PER_MESSAGE]
        msg = {"embeds": [embed(j) for j in batch]}
        if i == 0:
            stars = sum(j.starred for j in jobs)
            msg["content"] = (f"**{len(jobs)} new job{'s' * (len(jobs) != 1)}**"
                              + (f", {stars} starred as a good fit" if stars else ""))
        out.append(msg)
    return out


def post(webhook_url: str, payload: dict) -> None:
    """Send one message, waiting and retrying if Discord says we're going too fast."""
    data = json.dumps(payload).encode()
    for _ in range(5):
        req = urllib.request.Request(webhook_url, data=data, headers={
            "Content-Type": "application/json", "User-Agent": USER_AGENT})
        try:
            urllib.request.urlopen(req, timeout=30).close()
            return
        except urllib.error.HTTPError as err:
            if err.code != 429:
                raise RuntimeError(f"Discord said {err.code}: {err.read()[:200]!r}") from err
            retry = json.loads(err.read() or b"{}").get("retry_after", 2)
            time.sleep(float(retry) + 0.5)
    raise RuntimeError("Discord kept rate-limiting the webhook.")


def send(webhook_url: str, jobs: list[Job]) -> None:
    for msg in messages(jobs):
        post(webhook_url, msg)
        time.sleep(1)  # stay well under the webhook rate limit
