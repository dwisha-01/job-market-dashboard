"""Calculations shared by the Streamlit dashboard and the Power BI files."""
from math import sqrt

import pandas as pd

RECENT_DAYS = 30
OLDER_DAYS = 120
MIN_GROUP = 20      # fewer postings than this in either group: no verdict
MIN_MENTIONS = 8


def z_score(a, n1, b, n2):
    """Two-proportion z-score: how surprising is the gap between a/n1 and b/n2?"""
    if not n1 or not n2:
        return 0
    pooled = (a + b) / (n1 + n2)
    spread = sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    return (a / n1 - b / n2) / spread if spread else 0


def skill_trend(jobs, skills, today):
    """Compare each skill's share in recent postings with its share in slightly older ones.

    Recent = posted in the last 30 days. Older = posted 31 to 120 days ago.
    "Growing" or "Fading" needs a gap unlikely to be chance (two-proportion z-test, 95%).
    The gap must also hold up with any single company left out, so that one firm's hiring
    spree isn't mistaken for a market trend.
    """
    age = (pd.Timestamp(today) - pd.to_datetime(jobs.posted_date)).dt.days
    listed = jobs[jobs.job_id.isin(skills.job_id)]
    recent = set(listed[age.reindex(listed.index).between(0, RECENT_DAYS)].job_id)
    older = set(listed[age.reindex(listed.index).between(RECENT_DAYS + 1, OLDER_DAYS)].job_id)
    n1, n2 = len(recent), len(older)
    columns = ["skill", "recent_pct", "older_pct", "change", "mentions", "signal"]
    if n1 < MIN_GROUP or n2 < MIN_GROUP:
        return pd.DataFrame(columns=columns), n1, n2
    company = listed.set_index("job_id").company
    rows = []
    for skill, ids in skills.groupby("skill").job_id:
        in_recent, in_older = recent & set(ids), older & set(ids)
        a, b = len(in_recent), len(in_older)
        if a + b < MIN_MENTIONS:
            continue
        p1, p2, z = a / n1, b / n2, z_score(a, n1, b, n2)
        signal = "No clear change"
        if abs(z) >= 1.96:
            without = []
            for name in company[list(recent | older)].unique():
                rest = set(company.index[company != name])
                without.append(z_score(len(in_recent & rest), len(recent & rest),
                                       len(in_older & rest), len(older & rest)))
            if all(x * z > 0 and abs(x) >= 1.64 for x in without):
                signal = "Growing" if z > 0 else "Fading"
        rows.append((skill, round(100 * p1, 1), round(100 * p2, 1), round(100 * (p1 - p2), 1), a + b, signal))
    out = pd.DataFrame(rows, columns=columns)
    return out.sort_values("change", ascending=False, ignore_index=True), n1, n2


def open_on(jobs, day, last_run):
    """Jobs open on a given day. Jobs still open count up to the last run."""
    end = jobs.last_seen.where(jobs.is_open == 0, last_run)
    return jobs[(jobs.first_seen <= day) & (end >= day)]


def steady_companies(runs):
    """Companies collected since day one, so adding a company doesn't look like growth."""
    return set(runs[runs.run_date == runs.run_date.min()].company)


def skills_by_role(jobs, skills, top=12):
    """Share of each role's jobs asking for the most common skills, and the jobs behind each share."""
    s = skills.merge(jobs[["job_id", "role"]], on="job_id")
    counts = s.groupby("role").job_id.nunique().sort_values(ascending=False)
    share = 100 * s.groupby(["skill", "role"]).size().unstack(fill_value=0) / counts
    return share.reindex(index=s.skill.value_counts().head(top).index, columns=counts.index), counts


def match_jobs(jobs, skills, mine):
    """How much of each job's listed skills you have, and what is missing."""
    s = skills[skills.job_id.isin(jobs.job_id)].assign(have=lambda d: d.skill.isin(mine))
    g = s.groupby("job_id")
    out = pd.DataFrame({
        "have": g.have.sum(), "needed": g.size(),
        "missing": s[~s.have].groupby("job_id").skill.agg(lambda x: ", ".join(sorted(x)))})
    out["match"] = 100 * out.have / out.needed
    out["missing"] = out.missing.fillna("Nothing")
    return jobs.merge(out, left_on="job_id", right_index=True)


def export_for_power_bi(con, folder):
    jobs, skills, runs = (pd.read_sql(f"SELECT * FROM {t}", con) for t in ("jobs", "job_skills", "runs"))
    last = runs.run_date.max()
    groups = {"All tracked roles": jobs[jobs.role != "Other"],
              **{r: jobs[jobs.role == r] for r in sorted(jobs.role.unique()) if r != "Other"}}
    trends = [skill_trend(g, skills[skills.job_id.isin(g.job_id)], last)[0].assign(role=r) for r, g in groups.items()]
    daily = []
    steady = jobs[jobs.company.isin(steady_companies(runs))]
    for day in sorted(runs.run_date.unique()):
        for role, n in open_on(steady, day, last).role.value_counts().items():
            daily.append((day, role, n))
    jobs.to_csv(folder / "jobs.csv", index=False)
    skills.to_csv(folder / "job_skills.csv", index=False)
    pd.concat(trends).to_csv(folder / "skill_trend.csv", index=False)
    pd.DataFrame(daily, columns=["date", "role", "open_jobs"]).to_csv(folder / "daily_open_jobs.csv", index=False)
