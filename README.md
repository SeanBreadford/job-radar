# job-radar

Twice a day, morning and evening, this checks a set of job sources for new UK and remote junior roles in
animation, games and tools, and posts the new ones to a Discord channel. The best fits
get a star.

I built it because I was checking the same sheet and studio pages by hand every day.
It runs on GitHub Actions, so it works with my PC switched off.

## What it reads

| Type | How it reads it |
|---|---|
| `sheet` | A public Google Sheet of listings, exported as CSV |
| `workable` | Workable's public jobs API (`apply.workable.com/api/v1/widget/accounts/<account>`) |
| `bamboohr` | BambooHR's careers JSON (`<subdomain>.bamboohr.com/careers/list`) |
| `workday` | Workday's careers search API, paged |
| `greenhouse` | Greenhouse's public job board API (`boards-api.greenhouse.io/v1/boards/<board>/jobs`) |
| `lever` | Lever's postings API (`api.lever.co` or `api.eu.lever.co/v0/postings/<site>`) |
| `recruitee` | Recruitee's offers API (`<subdomain>.recruitee.com/api/offers/`) |
| `hibob` | HiBob's careers site API (`<subdomain>.careers.hibob.com/api/job-ad`) |
| `page` | Any careers page, read with a regular expression |

Studios and filters live in [`config.toml`](config.toml), so adding a studio or
changing what counts as a match needs no code changes.

## How it decides what to post

1. **UK or remote.** The location has to mention a UK place (or "remote") and no non-UK one.
2. **Junior enough.** Titles with "senior", "lead", "III" and so on are skipped, unless they also
   say "junior" or "graduate". If a source gives an experience level, that's checked too.
3. **New.** Each job gets a key from its cleaned-up link, so the same job listed in the sheet and
   on the studio's own board only posts once. Keys already posted are in `state/seen.json`, which
   the workflow commits back after each run.
4. **Starred** if the title matches a role I'm aiming for (technical artist, pipeline, production
   assistant and so on).

Where a source gives an application deadline (Greenhouse and Recruitee can), the post shows
"closes 2 Jan". Most studios don't set one.

If one site is down the rest still run, and Discord gets a note saying which one failed.

## Run it locally

Needs Python 3.11 or newer. No other dependencies, just the standard library.

```bash
python -m job_radar --dry-run        # print what would be posted, change nothing
python -m job_radar --seed           # remember today's jobs without posting them
DISCORD_WEBHOOK_URL=... python -m job_radar
python -m unittest discover tests
```

## Set it up for yourself

1. In Discord: **Server Settings → Integrations → Webhooks → New Webhook**, pick a channel, copy the URL.
2. Store it as a repository secret (never in the code):
   `gh secret set DISCORD_WEBHOOK_URL`
3. Run the workflow once from the **Actions** tab (**Daily job check → Run workflow**).
   After that it runs every day at 07:00 and 19:00 UTC.

## How it was made

I wrote this with Claude Code, working as I usually do: I decide what it should do and how
it should behave, the agent drafts the code, and I review it, run it against the real sites and
keep tests on the parts that can break quietly (the filters, the duplicate detection and each
site's parser).
