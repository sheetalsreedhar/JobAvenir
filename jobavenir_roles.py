"""
JobAvenir — job role categories (role_category in job_postings).

Every posting gets one of 25 roles plus two catch-alls, each in a group:
Tech or Non-Tech. The rules are tried in order and the first match wins:

    1. ROLE_RULES: a regular expression on the lower-case job title,
       e.g. "data scien" -> Data Scientist, "account executive" -> Sales.
       Job-function words come before domain words, so "Software Engineer,
       Internal Audit" is a Software Engineer and "Director, Patient
       Marketing" is Marketing, not Healthcare.
    2. INDUSTRY_FALLBACK: Jobicy's own industry when no title rule matches,
       e.g. a "Partner Enablement Manager" filed under Sales.
    3. "Other Tech" for any remaining title that names a technical job
       (engineer, developer, programmer, architect), otherwise "Other".

The same rules exist in three forms, all built from the lists below:
    - classify(title, industry)  in Python (used for checks)
    - role_case_sql(...)         a SQL CASE expression used by
                                 jobavenir_updater.py and the SQL files
    - ensure_role_categories()   re-applies the rules to every posting in
                                 MySQL once when the app starts, so older
                                 rows follow the current rules too.

To change a role: edit ROLE_RULES or INDUSTRY_FALLBACK here, then run
    python jobavenir_roles.py
which prints the CASE expression to paste into File 2 (Step 7). Re-running
File 2, or restarting the app, applies the change to existing rows.
"""

from __future__ import annotations

import re
from typing import Optional

from sqlalchemy import text

# (role, group, title pattern). Patterns use only syntax that Python's re and
# MySQL 8's REGEXP (ICU) read the same way: |, (), ?, [], \b.
ROLE_RULES = [
    ("AI Engineer", "Tech",
     r"\bai engineer|artificial intelligence engineer|machine learning|\bml engineer|\bmlops\b|\bllm\b|ai/ml|applied (ai|ml)|ai research"),
    ("AI Training & Data Annotation", "Tech",
     r"\bai trainer|ai training|data annotat|annotator|\brater\b|data labell?ing"),
    ("Data Scientist", "Tech", r"data scien"),
    ("Data Engineer", "Tech", r"data engineer|analytics engineer|\betl\b"),
    ("Data Analyst", "Tech",
     r"data analyst|business intelligence|\bbi (analyst|developer|engineer)|analytics (analyst|manager|lead)|insights analyst|reporting analyst"),
    ("Solutions & Sales Engineering", "Tech",
     r"solutions? engineer|sales engineer|solutions? architect|forward deployed|pre-?sales|technical account manager|customer engineer"),
    ("Marketing & Growth", "Non-Tech", r"product marketing"),
    ("Product Management", "Tech",
     r"product manager|product owner|product lead|head of product|director of product|vp,? product|product management"),
    ("Content & Writing", "Non-Tech",
     r"writer|editor|copywrit|journalis|translat|transcri|subtitl|locali[sz]ation|english to |review lead"),
    ("Sales & Business Development", "Non-Tech",
     r"account executive|\bsales\b|business development|\bbdr\b|\bsdr\b|account manager|account director"),
    ("Cybersecurity", "Tech", r"secur|cyber|penetration|\bappsec\b|threat|vulnerab|\bsoc\b|\bgrc\b"),
    ("DevOps, Cloud & SRE", "Tech",
     r"devops|site reliability|\bsre\b|cloud|platform engineer|infrastructure|kubernetes|systems engineer"),
    ("Software Engineer", "Tech",
     r"software|developer|programmer|back-?end|front-?end|full[- ]?stack|\bios\b|android|mobile engineer|web engineer|engineering (manager|lead|director)|head of engineering|vp,? engineering"),
    ("Marketing & Growth", "Non-Tech", r"marketing|campaign|\bseo\b|demand gen|social media|public relations"),
    ("Finance & Accounting", "Non-Tech",
     r"account(ant|ing)|financ|controller|\btax\b|payroll|bookkeep|audit|treasur|fp&a|actuar|billing"),
    ("Healthcare & Medical", "Non-Tech",
     r"nurse|nursing|clinical|medical|physician|therap|pharma|health|dental|patient|psychiat|\brn\b|\blpn\b|doctor|care (manager|coordinator)"),
    ("QA & Testing", "Tech",
     r"\bqa\b|quality assurance|quality engineer|\btest(ing)? (engineer|analyst)|\bsdet\b|tester"),
    ("IT & Network Support", "Tech",
     r"network|system administrator|sysadmin|\bit (support|specialist|manager|technician|administrator)|help ?desk|technical support|desktop support|support engineer"),
    ("UX/UI & Design", "Tech", r"designer|\bux\b|\bui\b|user experience|design lead|creative director"),
    ("Customer Success & Support", "Non-Tech",
     r"customer success|customer support|customer service|client success|customer experience|support specialist|support agent|implementation|onboarding"),
    ("Marketing & Growth", "Non-Tech",
     r"growth|brand|communications|\bpr\b|content"),
    ("Project & Program Management", "Non-Tech",
     r"project manager|program manager|scrum master|delivery manager|\bpmo\b|project coordinator"),
    ("HR & Recruiting", "Non-Tech",
     r"recruit|talent|human resources|\bhr\b|people (partner|operations|ops)|\bbenefits\b|compensation"),
    ("Legal & Compliance", "Non-Tech",
     r"counsel|attorney|legal|paralegal|complian|privacy|regulatory|lawyer|contracts"),
    ("Education & Training", "Non-Tech",
     r"teacher|tutor|instructor|curriculum|education|professor|teaching|trainer|learning (designer|specialist)|instructional"),
    ("Sales & Business Development", "Non-Tech", r"partnerships?|\bgtm\b|go-to-market|revenue|commercial"),
    ("Operations & Strategy", "Non-Tech",
     r"operations|strategy|chief of staff|business analyst|supply chain|logistics|procurement|program (lead|director)"),
    ("Admin & Assistance", "Non-Tech",
     r"assistant|administrat|receptionist|virtual assistant|office manager|coordinator|data entry"),
]

# Jobicy industry -> role, used only when no title rule matches
INDUSTRY_FALLBACK = {
    "Software Engineering": "Software Engineer",
    "Data Science & Analytics": "Data Analyst",
    "DevOps & Infrastructure": "DevOps, Cloud & SRE",
    "Cybersecurity": "Cybersecurity",
    "QA & Testing": "QA & Testing",
    "Technical Support": "IT & Network Support",
    "Web, UI & UX Design": "UX/UI & Design",
    "Creative & Design": "UX/UI & Design",
    "Sales": "Sales & Business Development",
    "Business Development": "Sales & Business Development",
    "Marketing & Sales": "Marketing & Growth",
    "SEO": "Marketing & Growth",
    "Customer Support & Success": "Customer Success & Support",
    "Content & Editorial": "Content & Writing",
    "Project & Program Management": "Project & Program Management",
    "Product & Operations": "Operations & Strategy",
    "Finance & Accounting": "Finance & Accounting",
    "HR & Recruiting": "HR & Recruiting",
    "Legal & Compliance": "Legal & Compliance",
    "Healthcare & Medical": "Healthcare & Medical",
    "Education & E-learning": "Education & Training",
    "Admin & Virtual Assistance": "Admin & Assistance",
}

OTHER_TECH_PATTERN = r"engineer|developer|programmer|architect"

# role -> "Tech" or "Non-Tech" (the sidebar's Job area)
ROLE_GROUP = {"Other Tech": "Tech", "Other": "Non-Tech"}
for _role, _group, _pattern in ROLE_RULES:
    ROLE_GROUP[_role] = _group
for _industry, _role in INDUSTRY_FALLBACK.items():
    if _role not in ROLE_GROUP:
        raise ValueError(f"INDUSTRY_FALLBACK names an unknown role: {_role}")

ALL_ROLES = sorted(ROLE_GROUP)


def role_group(role: str) -> str:
    """Tech or Non-Tech for a role_category value (old values included)."""
    if role in ROLE_GROUP:
        return ROLE_GROUP[role]
    return "Non-Tech" if str(role).lower() in {"non-tech", "other"} else "Tech"


def first_industry(industry: Optional[str]) -> str:
    # Jobicy sends a list; the notebook joins it with "; ". Only the first counts.
    return str(industry or "").split(";")[0].strip()


def classify(title: Optional[str], industry: Optional[str]) -> str:
    """Python version of the rules, e.g. classify("Sr. Data Scientist", "") -> "Data Scientist"."""
    lowered = str(title or "").lower()
    for role, _group, pattern in ROLE_RULES:
        if re.search(pattern, lowered):
            return role
    fallback = INDUSTRY_FALLBACK.get(first_industry(industry))
    if fallback:
        return fallback
    if re.search(OTHER_TECH_PATTERN, lowered):
        return "Other Tech"
    return "Other"


def _sql_string(value: str) -> str:
    # MySQL string literal: backslash and quote are escaped, so \b reaches REGEXP as \b
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def role_case_sql(title_column: str, industry_column: str, indent: str = "       ") -> str:
    """The rules as one SQL CASE expression, e.g. role_case_sql("j.job_title", "j.job_industry")."""
    title = f"LOWER(COALESCE({title_column}, ''))"
    industry = f"TRIM(SUBSTRING_INDEX(COALESCE({industry_column}, ''), ';', 1))"
    lines = ["CASE"]
    for role, _group, pattern in ROLE_RULES:
        lines.append(f"  WHEN {title} REGEXP {_sql_string(pattern)} THEN {_sql_string(role)}")
    for industry_name, role in INDUSTRY_FALLBACK.items():
        lines.append(f"  WHEN {industry} = {_sql_string(industry_name)} THEN {_sql_string(role)}")
    lines.append(f"  WHEN {title} REGEXP {_sql_string(OTHER_TECH_PATTERN)} THEN 'Other Tech'")
    lines.append("  ELSE 'Other'")
    lines.append("END")
    return ("\n" + indent).join(lines)


def reclassify_sql() -> str:
    """UPDATE that applies the current rules to every posting.

    last_seen_at is set to itself so its ON UPDATE CURRENT_TIMESTAMP keeps the
    pull time. Only rows whose role changes are written.
    """
    case_sql = role_case_sql("job_title", "job_industry", indent="    ")
    return (
        "UPDATE job_postings\n"
        f"SET role_category = {case_sql},\n"
        "    last_seen_at = last_seen_at\n"
        f"WHERE role_category <> {case_sql}"
    )


_ROLES_APPLIED = False


def ensure_role_categories(connection) -> int:
    """Apply the current rules to every posting once per app start.

    Returns the number of postings whose role changed (0 on later calls).
    A failure is printed and tried again on the next run.
    """
    global _ROLES_APPLIED
    if _ROLES_APPLIED:
        return 0
    try:
        with connection.session as session:
            result = session.execute(text(reclassify_sql()))
            session.commit()
            changed = int(result.rowcount or 0)
    except Exception as error:
        print(f"[JobAvenir] could not update job roles: {error}", flush=True)
        return 0
    _ROLES_APPLIED = True
    if changed:
        print(f"[JobAvenir] job roles updated for {changed} postings", flush=True)
    return changed


if __name__ == "__main__":
    # Print the CASE expression for the SQL files
    print(role_case_sql("j.job_title", "j.job_industry"))
