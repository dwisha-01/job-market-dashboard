# Power BI report: how it works

Open `JobMarket.pbix`. After running `python collect.py`, click **Home > Refresh** to load the new data.

If the project folder moves, or on another computer: **Transform data > Edit parameters**, then set
`DataFolder` to the full path of the `data` folder.

## Model
- `jobs` (one) to `job_skills` (many) on `job_id`, filtering both ways, so choosing a skill filters jobs too.
- `my_skills` is unconnected on purpose. It only tells the formulas which skills you picked.
- `skill_trend` and `daily_open_jobs` are calculated in Python (`analysis.py`).

## Pages
1. **Market overview:** open jobs by city, company and years of experience asked for, and the daily trend.
2. **Skills:** share of jobs asking for each skill, overall and by role, and which skill to learn next.
3. **Growing or fading:** each skill's share in the last 30 days against 31 to 120 days ago.
4. **Where to apply:** jobs from the last 90 days asking for 2 years or less, ranked by skill match.

The formulas are in `measures.dax`, and in the report under the `jobs` table.
