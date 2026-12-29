import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import pandas as pd

import analysis
import cleaning as c
import collect


def posting(i, text="Python and SQL, 0-1 years", loc="Bangalore, Karnataka", title="Data Analyst"):
    return {"id": str(i), "title": title, "location": loc, "country": None,
            "posted": "2026-12-01", "url": "u", "text": text}


class Cleaning(unittest.TestCase):
    def test_tricky_skills(self):
        self.assertNotIn("Excel", c.find_skills("Excel at teamwork. You will excel in this role"))
        self.assertIn("Excel", c.find_skills("Strong SQL, Excel and Tableau"))
        self.assertNotIn("R", c.find_skills("Our R&D team"))
        self.assertIn("R", c.find_skills("Python, R, or SAS"))
        self.assertNotIn("Go", c.find_skills("Go above and beyond, go to market"))
        self.assertIn("Go", c.find_skills("Java, Go, or Kotlin"))
        self.assertEqual(c.find_skills("JavaScript"), {"JavaScript"})
        self.assertEqual(c.find_skills("MySQL"), {"MySQL"})
        self.assertIn("C++", c.find_skills("Java, C++, Scala"))

    def test_years(self):
        self.assertEqual(c.min_years(c.plain_text("3-6&nbsp; years of relevant experience")), 3)
        self.assertEqual(c.min_years("5+ years building"), 5)
        self.assertEqual(c.min_years("at least 2 years"), 2)
        self.assertEqual(c.min_years("8 or more years in SaaS"), 8)
        self.assertIsNone(c.min_years("Founded 12 years ago"))
        self.assertEqual(c.min_years("hands-on time (1–2 years) with agents. 8+ years of software engineering"), 8)
        self.assertEqual(c.min_years("8 to 10 years overall, 2+ years in SQL"), 8)
        self.assertEqual(c.min_years("3 - 6 years of experience"), 3)
        self.assertEqual(c.min_years("We bring 15+ years in business. You need 1-3 years of experience"), 1)

    def test_places(self):
        self.assertFalse(c.in_india("Indianapolis, Indiana"))
        self.assertTrue(c.in_india("Bengaluru-VTP, India"))
        self.assertEqual(c.clean_city("Bangalore, Karnataka"), "Bengaluru")
        self.assertEqual(c.clean_city("Remote - India"), "Remote")

    def test_roles_and_levels(self):
        self.assertEqual(c.classify_role("Senior Data Analyst"), "Data Analyst")
        self.assertEqual(c.classify_role("Sales Engineer"), "Other")
        self.assertEqual(c.classify_level("Data Analyst Intern", None), "Fresher")
        self.assertEqual(c.classify_level("Internal Audit", None), "Not stated")

    def test_escaped_html(self):
        self.assertEqual(c.plain_text("&lt;p&gt;SQL &amp;amp; Python&lt;/p&gt;"), "SQL & Python")

    def test_boilerplate(self):
        sets = [{"Spark", "SQL"}] + [{"Spark"}] * 11
        self.assertEqual(c.drop_boilerplate(sets)[0], {"SQL"})


class Analysis(unittest.TestCase):
    def test_trend(self):
        dates = ["2026-12-20"] * 40 + ["2026-10-20"] * 40
        jobs = pd.DataFrame({"job_id": range(80), "posted_date": dates, "company": list("ABCD") * 20})
        # dbt: 30 of 40 recent, 5 of 40 older. SQL: in every job.
        dbt = list(range(30)) + list(range(40, 45))
        skills = pd.DataFrame([(i, "SQL") for i in range(80)] + [(i, "dbt") for i in dbt], columns=["job_id", "skill"])
        got = analysis.skill_trend(jobs, skills, "2026-12-28")[0].set_index("skill")
        self.assertEqual(got.signal.to_dict(), {"dbt": "Growing", "SQL": "No clear change"})
        self.assertEqual(got.change["dbt"], 62.5)
        # The same growth coming from one company is not a market trend.
        jobs["company"] = ["A" if i in dbt else "B" for i in range(80)]
        got = analysis.skill_trend(jobs, skills, "2026-12-28")[0].set_index("skill")
        self.assertEqual(got.signal["dbt"], "No clear change")

    def test_skills_by_role(self):
        jobs = pd.DataFrame({"job_id": [1, 2, 3], "role": ["A", "A", "B"]})
        skills = pd.DataFrame([(1, "SQL"), (2, "SQL"), (2, "R"), (3, "R")], columns=["job_id", "skill"])
        share, counts = analysis.skills_by_role(jobs, skills)
        self.assertEqual(counts.to_dict(), {"A": 2, "B": 1})
        self.assertEqual((share.loc["SQL", "A"], share.loc["R", "A"], share.loc["SQL", "B"]), (100, 50, 0))

    def test_match(self):
        jobs = pd.DataFrame({"job_id": [1]})
        skills = pd.DataFrame({"job_id": [1, 1], "skill": ["SQL", "Tableau"]})
        row = analysis.match_jobs(jobs, skills, ["SQL"]).iloc[0]
        self.assertEqual((row.match, row.missing), (50, "Tableau"))


class Storage(unittest.TestCase):
    def test_second_day_updates_closes_and_reopens(self):
        con = sqlite3.connect(":memory:")
        con.executescript(collect.SCHEMA)
        collect.save_company(con, "A", [posting(1), posting(2), posting(9, loc="London")], "2026-12-01")
        collect.save_company(con, "A", [posting(1), posting(3)], "2026-12-02")
        rows = dict((r[0], r[1:]) for r in con.execute("SELECT job_id, first_seen, is_open FROM jobs"))
        self.assertEqual(rows, {"1": ("2026-12-01", 1), "2": ("2026-12-01", 0), "3": ("2026-12-02", 1)})
        collect.save_company(con, "A", [posting(2)], "2026-12-03")
        self.assertEqual(con.execute("SELECT is_open FROM jobs WHERE job_id='2'").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
