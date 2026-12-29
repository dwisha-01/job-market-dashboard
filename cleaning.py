"""Turns raw job posting text into clean fields. No network or database code here."""
import html
import re

CITIES = {
    "Bengaluru": r"bengaluru|bangalore", "Mumbai": r"mumbai|bombay", "Pune": r"pune",
    "Hyderabad": r"hyderabad", "Chennai": r"chennai", "Kolkata": r"kolkata",
    "Delhi NCR": r"delhi|gurgaon|gurugram|noida|ncr", "Ahmedabad": r"ahmedabad",
    "Jaipur": r"jaipur", "Kochi": r"kochi|cochin", "Chandigarh": r"chandigarh|mohali",
    "Indore": r"indore", "Coimbatore": r"coimbatore",
}

# Checked in order: the first match wins.
ROLES = [
    ("Data Scientist / ML", r"data scien|machine learning|\bml\b|\bai engineer|applied scien|decision scien"),
    ("Data Engineer", r"data engineer|analytics engineer|\betl\b|data platform|data warehouse"),
    ("Business Analyst", r"business analyst|business intelligence|\bbi\b|product analyst|business analytics"),
    ("Data Analyst", r"data analy|analytics|reporting analyst|insights analyst"),
    ("Other Analyst", r"\banalyst\b"),
    ("Software Engineer", r"software|developer|\bsde\b|\bsdet\b|full.?stack|front.?end|back.?end|devops|"
                          r"site reliability|\bsre\b|android|\bios\b|engineer"),
]
NOT_SOFTWARE = r"sales|solutions?|support|customer|success|account|pre.?sales|civil|mechanical"

# Plain names ignore case. Names that are also English words need their own rule.
_PLAIN = {
    "SQL": r"sql", "Python": r"python", "Power BI": r"power\s?bi", "Tableau": r"tableau",
    "Looker": r"looker", "Qlik": r"qlik\w*", "Google Sheets": r"google sheets",
    "Pandas": r"pandas", "NumPy": r"numpy", "Statistics": r"statistics|statistical",
    "A/B Testing": r"a/b test\w*", "Machine Learning": r"machine learning",
    "PyTorch": r"pytorch", "TensorFlow": r"tensorflow", "LLMs": r"llms?|large language models?",
    "Spark": r"spark|pyspark", "Hadoop": r"hadoop", "Hive": r"hive", "Kafka": r"kafka",
    "Airflow": r"airflow", "dbt": r"dbt", "ETL": r"etl|elt", "Snowflake": r"snowflake",
    "Databricks": r"databricks", "BigQuery": r"big\s?query", "Redshift": r"redshift",
    "PostgreSQL": r"postgres(?:ql)?", "MySQL": r"mysql", "MongoDB": r"mongo\s?db",
    "Redis": r"redis", "Elasticsearch": r"elastic\s?search", "AWS": r"aws|amazon web services",
    "GCP": r"gcp|google cloud", "Azure": r"azure", "Docker": r"docker",
    "Kubernetes": r"kubernetes|k8s", "Terraform": r"terraform", "Jenkins": r"jenkins",
    "CI/CD": r"ci\s?/\s?cd", "Git": r"git", "Linux": r"linux", "Java": r"java",
    "JavaScript": r"javascript", "TypeScript": r"typescript", "React": r"react(?:\.?js)?",
    "Node.js": r"node\.?js", "C++": r"c\+\+", "C#": r"c#", "Scala": r"scala",
    "Kotlin": r"kotlin", "Spring Boot": r"spring\s?boot", "Django": r"django",
    "REST APIs": r"rest(?:ful)? apis?", "SAS": r"sas", "Jira": r"jira",
}
SKILLS = {k: re.compile(rf"(?<![\w]){'(?:' + v + ')'}(?![\w+#])", re.I) for k, v in _PLAIN.items()}
SKILLS["Excel"] = re.compile(
    r"(?:(?:MS|Microsoft|Advanced)[\s-]+Excel\b)|(?<!\w)Excel(?=\s*(?:[,/();.&]|and\b|or\b|skills|spreadsheet|$))")
SKILLS["R"] = re.compile(r"(?:[,/(]\s?|\bor\s|\band\s|\bin\s)R(?=\s?[,/).;]|\sand\b|\sor\b|\sprogramming)")
SKILLS["Go"] = re.compile(r"\b[Gg]olang\b|(?:[,/(]\s?|\bor\s)Go(?=\s?[,/).;]|\sor\b)")

_NUM = r"(\d{1,2})"
_YEARS = r"\s*\+?\s*(?:years?|yrs?)"
EXPERIENCE = [
    re.compile(_NUM + r"\s*\+?\s*(?:-|–|—|to)\s*\d{1,2}" + _YEARS, re.I),
    re.compile(_NUM + r"\s*\+\s*(?:years?|yrs?)", re.I),
    re.compile(_NUM + r"\s+or more\s+(?:years?|yrs?)", re.I),
    re.compile(r"(?:minimum|at least|min\.?)(?:\s+of)?\s+" + _NUM + _YEARS, re.I),
    re.compile(_NUM + _YEARS + r"[^.\n]{0,40}experience", re.I),
]


def plain_text(raw):
    """HTML (sometimes escaped twice) to readable text, one line per block."""
    text = html.unescape(html.unescape(raw or ""))
    text = re.sub(r"<(?:br|/p|/li|/div|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text).replace("\xa0", " ")
    return re.sub(r"[ \t]+", " ", text).strip()


def in_india(location, country=None):
    if country:
        return country.upper() == "IN"
    city = "|".join(CITIES.values())
    return bool(re.search(rf"\b(?:india|{city})\b", location or "", re.I))


def clean_city(location):
    found = [c for c, p in CITIES.items() if re.search(rf"\b(?:{p})\b", location or "", re.I)]
    if len(found) == 1:
        return found[0]
    if found:
        return "Multiple cities"
    return "Remote" if re.search("remote", location or "", re.I) else "Not specified"


def classify_role(title):
    for role, pattern in ROLES:
        if re.search(pattern, title, re.I):
            if role == "Software Engineer" and re.search(NOT_SOFTWARE, title, re.I):
                return "Other"
            return role
    return "Other"


def min_years(text):
    """Years of experience a posting asks for: the largest minimum it mentions.

    Postings often ask for "8+ years overall" and "1-2 years with AI", so the first number can mislead.
    A company describing its own age ("15+ years in business") is skipped.
    """
    found = set()
    for pattern in EXPERIENCE:
        for m in pattern.finditer(text):
            if m.start() and text[m.start() - 1] in "0123456789-\u2013\u2014":
                continue  # the upper end of a range such as 3-6 years
            if re.search(r"\d\s*(?:to|-|\u2013|\u2014)\s*$", text[max(0, m.start() - 6):m.start()]):
                continue
            if re.match(r"\s*(?:ago|old|in business|of history|of heritage|running)", text[m.end():], re.I):
                continue
            if int(m.group(1)) <= 20:
                found.add(int(m.group(1)))
    return max(found) if found else None


def classify_level(title, years):
    if re.search(r"\bintern(?:ship)?\b|trainee|fresher|graduate|campus", title, re.I):
        return "Fresher"
    if re.search(r"senior|\bsr\b|lead|principal|staff|manager|head|director|architect|\bvp\b", title, re.I):
        return "Senior"
    if years is None:
        return "Not stated"
    return "Fresher" if years <= 1 else "Mid" if years < 5 else "Senior"


def find_skills(text):
    return {name for name, pattern in SKILLS.items() if pattern.search(text)}


def drop_boilerplate(skill_sets, share=0.8, minimum=10):
    """Remove skills found in nearly every posting at one company.

    These come from the 'About us' paragraph (Databricks mentions Spark
    everywhere, even in sales jobs), not from the job's own requirements.
    """
    if len(skill_sets) < minimum:
        return skill_sets
    everywhere = {s for s in set().union(*skill_sets)
                  if sum(s in x for x in skill_sets) / len(skill_sets) >= share}
    return [x - everywhere for x in skill_sets]
