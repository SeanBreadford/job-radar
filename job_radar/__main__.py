"""Run with:  python -m job_radar [--dry-run] [--seed]

  (no flags)  read every source, post new matching jobs to Discord, remember them
  --dry-run   print what would be posted; touch nothing
  --seed      remember the current jobs without posting (a quiet first run)

The Discord webhook comes from the DISCORD_WEBHOOK_URL environment variable.
"""
from __future__ import annotations

import argparse
import os
import sys
import tomllib
from datetime import date
from pathlib import Path

from . import discord, state
from .filters import _has, keep, keep_sheet, star
from .models import Job
from .sources import READERS

ROOT = Path(__file__).resolve().parent.parent


def collect(config: dict) -> tuple[list[Job], list[str]]:
    """Read every source and return the matching jobs, plus the names of sources that failed."""
    f = config["filters"]
    found: dict[str, Job] = {}
    failed = []
    # Studio boards first: when the sheet lists the same job, the studio's own title wins.
    for src in sorted(config["sources"], key=lambda s: s["type"] == "sheet"):
        try:
            jobs = READERS[src["type"]](src)
        except Exception as err:  # one broken site shouldn't stop the rest
            print(f"! {src['name']}: {err}", file=sys.stderr)
            failed.append(src["name"])
            continue
        rule = keep_sheet if src["type"] == "sheet" else keep
        only = src.get("only_titles")
        matches = [star(j, f) for j in jobs
                   if rule(j, f) and (not only or _has(j.title, only))]
        print(f"{src['name']}: {len(jobs)} jobs, {len(matches)} match")
        for j in matches:
            found.setdefault(j.key, j)
    return list(found.values()), failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="job_radar", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--config", type=Path, default=ROOT / "config.toml")
    ap.add_argument("--state", type=Path, default=ROOT / "state" / "seen.json")
    args = ap.parse_args(argv)

    config = tomllib.loads(args.config.read_text(encoding="utf-8"))
    jobs, failed = collect(config)
    if len(failed) == len(config["sources"]):
        print("Every source failed; not changing anything.", file=sys.stderr)
        return 1

    seen = state.load(args.state) or {}
    new = [j for j in jobs if j.key not in seen]
    print(f"\n{len(jobs)} matching jobs, {len(new)} new.")

    if args.dry_run:
        for j in sorted(new, key=lambda j: (not j.starred, j.company)):
            print(f"  {'*' if j.starred else ' '} {j.company} | {j.title} | {j.location}\n      {j.url}")
        return 0

    if new and not args.seed:
        webhook = os.environ.get("DISCORD_WEBHOOK_URL")
        if not webhook:
            print("DISCORD_WEBHOOK_URL is not set.", file=sys.stderr)
            return 1
        discord.send(webhook, new)
        if failed:
            discord.post(webhook, {"content": "⚠️ Couldn't read: " + ", ".join(failed)})

    today = date.today().isoformat()
    for j in jobs:
        seen[j.key] = today  # refresh "last seen" for everything still listed
    state.save(args.state, seen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
