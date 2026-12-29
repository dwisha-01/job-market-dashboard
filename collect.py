"""Fetch today's postings, clean them and update data/jobs.db. Run once a day."""
import csv
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

import cleaning as c
from analysis import export_for_power_bi

ROOT = Path(__file__).parent
DB = ROOT / "data" / "jobs.db"
IST = timezone(timedelta(hours=5, minutes=30))

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY, company TEXT, title TEXT, role TEXT, city TEXT,
    level TEXT, min_years INTEGER, posted_date TEXT, first_seen TEXT,
    last_seen TEXT, is_open INTEGER, url TEXT);
CREATE TABLE IF NOT EXISTS job_skills (
    job_id TEXT REFERENCES jobs(job_id), skill TEXT, PRIMARY KEY (job_id, skill));
CREATE TABLE IF NOT EXISTS runs (
    run_date TEXT, company TEXT, status TEXT, total_postings INTEGER,
    india_postings INTEGER, PRIMARY KEY (run_date, company));
"""


def get_json(url):
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=40, headers={"User-Agent": "job-market-dashboard (student project)"})
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return r.json()
        except (requests.ConnectionError, requests.Timeout):
            pass
        time.sleep(3 * (attempt + 1))
    raise requests.RequestException("no response after 3 tries")


def from_greenhouse(token):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
    for j in data["jobs"]:
        yield {"id": f"gh-{token}-{j['id']}", "title": j["title"].strip(),
               "location": (j.get("location") or {}).get("name") or "", "country": None,
               "posted": (j.get("first_published") or j.get("updated_at") or "")[:10],
               "url": j["absolute_url"], "text": c.plain_text(j.get("content"))}


def from_lever(token):
    for j in get_json(f"https://api.lever.co/v0/postings/{token}?mode=json"):
        cat = j.get("categories") or {}
        parts = [j.get("description"), *(f"{x['text']}\n{x['content']}" for x in j.get("lists") or []),
                 j.get("additional")]
        created = j.get("createdAt")
        yield {"id": f"lv-{token}-{j['id']}", "title": j["text"].strip(),
               "location": "; ".join(cat.get("allLocations") or [cat.get("location") or ""]),
               "country": j.get("country"),
               "posted": datetime.fromtimestamp(created / 1000, IST).date().isoformat() if created else "",
               "url": j["hostedUrl"], "text": "\n".join(c.plain_text(p) for p in parts if p)}


FETCHERS = {"greenhouse": from_greenhouse, "lever": from_lever}


def save_company(con, company, postings, today):
    """Store one company's India postings and close the ones that disappeared."""
    skills = c.drop_boilerplate([c.find_skills(p["text"]) for p in postings])
    live = []
    for p, found in zip(postings, skills):
        if not c.in_india(p["location"], p["country"]):
            continue
        years = c.min_years(p["text"])
        con.execute(
            """INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,1,?)
               ON CONFLICT(job_id) DO UPDATE SET title=excluded.title, role=excluded.role,
                 city=excluded.city, level=excluded.level, min_years=excluded.min_years,
                 last_seen=excluded.last_seen, is_open=1, url=excluded.url""",
            (p["id"], company, p["title"], c.classify_role(p["title"]), c.clean_city(p["location"]),
             c.classify_level(p["title"], years), years, p["posted"] or None, today, today, p["url"]))
        con.execute("DELETE FROM job_skills WHERE job_id=?", (p["id"],))
        con.executemany("INSERT INTO job_skills VALUES (?,?)", [(p["id"], s) for s in sorted(found)])
        live.append(p["id"])
    con.execute("UPDATE jobs SET is_open=0 WHERE company=? AND last_seen<?", (company, today))
    return len(live)


def main():
    today = datetime.now(IST).date().isoformat()
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    ok = 0
    with open(ROOT / "companies.csv", newline="", encoding="utf-8") as f:
        companies = list(csv.DictReader(f))
    for row in companies:
        try:
            postings = list(FETCHERS[row["source"]](row["token"]))
            with con:  # all of this company's changes are saved together, or none are
                india = save_company(con, row["company"], postings, today)
                con.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?)",
                            (today, row["company"], "ok", len(postings), india))
            ok += 1
            print(f"{row['company']:<14} {len(postings):>5} postings, {india:>4} in India")
        except Exception as e:  # one broken board must not stop the rest, or close its jobs
            with con:
                con.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,0,0)", (today, row["company"], "failed"))
            print(f"{row['company']:<14} FAILED: {e}")
        time.sleep(1)
    if ok == 0:
        raise SystemExit("Every company failed, so nothing was updated.")
    export_for_power_bi(con, DB.parent)
    print("\nOpen India postings by role:")
    for role, n in con.execute("SELECT role, COUNT(*) FROM jobs WHERE is_open=1 GROUP BY role ORDER BY 2 DESC"):
        print(f"  {role:<20} {n}")
    con.close()


if __name__ == "__main__":
    main()
