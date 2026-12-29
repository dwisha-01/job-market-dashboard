-- Run against data/jobs.db (DB Browser for SQLite works well).

-- 1. Skills asked for most in open data analyst jobs, as a share of jobs that list any skill
WITH picked AS (
    SELECT DISTINCT j.job_id FROM jobs j JOIN job_skills s ON s.job_id = j.job_id
    WHERE j.is_open = 1 AND j.role = 'Data Analyst')
SELECT s.skill, COUNT(*) AS jobs,
       ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM picked), 1) AS pct
FROM job_skills s JOIN picked p ON p.job_id = s.job_id
GROUP BY s.skill ORDER BY jobs DESC;

-- 2. Skills that appear together
SELECT a.skill AS skill_1, b.skill AS skill_2, COUNT(*) AS jobs
FROM job_skills a JOIN job_skills b ON a.job_id = b.job_id AND a.skill < b.skill
GROUP BY a.skill, b.skill ORDER BY jobs DESC LIMIT 15;

-- 3. Top three skills for each role
SELECT role, skill, jobs FROM (
    SELECT j.role, s.skill, COUNT(*) AS jobs,
           DENSE_RANK() OVER (PARTITION BY j.role ORDER BY COUNT(*) DESC) AS place
    FROM jobs j JOIN job_skills s ON s.job_id = j.job_id
    WHERE j.is_open = 1 GROUP BY j.role, s.skill)
WHERE place <= 3 ORDER BY role, place;

-- 4. Fresher share by city
SELECT city, COUNT(*) AS open_jobs, SUM(level = 'Fresher') AS fresher_jobs,
       ROUND(100.0 * SUM(level = 'Fresher') / COUNT(*), 1) AS fresher_pct
FROM jobs WHERE is_open = 1 GROUP BY city ORDER BY open_jobs DESC;

-- 5. New jobs per day with a running total (the first day is the starting stock, so it is left out)
SELECT first_seen, COUNT(*) AS new_jobs,
       SUM(COUNT(*)) OVER (ORDER BY first_seen) AS running_total
FROM jobs WHERE first_seen > (SELECT MIN(run_date) FROM runs)
GROUP BY first_seen ORDER BY first_seen;
