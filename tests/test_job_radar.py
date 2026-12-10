"""Run with:  python -m unittest discover tests"""
import tomllib
import unittest
from datetime import date
from pathlib import Path

from job_radar import discord
from job_radar.filters import keep, keep_sheet, star
from job_radar.models import Job, normalise_url
from job_radar.sources import (parse_greenhouse, parse_hibob, parse_lever, parse_page,
                               parse_recruitee, parse_sheet, parse_workable, parse_workday)

ROOT = Path(__file__).resolve().parent.parent
CONFIG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
F = CONFIG["filters"]


def job(title="Junior Technical Artist", location="Manchester, England", **kw):
    return Job(source="test", company="Studio", title=title, url="https://x.test/1",
               location=location, **kw)


class Filters(unittest.TestCase):
    def test_uk_kept_abroad_dropped(self):
        self.assertTrue(keep(job(location="Bristol, United Kingdom"), F))
        self.assertFalse(keep(job(location="Montreal, Canada"), F))
        self.assertFalse(keep(job(location="Remote, United States"), F))

    def test_uk_needs_a_whole_word(self):
        self.assertFalse(keep(job(location="Duke Street, Durham NC"), F))

    def test_senior_titles_dropped(self):
        self.assertFalse(keep(job(title="Senior Technical Artist"), F))
        self.assertFalse(keep(job(title="Mission Designer III"), F))
        self.assertFalse(keep(job(title="Mid Lighting Artist"), F))

    def test_junior_overrides_mid(self):
        self.assertTrue(keep(job(title="Technical Artist (Junior-Mid)"), F))

    def test_source_level_is_respected(self):
        self.assertFalse(keep(job(level="Mid-Senior level"), F))
        self.assertTrue(keep(job(level="Entry level"), F))

    def test_sheet_needs_junior_level_and_recent_date(self):
        today = date(2026, 12, 10)
        fresh = job(level="Junior", posted=date(2026, 12, 1))
        stale = job(level="Junior", posted=date(2026, 10, 1))
        senior = job(level="Senior", posted=date(2026, 12, 1))
        self.assertTrue(keep_sheet(fresh, F, today))
        self.assertFalse(keep_sheet(stale, F, today))
        self.assertFalse(keep_sheet(senior, F, today))

    def test_place_in_title_counts(self):
        self.assertFalse(keep(job(title="Freelance: CG - Chicago", location="Remote job"), F))

    def test_star(self):
        self.assertTrue(star(job(title="Pipeline TD"), F).starred)
        self.assertFalse(star(job(title="Producer"), F).starred)


class Keys(unittest.TestCase):
    def test_workable_links_match(self):
        self.assertEqual(normalise_url("https://apply.workable.com/rebellion/j/9EEFE17BC0/"),
                         normalise_url("https://apply.workable.com/j/9eefe17bc0"))

    def test_blue_zoo_links_match(self):
        a = "https://careers.blue-zoo.co.uk/vacancies/1393/regional-only--junior-prop-modeller.html"
        b = "https://careers.blue-zoo.co.uk/vacancies/vacancy-apply.aspx?VacancyID=1393"
        self.assertEqual(normalise_url(a), normalise_url(b))

    def test_tracking_query_ignored(self):
        self.assertEqual(normalise_url("https://x.test/job/5?utm_source=li"),
                         normalise_url("http://www.x.test/job/5/"))


class Sources(unittest.TestCase):
    SHEET = (
        '"Studio","","City","","Region","","Country","","Job Title","","Experience Level","",'
        '"Mode","","Date","","Source/Contact"\n'
        '"Blue Zoo","","London","","","","England","","Generalist","","Junior","",'
        '"Hybrid","","December 9, 2026","","https://example.test/bz"\n'
        '"","","","","","","","","","","","","","","","",""\n'
    )

    def test_parse_sheet(self):
        jobs = parse_sheet(self.SHEET, "sheet")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].company, "Blue Zoo")
        self.assertEqual(jobs[0].posted, date(2026, 12, 9))
        self.assertEqual(jobs[0].location, "London, England")

    def test_sheet_layout_change_is_loud(self):
        with self.assertRaises(ValueError):
            parse_sheet('"Studio","","Something else"\n', "sheet")

    def test_parse_workable(self):
        payload = {"jobs": [{"title": "Junior Animator", "url": "https://apply.workable.com/j/AB",
                             "city": "Oxford", "country": "United Kingdom",
                             "experience": "Entry level", "published_on": "2026-12-01",
                             "telecommuting": False}]}
        [j] = parse_workable(payload, {"name": "Rebellion"})
        self.assertEqual((j.location, j.level), ("Oxford, United Kingdom", "Entry level"))

    def test_parse_workday_skips_stubs(self):
        postings = [{"bulletFields": ["X1"]},
                    {"title": "Junior QA Tester", "externalPath": "/job/Manchester/QA_1",
                     "locationsText": "Manchester, UK"}]
        [j] = parse_workday(postings, {"name": "CIG", "host": "cig.test", "site": "Careers"})
        self.assertEqual(j.url, "https://cig.test/Careers/job/Manchester/QA_1")

    def test_parse_greenhouse_keeps_deadline(self):
        payload = {"jobs": [{"title": "QA Tester", "absolute_url": "https://gh.test/1",
                             "location": {"name": "United Kingdom, Guildford"},
                             "first_published": "2026-12-01T09:00:00-05:00",
                             "application_deadline": "2026-12-20"}]}
        [j] = parse_greenhouse(payload, {"name": "Sony"})
        self.assertEqual((j.posted, j.closes), (date(2026, 12, 1), date(2026, 12, 20)))

    def test_parse_lever(self):
        postings = [{"text": "Graduate Character Artist", "hostedUrl": "https://lever.test/1",
                     "categories": {"location": "Cambridge / Hybrid"}, "country": "GB",
                     "createdAt": 1796894712592, "workplaceType": "hybrid"}]
        [j] = parse_lever(postings, {"name": "Frontier"})
        self.assertEqual(j.location, "Cambridge / Hybrid, United Kingdom")
        self.assertTrue(keep(j, F))

    def test_parse_recruitee(self):
        payload = {"offers": [{"title": "Runner", "careers_url": "https://r.test/o/runner",
                               "location": "London, United Kingdom", "experience_code": "entry_level",
                               "published_at": "2026-11-11 13:43:29 UTC", "close_at": None}]}
        [j] = parse_recruitee(payload, {"name": "Framestore"})
        self.assertEqual((j.level, j.closes), ("entry level", None))

    def test_parse_hibob(self):
        payload = {"jobAdDetails": [{"id": "abc", "title": "Junior Artist",
                                     "site": "Sheffield", "country": "United Kingdom",
                                     "publishedAt": "2026-11-16T10:42:52Z", "workspaceType": "On site"}]}
        [j] = parse_hibob(payload, {"name": "Sumo", "subdomain": "sumo"})
        self.assertEqual(j.url, "https://sumo.careers.hibob.com/jobs/abc")

    def test_parse_page_location_group(self):
        html = '<a href="/j/1">Junior Compositor</a><span>London, UK</span>'
        src = {"name": "S", "pattern": r'href="/j/(?P<id>\d+)">(?P<title>[^<]+)</a><span>(?P<location>[^<]+)',
               "link": "https://s.test/{id}"}
        [j] = parse_page(html, src)
        self.assertEqual(j.location, "London, UK")

    def test_parse_page(self):
        html = ('<a aria-label="Apply for Junior Generalist" onclick="x?vacancyID=12">'
                '<a aria-label="Apply for Junior Generalist" onclick="x?vacancyID=12">')
        src = {"name": "BZ", "pattern": r'aria-label="Apply for (?P<title>[^"]+)"[^>]*?vacancyID=(?P<id>\d+)',
               "link": "https://bz.test/{id}"}
        [j] = parse_page(html, src)
        self.assertEqual((j.title, j.url), ("Junior Generalist", "https://bz.test/12"))


class Discord(unittest.TestCase):
    def test_split_into_messages_of_ten_with_stars_first(self):
        jobs = [job(title=f"Job {i}") for i in range(23)]
        jobs[20].starred = True
        msgs = discord.messages(jobs)
        self.assertEqual([len(m["embeds"]) for m in msgs], [10, 10, 3])
        self.assertTrue(msgs[0]["embeds"][0]["title"].startswith("⭐"))
        self.assertIn("23 new jobs", msgs[0]["content"])

    def test_closing_date_shown(self):
        e = discord.embed(job(closes=date(2027, 1, 2)))
        self.assertIn("closes 2 Jan", e["description"])


if __name__ == "__main__":
    unittest.main()
