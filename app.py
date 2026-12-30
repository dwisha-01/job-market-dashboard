"""Dashboard: streamlit run app.py"""
import os
import sqlite3
from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analysis import (OLDER_DAYS, RECENT_DAYS, match_jobs, open_on, skill_trend, skills_by_role,
                      steady_companies)

DB = Path(os.environ.get("JOBS_DB", Path(__file__).parent / "data" / "jobs.db"))
# Colour carries meaning on every chart: marigold is within the visitor's reach, indigo is the rest of the market.
INDIGO, MARIGOLD, GREEN, RED, GRAY = "#3d4fb8", "#e58e00", "#1b7f5c", "#c8443c", "#a9aec4"
FONT = dict(family="Anek Latin, sans-serif", size=15, color="#1c2340")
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

STYLE = """<style>
.block-container {padding-top: 4.75rem; max-width: 1240px}
.hero {background: #232c74; color: #fff; padding: 2rem 2.25rem 1.75rem; border-radius: 6px}
.hero h1 {font-size: 1.15rem; font-weight: 500; color: #c9d0f7; margin: 0 0 .6rem; padding: 0; letter-spacing: 0}
.hero .say {font-size: clamp(1.9rem, 4.2vw, 3.3rem); line-height: 1.08; font-weight: 650; font-stretch: 112%;
  margin: 0 0 1.4rem; max-width: 22ch; text-wrap: balance}
.squares {display: flex; flex-wrap: wrap; gap: 3px; margin-bottom: 1.1rem}
.squares i {width: var(--s); height: var(--s); border-radius: 2px; background: #5767c9}
.squares i.reach, .key i.reach {background: #ffb627}
.squares i.unknown, .key i.unknown {background: none; box-shadow: inset 0 0 0 1.5px #8c98e2}
.key {display: flex; flex-wrap: wrap; gap: .35rem 1.4rem; font-size: 1rem; color: #e4e8ff}
.key i {display: inline-block; width: .8rem; height: .8rem; border-radius: 2px; margin-right: .45rem; background: #5767c9}
.hero .note {margin: 1rem 0 0; font-size: .95rem; color: #c9d0f7; max-width: 75ch}
.job {display: grid; grid-template-columns: 1fr auto; gap: .2rem 1.5rem; padding: 1rem 0; border-top: 1px solid #cdd2ea}
.job .t {font-size: 1.2rem; font-weight: 600; line-height: 1.25}
.job .m {font-size: 1rem; opacity: .78}
.job a {grid-row: 1 / span 2; grid-column: 2; align-self: center; background: #3d4fb8; color: #fff !important;
  text-decoration: none; padding: .45rem 1.1rem; border-radius: 4px; font-weight: 600}
.job a:hover {background: #232c74}
.job a:focus-visible {outline: 3px solid #ffb627; outline-offset: 2px}
.chips {grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: .35rem; margin-top: .4rem}
.chip {font-size: .92rem; line-height: 1.3; padding: .15rem .6rem; border-radius: 3px; border: 1px solid #b4bbde}
.chip.have {background: #ffdf9e; border-color: #ffdf9e; color: #1c2340}
.chip.up {background: #d5efe3; border-color: #d5efe3; color: #0f5a40}
.chip.down {background: #f9dcd9; border-color: #f9dcd9; color: #8a241d}
.verdict {display: grid; grid-template-columns: 5.5rem 1fr; gap: .6rem 0; align-items: baseline; margin-bottom: .5rem}
.verdict b {font-size: 1.05rem}
@media (max-width: 640px) {.hero {padding: 1.4rem 1.2rem} .job a {grid-row: auto; grid-column: 1 / -1; justify-self: start}}
</style>"""

st.set_page_config(page_title="India tech job market", layout="wide")
st.html(STYLE)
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
def show(fig, key, height, **layout):
    fig.update_layout(height=height, font=FONT, bargap=0.32, margin=dict(l=0, r=44, t=8, b=8), showlegend=False,
                      hoverlabel=dict(font=FONT, bgcolor="#ffffff"), **layout)
    st.plotly_chart(fig, width="stretch", key=key, config={"displayModeBar": False})


def bars(series, unit, key, suffix="", color=INDIGO):
    s = series[::-1]
    fig = go.Figure(go.Bar(
        x=s.values, y=s.index, orientation="h", marker=dict(color=color, cornerradius=3),
        text=[f"{v:,.0f}{suffix}" for v in s.values], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:,.0f}" + suffix + f" {unit}<extra></extra>"))
    show(fig, key, 30 + 36 * len(s), xaxis=dict(visible=False), yaxis=dict(ticksuffix="  "))


def reach_bars(frame, column, key):
    """Open jobs per group, split into those within the visitor's reach and the rest."""
    total = frame[column].value_counts().head(10)[::-1]
    near = frame[frame.reach][column].value_counts().reindex(total.index, fill_value=0)
    fig = go.Figure([
        go.Bar(x=near.values, y=total.index, orientation="h", marker=dict(color=MARIGOLD),
               hovertemplate="%{y}: %{x} within your reach<extra></extra>"),
        go.Bar(x=(total - near).values, y=total.index, orientation="h", marker=dict(color=INDIGO), customdata=total.values,
               text=total.values, hovertemplate="%{y}: %{customdata} open jobs<extra></extra>", textposition="none")])
    for name, n in total.items():
        fig.add_annotation(x=n, y=name, text=f"{n:,}", showarrow=False, xanchor="left", xshift=6)
    show(fig, key, 30 + 36 * len(total), barmode="stack", xaxis=dict(visible=False), yaxis=dict(ticksuffix="  "))


def next_skill_text(nxt):
    gain = nxt.extra_jobs.max()
    tied = nxt[nxt.extra_jobs == gain].skill.tolist()
    if len(tied) == 1:
        return f"Learning {tied[0]} would add {gain} more, the biggest gain from any single skill."
    return f"{', '.join(tied[:-1])} and {tied[-1]} each add {gain} more, the biggest gain."


def next_skill_bars(nxt, key):
    colors = [MARIGOLD if n == nxt.extra_jobs.max() else INDIGO for n in nxt.extra_jobs[::-1]]
    bars(nxt.set_index("skill").extra_jobs, "extra jobs", key, color=colors)


def verdict_html(trend):
    rows = ""
    for name, style in (("Growing", "up"), ("Fading", "down")):
        chips = "".join(f'<span class="chip {style}">{escape(s)}</span>' for s in trend[trend.signal == name].skill)
        rows += f'<b>{name}</b><div class="chips" style="grid-column:2">{chips or "No clear change yet"}</div>'
    return f'<div class="verdict">{rows}</div>'


def years_text(n):
    return "no experience" if n == 0 else f"{n} year{'s' if n > 1 else ''} or less"


options = sorted(skills.skill.unique())
with st.sidebar:
    st.header("About you")
    mine = st.multiselect("Skills you have", options, default=[s for s in ("SQL", "Excel", "Python") if s in options])
    years = st.slider("Years of experience to include, up to", 0, 5, 2)
    level = st.slider("Count a job as a match when you have this % of its skills", 30, 100, 60, 10)
    st.header("Jobs to show")
    roles = st.multiselect("Role", sorted(jobs.role.unique()), default=[r for r in DATA_ROLES if r in set(jobs.role)])
    levels = st.multiselect("Level", ["Fresher", "Mid", "Senior", "Not stated"], placeholder="All levels")
    cities = st.multiselect("City", sorted(jobs.city.unique()), placeholder="All cities")
view = jobs[jobs.role.isin(roles)]
if levels:
    view = view[view.level.isin(levels)]
if cities:
    view = view[view.city.isin(cities)]
now = view[view.is_open == 1].assign(
    reach=lambda d: (d.min_years <= years) & (d.level != "Senior"))
if now.empty:
    st.info("No open jobs match these filters. Add a role, or clear the level and city filters in the sidebar.")
    st.stop()
listed = skills[skills.job_id.isin(now.job_id)]
with_skills = listed.job_id.nunique()

# On a company's first run every job is "first seen", so those can't be counted as new.
new = now[(now.first_seen == last_run) & (now.company.map(added) < last_run)]
first_day = runs.run_date.nunique() == 1
closed = view[(view.is_open == 0) & (view.last_seen >= str((pd.Timestamp(last_run) - pd.Timedelta(days=7)).date()))]
silent = now.min_years.isna() & (now.level != "Senior")
near, unknown = int(now.reach.sum()), int(silent.sum())
size = 18 if len(now) <= 250 else 11 if len(now) <= 700 else 7
order = now.assign(silent=silent, rank=(~now.reach).astype(int) + silent).sort_values(["rank", "min_years"])
squares = "".join(
    f'<i class="{"reach" if j.reach else "unknown" if j.silent else ""}" '
    f'title="{escape(f"{j.title}, {j.company}", quote=True)}"></i>' for j in order.itertuples())
activity = "" if first_day else f" {len(new):,} new since the last run and {len(closed):,} closed in the past 7 days."
st.html(f"""<section class="hero"><h1>India tech job market</h1>
<p class="say">{len(now):,} open jobs. {near:,} {"is" if near == 1 else "are"} within your reach.</p>
<div class="squares" style="--s:{size}px" role="img"
  aria-label="One square per open job: {near} within reach, {unknown} with no experience stated">{squares}</div>
<div class="key"><span><i class="reach"></i>{near:,} ask for {years_text(years)}</span>
<span><i></i>{len(now) - near - unknown:,} want more, or have a senior title</span>
<span><i class="unknown"></i>{unknown:,} don't say</span></div>
<p class="note">Updated {pd.Timestamp(last_run):%d %b %Y} from {len(latest) - len(failed)} company job boards.{activity}
The sample leans towards startups and global tech firms, so it isn't the whole market.</p></section>""")
if failed:
    st.warning("Not updated in the last run: " + ", ".join(failed))

with sqlite3.connect(":memory:") as con:
    listed.to_sql("job_skills", con, index=False)
    now[["job_id"]].to_sql("picked", con, index=False)
    pd.DataFrame({"skill": pd.Series(mine, dtype="str")}).to_sql("my_skills", con, index=False)
    matched = con.execute(MATCHED_NOW, {"level": level}).fetchone()[0]
    nxt = pd.read_sql(NEXT_SKILL, con, params={"level": level})
trend, n_new, n_old = skill_trend(view, skills[skills.job_id.isin(view.job_id)], last_run)

overview, skill_tab, learn, apply_tab, trend_tab, listing = st.tabs(
    ["Overview", "Skills", "What to learn next", "Where to apply", "Growing or fading", "All jobs"])

with overview:
    st.subheader("How many jobs are open to freshers?")
    stated = now.min_years.dropna()
    if stated.empty:
        st.info("None of these jobs state a number of years.")
    else:
        st.markdown(f"{'Not many. ' if (stated <= 1).mean() < 0.25 else ''}Of the {len(stated):,} jobs that state a number, {(stated <= 1).mean():.0%} ask for 1 year "
                    f"or less, {(stated <= 2).mean():.0%} for 2 or less, and {(stated >= 5).mean():.0%} want 5 or more.")
        years_asked = stated.clip(upper=10).astype(int).value_counts().reindex(range(11), fill_value=0)
        close = now[now.reach].min_years.clip(upper=10).astype(int).value_counts().reindex(range(11), fill_value=0)
        ticks = [str(y) if y < 10 else "10+" for y in years_asked.index]
        fig = go.Figure([
            go.Bar(x=ticks, y=close.values, marker=dict(color=MARIGOLD),
                   hovertemplate="%{x} years: %{y} within your reach<extra></extra>"),
            go.Bar(x=ticks, y=(years_asked - close).values, marker=dict(color=INDIGO), customdata=years_asked.values,
                   hovertemplate="%{x} years: %{customdata} open jobs<extra></extra>")])
        for tick, n in zip(ticks, years_asked.values):
            fig.add_annotation(x=tick, y=n, text=str(n), showarrow=False, yshift=11)
        show(fig, "experience", 300, barmode="stack", yaxis=dict(visible=False, range=[0, years_asked.max() * 1.15]),
             xaxis=dict(type="category", title="Minimum years"))

    a, b = st.columns(2, gap="large")
    with a:
        st.subheader("Which skills matter most?")
        if with_skills:
            top_skills = listed.skill.value_counts()
            st.markdown(f"{top_skills.index[0]} leads, named in {top_skills.iloc[0] / with_skills:.0%} of the "
                        f"{with_skills:,} jobs that list skills.")
            bars(top_skills.head(8) / with_skills * 100, "of jobs", "overview_skills", "%")
        else:
            st.info("None of these jobs name a tracked skill.")
    with b:
        st.subheader("Which skill should come next?")
        if nxt.empty:
            st.info("No single skill adds more matches. Try a lower match level in the sidebar.")
        else:
            st.markdown(f"You match {matched:,} jobs today. {next_skill_text(nxt)}")
            next_skill_bars(nxt.head(8), "overview_next")

    st.subheader("Where are the jobs?")
    cities_now, firms = now.city.value_counts(), now.company.value_counts()
    st.markdown(f"{cities_now.index[0]} has {cities_now.iloc[0]:,} of the {len(now):,} open jobs, and {firms.index[0]} "
                f"is hiring the most. The orange part of each bar is within your reach.")
    a, b = st.columns(2, gap="large")
    with a:
        reach_bars(now, "city", "city")
    with b:
        reach_bars(now, "company", "company")

    st.subheader("What is changing?")
    st.markdown(f"Skills in jobs posted in the last {RECENT_DAYS} days, compared with older ones. This is an early signal.")
    if trend.empty:
        st.info("Not enough postings to compare. Add more roles or clear a filter.")
    else:
        st.html(verdict_html(trend))
    st.markdown("**Open jobs over time**")
    days = sorted(runs.run_date.unique())
    if len(days) < 3:
        st.info("The trend appears after three days of collection.")
    else:
        steady = view[view.company.isin(steady_companies(runs))]
        st.caption(f"Counts the {len(steady_companies(runs))} companies collected since {pd.Timestamp(days[0]):%d %b}, "
                   "so adding a company later doesn't look like growth. Your filters apply here too.")
        ticks = dict(tickvals=pd.to_datetime(days)) if len(days) <= 10 else dict(nticks=10)
        count = [len(open_on(steady, d, last_run)) for d in days]
        fig = go.Figure(go.Scatter(x=pd.to_datetime(days), y=count, mode="lines+markers", line=dict(color=INDIGO, width=3),
                                   marker=dict(size=9),
                                   hovertemplate="%{x|%d %b}: %{y:,} open jobs<extra></extra>"))
        show(fig, "over_time", 300, hovermode="x", yaxis=dict(rangemode="tozero", gridcolor="#e3e6f3"),
             xaxis=dict(showgrid=False, tickformat="%d %b", **ticks))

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
            colorscale=[[0, "#f4f5fc"], [1, "#98a4ea"]], zmin=0, zmax=100, showscale=False, xgap=2, ygap=2,
            texttemplate="%{z:.0f}%", textfont=dict(color="#1c2340"),
            hovertemplate="%{y} in %{x}: %{z:.0f}%<extra></extra>"))
        show(fig, "skills_by_role", 80 + 36 * len(share), yaxis=dict(autorange="reversed", ticksuffix="  "),
             xaxis=dict(side="top"))

with trend_tab:
    st.subheader("Is a skill growing or fading?")
    st.caption(f"Compares {n_new} jobs posted in the last {RECENT_DAYS} days with {n_old} posted "
               f"{RECENT_DAYS + 1} to {OLDER_DAYS} days ago. Older jobs that closed before we started collecting "
               "are missing, so treat this as an early signal that gets better with time.")
    if trend.empty:
        st.info("Not enough postings for a verdict. Add more roles or clear a filter.")
    else:
        st.html(verdict_html(trend))
        top = trend.reindex(trend.change.abs().sort_values(ascending=False).index).head(12).sort_values("change")
        fig = go.Figure(go.Bar(
            x=top.change, y=top.skill, orientation="h", text=[f"{v:+.0f}" for v in top.change],
            textposition="outside", cliponaxis=False, customdata=top[["older_pct", "recent_pct", "signal"]],
            marker=dict(cornerradius=3, color=[{"Growing": GREEN, "Fading": RED}.get(s, GRAY) for s in top.signal]),
            hovertemplate="%{y}: %{customdata[0]}% to %{customdata[1]}% of jobs<br>%{customdata[2]}<extra></extra>"))
        st.caption("Change in share of jobs, in percentage points. Green is growing, red is fading, "
                   "grey could be chance or one company's hiring.")
        show(fig, "trend", 30 + 36 * len(top), xaxis=dict(visible=False), yaxis=dict(ticksuffix="  "))
        with st.expander("See every skill"):
            st.dataframe(trend, hide_index=True, width="stretch", column_config={
                "skill": "Skill", "recent_pct": "Recent %", "older_pct": "Older %", "change": "Change (points)",
                "mentions": "Jobs", "signal": "Signal"})

with learn:
    st.subheader(f"You match {matched:,} of {with_skills:,} jobs today")
    if nxt.empty:
        st.info("No single skill adds more matches. Try a lower match level.")
    else:
        st.markdown(next_skill_text(nxt))
        next_skill_bars(nxt, "next_skill")

with apply_tab:
    fresh = st.toggle("Only jobs posted in the last 90 days", value=True)
    pool = now[(now.min_years <= years) | now.level.isin(["Fresher", "Not stated"])]
    pool = pool[~((pool.level == "Senior") | (pool.min_years > years))]
    if fresh:
        pool = pool[pd.to_datetime(pool.posted_date) >= pd.Timestamp(last_run) - pd.Timedelta(days=90)]
    ranked = match_jobs(pool, skills, mine)
    good = ranked[ranked.match >= level]
    st.subheader(f"{len(pool)} jobs fit your experience, and {len(good)} also match your skills")
    if pool.empty:
        st.info("None right now. Raise the years in the sidebar, or add Software Engineer and Other under Role to see internships.")
    else:
        best = pool.merge(ranked[["job_id", "match", "have", "needed", "missing"]], on="job_id", how="left")
        best = best.sort_values(["match", "have", "posted_date"], ascending=False, na_position="last")
        asked = skills.groupby("job_id").skill.agg(list)
        rows = ""
        for j in best.head(8).itertuples():
            wanted = sorted(asked.get(j.job_id, []), key=lambda s: (s not in mine, s))
            chips = "".join(f'<span class="chip {"have" if s in mine else ""}">{escape(s)}</span>' for s in wanted)
            ask = "Experience not stated" if pd.isna(j.min_years) else "No experience needed" if j.min_years == 0 else f"{int(j.min_years)}+ years"
            fit = "No skills listed" if pd.isna(j.match) else f"{j.match:.0f}% skill match"
            link = f'<a href="{escape(j.url, quote=True)}" target="_blank" rel="noopener">View job</a>'
            rows += (f'<div class="job"><div class="t">{escape(j.title)}</div>{link if j.url.startswith("https://") else ""}'
                     f'<div class="m">{escape(j.company)}, {escape("city " + j.city.lower() if j.city == "Not specified" else j.city)}. {ask}. {fit}.</div>'
                     f'<div class="chips">{chips}</div></div>')
        st.caption("Best matches first. Filled skills are ones you have, outlined ones are missing. Jobs that don't state "
                   "experience are included, and senior titles are left out.")
        st.html(rows)
        if len(best) > 8:
            with st.expander(f"See all {len(best)} jobs"):
                st.dataframe(best[["title", "company", "city", "min_years", "match", "missing", "posted_date", "url"]],
                             hide_index=True, width="stretch", column_config={
                                 "title": "Title", "company": "Company", "city": "City", "min_years": "Min years",
                                 "match": st.column_config.NumberColumn("Skill match", format="%.0f%%"),
                                 "missing": "Skills to add", "posted_date": "Posted",
                                 "url": st.column_config.LinkColumn("Link", display_text="View job")})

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
