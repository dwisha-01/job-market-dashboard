# India Tech Job Market Dashboard

Collects job postings from company job boards every day, cleans them, stores them in SQLite
and shows which skills, cities and roles are in demand in India.

**Question:** which skill should I learn next to match the most open jobs?

## Key findings (30 December 2026, 117 open data and analyst jobs)
- **Experience is the main barrier.** Of the 109 jobs that state a number, 14% ask for 2 years or less and 61% want 5 or more.
  Students should look at internships and roles asking for 1 to 2 years, not only "fresher" jobs.
- **SQL, Python and statistics come first for data analysts.** They appear in 86%, 76% and 71% of the 21 data analyst jobs
  that list skills. AWS appears in none of them, but in 62% of data engineer jobs, so analysts can leave cloud for later.
- **Bengaluru leads.** It has 73 of the 117 jobs, followed by Delhi NCR with 15.

## How it works
Greenhouse and Lever public job APIs -> `collect.py` (fetch, clean, store) -> `data/jobs.db` -> `app.py` (dashboard)

GitHub Actions runs the collector every morning and commits the updated database.

## Run it
```
pip install -r requirements.txt
python collect.py
streamlit run app.py
```

## Cleaning decisions
- City spellings are merged (Bangalore and Bengaluru; Gurgaon, Noida and Delhi become Delhi NCR).
- "Excel", "R" and "Go" have their own rules, so "excel in this role" isn't counted as a skill.
- A skill found in 80% or more of one company's postings is treated as "About us" text and removed for that company.
- If a job board fails, its jobs keep their last status instead of being marked closed.
- If a posting gives several numbers of years, the largest minimum is used. "8+ years overall, 1-2 years with AI" counts as 8.
- Role, level and years of experience are inferred from text by rules, so some will be wrong.

- A skill is called growing or fading only if the gap between recent and older postings passes a 95% test
  and still holds with any single company left out.

## Power BI
Open `powerbi/JobMarket.pbix` for the four-page report. `JobMarket.pbip` is the same report as text files, for GitHub.

![Market overview](powerbi/screenshots/1-overview.jpg)
![Skills](powerbi/screenshots/2-skills.jpg)
![Growing or fading](powerbi/screenshots/3-trends.jpg)
![Where to apply](powerbi/screenshots/4-apply.jpg)

## Limits
The sample covers the companies in `companies.csv`, mostly startups and global tech firms. It is not the whole
Indian job market. Jobs with no stated experience are labelled "Not stated".

## Add a company
Add a row to `companies.csv`. The token is the last part of its board link, such as `groww` in
`job-boards.greenhouse.io/groww` or `meesho` in `jobs.lever.co/meesho`.
