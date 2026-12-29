"""Dashboard: streamlit run app.py"""
import os
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analysis import (OLDER_DAYS, RECENT_DAYS, match_jobs, open_on, skill_trend, skills_by_role,
                      steady_companies)

DB = Path(os.environ.get("JOBS_DB", Path(__file__).parent / "data" / "jobs.db"))
BLUE, RED, GRAY = "#2a78d6", "#d64545", "#a3a3a0"
DATA_ROLES = ["Data Analyst", "Business Analyst", "Other Analyst", "Data Engineer", "Data Scientist / ML"]

# For each skill you don't have: how many more jobs would reach the match level if you learned it?
NEXT_SKILL = """
WITH fit AS (
    SELECT js.job_id, COUNT(*) AS needed,
           SUM(js.skill IN (SELECT skill FROM my_skills)) AS have
    FROM job_skills js JOIN picked p ON p.job_id = js.job_id
    GROUP BY js.job_id)
SELECT js.skill, COUNT(*) AS extra_jobs
FROM job_skills js JOIN fit f ON f.job_id = js.job_id
WHERE js.skill NOT IN (SELECT skill FROM my_skills)
  AND 100.0 * f.have / f.needed < :level
  AND 100.0 * (f.have + 1) / f.needed >= :level
GROUP BY js.skill ORDER BY extra_jobs DESC, js.skill LIMIT 10
"""
MATCHED_NOW = """
SELECT COUNT(*) FROM (
    SELECT js.job_id FROM job_skills js JOIN picked p ON p.job_id = js.job_id
    GROUP BY js.job_id
    HAVING 100.0 * SUM(js.skill IN (SELECT skill FROM my_skills)) / COUNT(*) >= :level)
"""

st.set_page_config(page_title="India Tech Job Market", layout="wide")
st.title("India tech job market")
if not DB.exists():
    st.info("No data yet. Run `python collect.py` first, then refresh this page.")
    st.stop()


@st.cache_data
def load(_path, modified):  # `modified` makes the cache refresh when new data arrives
    with sqlite3.connect(DB) as con:
        return [pd.read_sql(f"SELECT * FROM {t}", con) for t in ("jobs", "job_skills", "runs")]


jobs, skills, runs = load(str(DB), DB.stat().st_mtime)
last_run = runs.run_date.max()
added = runs[runs.status == "ok"].groupby("company").run_date.min()  # when we first collected each company
latest = runs[runs.run_date == last_run]
failed = latest[latest.status == "failed"].company.tolist()
st.caption(f"Updated {pd.Timestamp(last_run):%d %b %Y} from {len(latest) - len(failed)} company job boards. "
           "The sample leans towards startups and global tech firms, so it isn't the whole market.")
if failed:
    st.warning("Not updated in the last run: " + ", ".join(failed))


def bars(series, unit, key, suffix=""):
    s = series[::-1]
    fig = go.Figure(go.Bar(
        x=s.values, y=s.index, orientation="h", marker=dict(color=BLUE, cornerradius=4),
        text=[f"{v:,.0f}{suffix}" for v in s.values], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:,.0f}" + suffix + f" {unit}<extra></extra>"))
    fig.update_layout(height=60 + 32 * len(s), margin=dict(l=0, r=40, t=8, b=8), bargap=0.35,
                      xaxis=dict(visible=False), yaxis=dict(ticksuffix="  "))
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


f1, f2, f3 = st.columns(3)
roles = f1.multiselect("Role", sorted(jobs.role.unique()),
                       default=[r for r in DATA_ROLES if r in set(jobs.role)])
levels = f2.multiselect("Level", ["Fresher", "Mid", "Senior", "Not stated"], placeholder="All levels")
cities = f3.multiselect("City", sorted(jobs.city.unique()), placeholder="All cities")
view = jobs[jobs.role.isin(roles)]
if levels:
    view = view[view.level.isin(levels)]
if cities:
    view = view[view.city.isin(cities)]
now = view[view.is_open == 1]
if now.empty:
    st.info("No open jobs match these filters.")
    st.stop()
listed = skills[skills.job_id.isin(now.job_id)]
with_skills = listed.job_id.nunique()

# On a company's first run every job is "first seen", so those can't be counted as new.
new = now[(now.first_seen == last_run) & (now.company.map(added) < last_run)]
first_day = runs.run_date.nunique() == 1
closed = view[(view.is_open == 0) & (view.last_seen >= str((pd.Timestamp(last_run) - pd.Timedelta(days=7)).date()))]
k1, k2, k3, k4 = st.columns(4)
k1.metric("Open jobs", f"{len(now):,}")
k2.metric("New since last run", f"{len(new):,}" if not first_day else "From day 2")
k3.metric("Closed in last 7 days", f"{len(closed):,}")
k4.metric("Fresher-level jobs", f"{(now.level == 'Fresher').mean():.0%}")

options = sorted(skills.skill.unique())
c1, c2 = st.columns([2, 1])
mine = c1.multiselect("Skills you have", options, default=[s for s in ("SQL", "Excel", "Python") if s in options])
level = c2.slider("A job is a match when you have this % of its skills", 30, 100, 60, 10)

overview, skill_tab, trend_tab, learn, apply_tab, listing = st.tabs(
    ["Overview", "Skills", "Growing or fading", "What to learn next", "Where to apply", "Job list"])

with overview:
    a, b = st.columns(2)
    with a:
        st.subheader("Open jobs by city")
        bars(now.city.value_counts().head(10), "jobs", "city")
    with b:
        st.subheader("Open jobs by company")
        bars(now.company.value_counts().head(10), "jobs", "company")
    st.subheader("Years of experience asked for")
    stated = now.min_years.dropna()
    if stated.empty:
        st.info("None of these jobs state a number of years.")
    else:
        st.caption(f"Of the {len(stated):,} open jobs that state a number, {(stated <= 2).mean():.0%} accept 2 years "
                   f"or less and {(stated >= 5).mean():.0%} want 5 or more.")
        years_asked = stated.clip(upper=10).astype(int).value_counts().reindex(range(11), fill_value=0)
        fig = go.Figure(go.Bar(
            x=[str(y) if y < 10 else "10+" for y in years_asked.index], y=years_asked.values,
            marker=dict(color=BLUE, cornerradius=4), text=years_asked.values, textposition="outside",
            cliponaxis=False, hovertemplate="%{x} years: %{y} jobs<extra></extra>"))
        fig.update_layout(height=280, margin=dict(l=0, r=16, t=16, b=8), bargap=0.35, yaxis=dict(visible=False),
                          xaxis=dict(type="category", title="Minimum years"))
        st.plotly_chart(fig, width="stretch", key="experience", config={"displayModeBar": False})
    st.subheader("Open jobs over time")
    days = sorted(runs.run_date.unique())
    if len(days) < 3:
        st.info("The trend appears after three days of collection.")
    else:
        steady = view[view.company.isin(steady_companies(runs))]
        count = [len(open_on(steady, d, last_run)) for d in days]
        fig = go.Figure(go.Scatter(x=pd.to_datetime(days), y=count, mode="lines", line=dict(color=BLUE, width=2),
                                   hovertemplate="%{x|%d %b}: %{y:,} open jobs<extra></extra>"))
        fig.update_layout(height=280, margin=dict(l=0, r=16, t=8, b=8), hovermode="x",
                          yaxis=dict(rangemode="tozero", gridcolor="#e8e8e5"),
                          xaxis=dict(showgrid=False, tickformat="%d %b"))
        st.plotly_chart(fig, width="stretch", key="over_time", config={"displayModeBar": False})

with skill_tab:
    st.subheader("Skills asked for most")
    if with_skills:
        st.caption(f"Share of the {with_skills:,} open jobs that name at least one tracked skill.")
        bars(listed.skill.value_counts().head(15) / with_skills * 100, "of jobs", "skills", "%")
    else:
        st.info("None of these jobs name a tracked skill.")
    share, counts = skills_by_role(now, skills)
    if len(counts) > 1:
        st.subheader("Skills by role")
        st.caption("Share of each role's jobs that ask for the skill. The number under each role is how many jobs "
                   "that is based on, so treat small groups with care.")
        fig = go.Figure(go.Heatmap(
            z=share.values, x=[f"{r}<br>{n} jobs" for r, n in counts.items()], y=share.index,
            colorscale=[[0, "#f3f7fd"], [1, "#79aeee"]], zmin=0, zmax=100, showscale=False, xgap=2, ygap=2,
            texttemplate="%{z:.0f}%", textfont=dict(color="#1f1f1f"), hovertemplate="%{y} in %{x}: %{z:.0f}%<extra></extra>"))
        fig.update_layout(height=80 + 34 * len(share), margin=dict(l=0, r=0, t=8, b=8),
                          yaxis=dict(autorange="reversed", ticksuffix="  "), xaxis=dict(side="top"))
        st.plotly_chart(fig, width="stretch", key="skills_by_role", config={"displayModeBar": False})

with trend_tab:
    trend, n_new, n_old = skill_trend(view, skills[skills.job_id.isin(view.job_id)], last_run)
    st.subheader("Is a skill growing or fading?")
    st.caption(f"Compares {n_new} jobs posted in the last {RECENT_DAYS} days with {n_old} posted "
               f"{RECENT_DAYS + 1} to {OLDER_DAYS} days ago. Older jobs that closed before we started collecting "
               "are missing, so treat this as an early signal that gets better with time.")
    if trend.empty:
        st.info("Not enough postings for a verdict. Add more roles or clear a filter.")
    else:
        for name in ("Growing", "Fading"):
            found = trend[trend.signal == name].skill.tolist()
            st.markdown(f"**{name}:** " + (", ".join(found) if found else "no skill has a clear change yet"))
        top = trend.reindex(trend.change.abs().sort_values(ascending=False).index).head(12).sort_values("change")
        fig = go.Figure(go.Bar(
            x=top.change, y=top.skill, orientation="h", text=[f"{v:+.0f}" for v in top.change],
            textposition="outside", cliponaxis=False, customdata=top[["older_pct", "recent_pct", "signal"]],
            marker=dict(cornerradius=4, color=[{"Growing": BLUE, "Fading": RED}.get(s, GRAY) for s in top.signal]),
            hovertemplate="%{y}: %{customdata[0]}% to %{customdata[1]}% of jobs<br>%{customdata[2]}<extra></extra>"))
        fig.update_layout(height=60 + 32 * len(top), margin=dict(l=0, r=40, t=8, b=8), bargap=0.35,
                          xaxis=dict(visible=False), yaxis=dict(ticksuffix="  "))
        st.caption("Change in share of jobs, in percentage points. Blue is growing, red is fading, "
                   "grey could be chance or one company's hiring.")
        st.plotly_chart(fig, width="stretch", key="trend", config={"displayModeBar": False})
        with st.expander("See every skill"):
            st.dataframe(trend, hide_index=True, width="stretch", column_config={
                "skill": "Skill", "recent_pct": "Recent %", "older_pct": "Older %", "change": "Change (points)",
                "mentions": "Jobs", "signal": "Signal"})

with learn:
    with sqlite3.connect(":memory:") as con:
        listed.to_sql("job_skills", con, index=False)
        now[["job_id"]].to_sql("picked", con, index=False)
        pd.DataFrame({"skill": pd.Series(mine, dtype="str")}).to_sql("my_skills", con, index=False)
        matched = con.execute(MATCHED_NOW, {"level": level}).fetchone()[0]
        nxt = pd.read_sql(NEXT_SKILL, con, params={"level": level})
    st.subheader(f"You match {matched:,} of {with_skills:,} jobs today")
    if nxt.empty:
        st.info("No single skill adds more matches. Try a lower match level.")
    else:
        st.caption("Extra jobs you'd match by learning one more skill")
        bars(nxt.set_index("skill").extra_jobs, "extra jobs", "next_skill")

with apply_tab:
    a, b = st.columns(2)
    years = a.slider("Most years of experience to include", 0, 5, 2)
    fresh = b.toggle("Only jobs posted in the last 90 days", value=True)
    pool = now[(now.min_years <= years) | now.level.isin(["Fresher", "Not stated"])]
    pool = pool[~((pool.level == "Senior") | (pool.min_years > years))]
    if fresh:
        pool = pool[pd.to_datetime(pool.posted_date) >= pd.Timestamp(last_run) - pd.Timedelta(days=90)]
    ranked = match_jobs(pool, skills, mine)
    good = ranked[ranked.match >= level]
    st.subheader(f"{len(pool)} jobs fit your experience, and {len(good)} also match your skills")
    if pool.empty:
        st.info("None right now. Raise the years, or add Software Engineer and Other under Role to see internships.")
    else:
        st.markdown("**Companies with the most jobs at your level**")
        bars(pool.company.value_counts().head(8), "jobs", "apply_company")
        st.markdown("**Best matches first**")
        best = pool.merge(ranked[["job_id", "match", "have", "needed", "missing"]], on="job_id", how="left")
        best = best.sort_values(["match", "have", "posted_date"], ascending=False, na_position="last")
        st.dataframe(best[["title", "company", "city", "min_years", "match", "missing", "posted_date", "url"]],
                     hide_index=True, width="stretch", column_config={
                         "title": "Title", "company": "Company", "city": "City", "min_years": "Min years",
                         "match": st.column_config.NumberColumn("Skill match", format="%.0f%%",
                                                                help="Blank when the job lists no tracked skill"),
                         "missing": "Skills to add", "posted_date": "Posted",
                         "url": st.column_config.LinkColumn("Link", display_text="Apply")})

with listing:
    only_new = st.toggle("Only new since last run", disabled=new.empty)
    table = (new if only_new else now).sort_values(["first_seen", "posted_date"], ascending=False)
    joined = listed.groupby("job_id").skill.agg(", ".join)
    table = table.assign(skills=table.job_id.map(joined))
    st.dataframe(table[["title", "company", "city", "role", "level", "min_years", "skills", "posted_date", "url"]],
                 hide_index=True, width="stretch",
                 column_config={"title": "Title", "company": "Company", "city": "City", "role": "Role",
                                "level": "Level", "min_years": "Min years", "skills": "Skills",
                                "posted_date": "Posted", "url": st.column_config.LinkColumn("Link", display_text="Open")})
