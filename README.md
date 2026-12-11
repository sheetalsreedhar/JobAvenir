# JobAvenir

**U.S. Tech Job Market & Skill Analysis · Career Intelligence Dashboard**

> **Advanced Database Technologies (ADT) course project**  
> **Team:** Sheetal Sreedhar and Mounika Kage  
> **Last updated:** November 30, 2026

## Project overview

**JobAvenir** combines standardized occupation and skill data from **O*NET** with saved remote job-posting data from the **Jobicy Jobs API** to support job exploration, skill-demand analysis, company research, and career skill-gap assessment. **Python / Pandas** handle data collection and preparation; **MySQL 8 / MySQL Workbench** store and query the relational data; an interactive **Streamlit + Plotly frontend has now been implemented and run locally against `jobavenir_db`**. The application reads database records rather than generating illustrative job listings. The Login and Sign Up buttons are currently **frontend placeholders**; the teammate responsible for authentication will integrate their behavior separately.

The database and frontend are implemented; **public deployment and complete signed-in-user testing are not yet verified**. This README documents both the Milestone 2 database work and the subsequent Streamlit dashboard development.

The team switched from Greenhouse to Jobicy for public API access, and from Snowflake to MySQL for local, no-cost development. Jobicy results represent the *collected sample of recent remote jobs eligible for U.S. applicants*, not the entire U.S. job market.

## Data sources

| Source | Dataset / derived file | Prepared rows | Purpose |
|---|---|---:|---|
| O*NET | `occupations_clean.csv` | 1,016 | Standardized occupations and descriptions |
| O*NET | `software_skills_clean.csv` | 31,821 | Occupation–software associations |
| O*NET | `job_titles_clean.csv` | 54,269 | Alternative occupation titles |
| Jobicy API | `jobicy_jobs_clean.csv` | 845 (verified Nov 2026 snapshot) | Saved postings/descriptions; changes when new pulls are loaded |
| Derived from Jobicy | `job_skills_clean.csv` | 580 | Extracted job–skill pairs |
| O*NET | `essential_skills_clean.csv` | 18,200 | Occupation-specific essential-skill ratings |
| O*NET | `transferable_skills_clean.csv` | 45,500 | Occupation-specific transferable-skill ratings |

Row counts for the original five files were recorded during preparation. **The new Essential and Transferable staging imports were independently verified in MySQL Workbench on November 5, 2026.** Jobicy data is a saved snapshot and changes when the API is queried again.

## Processing completed before November 5

- Explored the original O*NET Occupation Data, Software Skills, and Job Titles datasets in Jupyter Notebook: column names, row counts, missing values, and duplicates.
- Renamed columns for SQL (for example, `O*NET-SOC Code` → `occupation_id`) and preserved O*NET codes as text.
- Kept valid Job Titles rows with missing optional `Short Title` values (49,814 missing in the source inspection).
- Retrieved Jobicy postings using API filters, including `geo=usa` and role-based `tag` searches; cleaned HTML descriptions and deduplicated posting IDs.
- Built a preliminary keyword-based technical skill extractor and exported `job_skills_clean.csv`. Skill mentions are **not** proof that a skill is required.
- Created `jobavenir_db` in MySQL with **5 staging tables and 7 relational tables** using `sql/JobAvenir_01_Create_Database_MySQL.sql`.
- Prepared `sql/JobAvenir_02_Load_and_Analyze_MySQL.sql` for normalized loading, relationship checks, CRUD examples, and job-skill-demand queries. Actual execution of all those steps must be verified separately.

## November 5, 2026 — Essential and Transferable Skills update

### 1. Cleaned the two new O*NET datasets

Cleaned both CSVs in Python/Pandas using the same 15-column mapping:

| Original O*NET column | Cleaned column |
|---|---|
| O*NET-SOC Code | `occupation_id` |
| Title | `occupation_title` |
| Element ID | `element_id` |
| Element Name | `skill_name` |
| Scale ID | `scale_id` |
| Scale Name | `scale_name` |
| Data Value | `data_value` |
| N | `sample_size` |
| Standard Error | `standard_error` |
| Lower CI Bound | `lower_ci_bound` |
| Upper CI Bound | `upper_ci_bound` |
| Recommend Suppress | `recommend_suppress` |
| Not Relevant | `not_relevant` |
| Date | `date_updated` |
| Domain Source | `domain_source` |

Processing included trimming text, retaining missing optional statistical fields, converting numeric rating fields, standardizing Y/N flags, examining duplicate rating keys, and checking occupation IDs against O*NET occupations. The identity of a rating is **(`occupation_id`, `element_id`, `scale_id`)**; different rating scales for the same occupation/skill are valid separate records. Preserve `scale_id` rather than averaging scales together.

### 2. Staged in MySQL

The two cleaned CSVs were first loaded with separate scripts (03 and 04), and the staging imports were verified in MySQL Workbench on November 5: `stg_essential_skills` = **18,200** rows and `stg_transferable_skills` = **45,500** rows. Later the same day the skills tables were consolidated (next section), and scripts 03 and 04 were merged into Files 1 and 2.

## November 5, 2026 — One skills table

All skills now live in **one `skills` table** with a `skill_category` field, instead of a separate table for each type of skill. Scripts 01b, 03 and 04 were merged into File 1 (create) and File 2 (load), so the database is built with two scripts.

| Core table | What it holds |
|---|---|
| `occupations` | O*NET occupations |
| `skills` | Every skill once. `skill_category` = Technology, Essential or Transferable; `skill_source` = O*NET or Jobicy; `onet_element_id` for Essential and Transferable skills |
| `job_titles` | O*NET alternative titles |
| `occupation_technology_skills` | Technology skills per occupation, with the technology type and the Hot Technology / In Demand flags |
| `occupation_skill_ratings` | Essential and Transferable ratings per occupation (Importance and Level), replacing the two separate rating tables |
| `companies` | Companies from Jobicy postings |
| `job_postings` | Jobicy postings |
| `job_skills` | Jobicy posting ↔ skill links |

The database has **18 tables (7 staging + 11 core, including `skill_aliases`, `app_users` and `user_skills` added later the same day)** and two views: `market_skill_demand`, and `occupation_skills`, which lists every occupation–skill pair of any category in one place (importance and level for Essential/Transferable skills; Hot Technology / In Demand flags for Technology skills) without storing anything twice.

Design notes:

- A skill is stored once whatever its type, so O*NET occupations and Jobicy postings point to the same `skill_id`.
- The two occupation link tables hold different facts: a Technology skill is *used* (with Hot Technology / In Demand flags), while an Essential or Transferable skill is *rated* (Importance and Level, with statistics).
- The skill name and scale name are no longer repeated in every rating row. The skill comes from `skills`, and `scale_id` is IM (Importance) or LV (Level).
- `date_updated` was written two ways in the source files ('08/2026' and 'Aug-26'); it is stored as 'YYYY-MM'.
- Jobicy keywords that match an O*NET name exactly (Python, Tableau, PostgreSQL, Snowflake, Docker, Microsoft Excel) reuse that skill; the others are linked through `skill_aliases` (next section).

**Test build (November 5, MySQL 8.0.46, fresh database):** `occupation_technology_skills` = 31,821; `occupation_skill_ratings` = 63,700 (18,200 + 45,500); every validation check = 0. Rebuilt on Mounika's machine (MAMP, MySQL 8.0) the same evening.

## November 5, 2026 — Broader Jobicy collection and skill aliases

**Collection without role tags.** Notebook 02 no longer searches five role tags. Each pull makes one search for all U.S.-eligible jobs plus one search per Jobicy industry (16), following `nextCursor` pages, and saves every response under `data/jobicy/raw/<UTC time>/`. Cleaning combines all pulls, so the dataset grows with each pull; the 31 Oct pull is kept. Jobicy asks for at most one pull per hour, and the notebook refuses to start a pull within an hour of the last one. Because postings from every industry now arrive, File 2 labels postings that match no role rule as `Other Tech` (technical title or tech industry) or `Non-Tech`.

**Skill aliases.** A new `skill_aliases` table maps each Jobicy keyword whose O*NET name differs to that O*NET skill:

| Jobicy keyword | O*NET skill |
|---|---|
| SQL | Structured query language SQL |
| AWS | Amazon Web Services AWS software |
| Power BI | Microsoft Power BI |
| Java | Oracle Java |

Postings and occupations now share one `skill_id` for each of these, so there are no Jobicy-only skills (`skills` = 8,788) and posting mentions can be compared with O*NET's Hot Technology / In Demand flags (File 2, analytical query 8). An existing database needs no rebuild: run File 1 again (it adds `skill_aliases`) and then File 2, which moves any old Jobicy-only skill links onto the O*NET skills.

**First broad pull (6 Nov 2026, 01:34 UTC):** 27 saved responses. Combined with the 31 Oct pull: **845 unique postings** (771 new) from 219 companies, 601 with a salary range, and 580 job–skill links. File 2 classifies 341 postings as tech (227 Other Tech plus the five named roles) and 504 as Non-Tech. Seniority is skewed toward Senior (360) and Director (306) postings.

## November 5, 2026 — User profiles for the skill-gap feature

The profile-analysis data model supports comparing a user’s saved skills with skills associated with a target occupation. Two tables store those records:

| Table | What it holds |
|---|---|
| `app_users` | A user: display name, unique email, target occupation (FK to `occupations`), `is_demo` flag |
| `user_skills` | The skills a user has (FK to `skills`), with a self-rated proficiency from 1 to 5 |

For development and demonstration, File 2 loads **three synthetic demo profiles** (`is_demo = 1`, example.com addresses) aiming at Data Scientists, Software Developers and Business Intelligence Analysts. They are used by:

- **CRUD demo (File 2 Step 13):** create a profile with skills, read it, change its target occupation and a proficiency, then delete it (the delete cascades to its skills). Everything is rolled back.
- **Skill-gap queries (analytical queries 9 and 10):** the skills a user's target occupation needs (importance ≥ 3.5, or a Technology skill marked In Demand) that the user lacks, ranked by how often job postings mention them, and each user's readiness percentage.
- **Invalid-data demos (Step 14):** a proficiency outside 1–5 and a duplicate email are rejected, alongside the duplicate key, invalid foreign key and invalid skill category cases.

The database diagram is in `docs/JobAvenir_ERD.png` (source: `docs/JobAvenir_ERD.mmd`).

## MySQL setup and reproduction

**Requirements:** MySQL 8.0+ (MySQL Community Server, or MAMP 7+ with MySQL 8.0 selected), MySQL Workbench, Python 3, and Jupyter or VS Code for the notebooks. Install the Python packages with `python -m pip install -r requirements.txt` (Pandas, Requests, Beautiful Soup, `mysql-connector-python`, ipykernel).

1. Clone this repository and connect MySQL Workbench to your MySQL server (MAMP uses port 8889 by default, standard MySQL 3306).
2. If you are **intentionally rebuilding an old local database**, make a backup first. Dropping `jobavenir_db` deletes all local tables and records. Do **not** drop an already populated database merely to run the Streamlit frontend.
3. Run `sql/JobAvenir_01_Create_Database_MySQL.sql` to create the 19 tables (18 until 8 Dec 2026, when `user_hidden_skills` was added).
4. Import the five O*NET CSVs (occupations, software skills, job titles, essential skills, transferable skills) with `notebooks/importing_onet_data_into_MySql.ipynb`. If your MySQL server is not on port 3306 (MAMP uses 8889), first create a `.env` file in the project folder containing `MYSQL_PORT=8889`; `.env` is not committed, so each teammate keeps their own port. The notebook takes a few seconds, empties each staging table first, and checks every count against its CSV. The Workbench Table Data Import Wizard also works, but it is slow on these files, and an import that is stopped or run twice leaves wrong counts.
5. Import the two Jobicy CSVs with `notebooks/importing_jobicy_data_into_MySql.ipynb` (`REPLACE_STAGING = 1`; it reads the same `.env`). Clear both notebooks' outputs before committing them.
6. Run `sql/JobAvenir_02_Load_and_Analyze_MySQL.sql`. Every validation count should be 0, and the row counts should match `sql/JobAvenir_MySQL_README.txt`. (Role counts differ from that file since the 25 job roles were introduced on 6 Dec 2026.)
   **Database built before December?** Run File 1 again; it is safe to re-run. It has no DROP statements: it creates only the tables that are missing (such as `user_hidden_skills`), and its Part C adds the two log-in columns to an older `app_users` table. Re-running File 2 also re-applies the current job-role rules. (Files 4, 5 and 6 did these steps separately until 11 Dec 2026, when they were merged into Files 1 and 2.)
7. Capture the outputs and screenshots of the CRUD demo and analytical queries for the ADT milestone submission.

**Collecting new Jobicy postings:** in `notebooks/02_Jobicy_Data_Collection.ipynb`, set `COLLECT_NEW_DATA = 1` and run all cells (at most once per hour; a few pulls a day is plenty). It saves the new raw responses and rewrites `jobicy_jobs_clean.csv` and `job_skills_clean.csv` with every pull combined. Then repeat steps 5 and 6. Set `COLLECT_NEW_DATA` back to 0 before committing, and commit the new `data/jobicy/raw/<UTC time>/` folder with the cleaned CSVs.

**Safety:** Never commit database passwords, `.env` files, or other secrets. GitHub shares source files, **not the running local MySQL database**; teammates need to create their own copy using these scripts and datasets. Pull the latest changes before editing and commit meaningful updates as you go.

## Streamlit frontend — implemented in November 2026

The main application entry point is **`streamlit_app.py`**, run locally with `python -m streamlit run streamlit_app.py`. It queries the existing `jobavenir_db` using Streamlit's SQL connection (`st.connection` backed by SQLAlchemy and the PyMySQL driver). The application does **not** recreate the database. Core queries read from `job_postings`, `companies`, `job_skills`, `skills`, `occupations`, `app_users`, and `user_skills`, plus the MySQL views `market_skill_demand` and `occupation_skills`. Sign up, log in and profile editing write to `app_users` / `user_skills` only for the signed-in account (see **Log in and Sign up** below).

### Current dashboard pages

| Page | Implemented features | Data source |
|---|---|---|
| **Dashboard** | Welcome banner; 4 MySQL KPI cards (job postings, companies, extracted skills, posting links); three latest published job cards with original posting links; role mix, skill mentions and salary charts; **Top industries** (meter list) and **Top 5 hiring companies** (lollipop chart), whose style is set in `DASHBOARD_CHART_STYLE` at the top of `streamlit_app.py`; job suggestions based on profile-skill overlap for a signed-in user | `job_postings`, `companies`, `job_skills`, `skills`, `user_skills` |
| **Explore Jobs** | Filtered job table showing title, company, role, seniority, the countries a job accepts applicants from, extracted skills, salary, publication date, and a **View / Apply** link when present; with skills typed in the sidebar, a **Your skills mentioned** column and best matches first; individual posting details | `job_postings` joined to `companies`; `job_skills` joined to `skills` |
| **Skill Insights** | **MOST IN-DEMAND SKILLS** heading; skill-demand heatmap by role, most-mentioned skills, role-specific mention percentages, and results table; two aligned/height-matched bar charts | `market_skill_demand` |
| **Companies** | **Job postings by company** heading and **Total number of job postings by company** subheading; company-name search; ranking chart and listing table; dynamically updated year/month KPI cards | `companies` joined to `job_postings` |
| **Profile Analysis** | Skill-gap analysis for the signed-in user's target occupation: coverage cards, coverage by skill type (Technology / Essential / Transferable), what to learn next ranked by job-posting mentions and O*NET importance, with **I have it** / **Not for me** tick boxes on each missing skill, missing skills employers mention, a full checklist per skill type, and collected jobs that use the user's skills. Visitors see the same analysis for a read-only demo profile, with Log in / Sign up buttons. The target occupation can be chosen or changed on the page | `app_users`, `user_skills`, `user_hidden_skills`, `occupations`, `occupation_skills` |
| **My Profile** (signed-in users) | Edit display name and target occupation; **Workplace skills** questions: each O*NET Essential and Transferable skill asked as a plain question, answered Not yet / Beginner / Comfortable / Strong / Expert and saved in `user_skills` (by default only the skills O*NET rates 3.5 or more for the target job); search the skill catalog and add, re-rate or remove skills | `app_users`, `user_skills`, `skills` |

**Accounts:** The top bar shows **Dashboard**, **Log in** and **Sign up** for visitors, and **My profile** and **Sign out** once signed in (see **Log in and Sign up** below). Visitors can browse all public job data and see the skill-gap analysis of a read-only demo profile; personal analysis and editing need an account. `ja_current_user` is filled only by `jobavenir_auth.py` after a password check.

### Visual design and usability changes (late November 2026)

- **JobAvenir branding:** Navy `#2B2E47` and lavender `#8A79FC` logo, matching app icon and light background. Keep image files in `assets/JobAvenir_Logo.png` and `assets/JobAvenir_Icon.png`.
- **Fixed top navigation:** Dashboard button at the left, Log in and Sign up buttons on the right; sidebar header/logo remains visible while sidebar links and job filters scroll. Responsive adjustments keep the Dashboard control visible when the sidebar is collapsed. CSS for the custom header and sidebar appears in `streamlit_app.py`.
- **Sidebar:** Workspace navigation; **Job area** (Tech / Non-Tech / All) and **Job role** (empty means every role in the area); seniority; **Skills**, where several skills can be typed with commas (for example `Python, SQL, R`) and a posting is shown when its title, description or extracted skills mention any of them (one- and two-letter names such as R must appear in capitals as a separate word); job/company search; a **Reset filters** button; and the automatic-update status line. There is no geographic filter: every search uses `geo=usa`, so every posting is open to U.S. applicants, and Jobicy lists countries only, not U.S. states. The **Deploy** button is hidden with `toolbarMode = "viewer"` in `.streamlit/config.toml`. The title reads **EXPLORE THE JOBS**. The welcome text is center-aligned; the old selectable demo-profile dropdown and the account-setup warning were removed.
- **Dashboard banner:** **Explore the U.S. tech job market** with the message: “Your next opportunity starts here. Explore jobs, discover the skills employers value, and take a confident step toward the career you want.” Top spacing was adjusted so this section does not overlap the fixed navigation bar.
- **Latest job postings:** Three responsive, equal-height cards with a very light lavender gradient, rounded corners, reduced empty space, hover lift/shadow effect, job/company/eligibility/salary details, and original **View / Apply ↗** links. The caption is **The most recently published jobs**. These are stored postings; a link does not guarantee the vacancy is still active.
- **Charts and tables:** Paired overview and skill charts have been aligned for a cleaner layout. The job recommendations table uses Streamlit's link/progress columns. Table headers use a lavender background; dark header text may require a newer Streamlit version (see below).
- **Simplification:** Removed extra dashboard side cards, several explanatory callouts and footer text, the dedicated O*NET Career Explorer page, the in-page Sign In / Register page, and the **separate** “Download filtered jobs as CSV” button. O*NET data and views are **still used** by Profile Analysis; the removal was only of the standalone page.
- **Current headings:** **Explore latest jobs**, **MOST IN-DEMAND SKILLS**, and **Job postings by company**; descriptive captions were shortened or removed where requested.

### Companies page — live company search + calendar-based counts

The Companies page is an interactive **saved-postings-by-company** explorer:

1. With no company search, KPI cards report the count of saved postings published during the **current calendar year** and **current calendar month**.
2. When a company name is searched (for example, *Welo Global*), the company ranking/table and **both KPI cards** use the matched company's data. Multiple matches are combined.
3. Year and month labels are derived from **MySQL's `CURDATE()`**, so January automatically rolls over from December and the year advances without editing the code.
4. The counts use `job_postings.published_at` date ranges, not a manually typed number, not the import date, and not the number of currently active online vacancies. New API pulls must still be cleaned and loaded into MySQL before they appear in the dashboard.

A screenshot from the November 2026 local dataset showed **845** saved postings overall and **591** published during November 2026. These are historical observations of that local snapshot, **not** an assertion about all current U.S. vacancies; the app recomputes them when the database changes.

### Log in and Sign up (December 6, 2026)

Visitors can still browse every page without an account. The **Sign up** and **Log in** buttons in the top bar now open working pages, written in `jobavenir_auth.py`. `streamlit_app.py` only calls that module at the login hooks that were already in place.

- **Sign up** asks for a name, an email, a password typed twice and an optional target occupation (searchable O*NET list). It inserts one row into `app_users` with `is_demo = 0`, signs the new user in and opens **My Profile** so they can add skills.
- **Log in** checks the email and password against `app_users`. It opens **Profile Analysis** when the account has a target occupation, otherwise **My Profile**, and records the time in `last_login_at`.
- **Passwords are never stored.** `app_users.password_hash` holds a salted PBKDF2-SHA256 hash (600,000 rounds, Python standard library, so `requirements.txt` is unchanged). Example of a stored value: `pbkdf2_sha256$600000$<salt>$<hash>`, 90 characters.
- **Checks:** name 2 to 100 characters; a valid email, stored in lower case so `Name@Example.com` and `name@example.com` are one account; password at least 8 characters with a letter and a number; both passwords must match. A used email (including a demo email) is refused by the app and by the UNIQUE key on `app_users.email`.
- **Wrong passwords:** the message is the same for an unknown email and a wrong password. After 5 wrong passwords in one browser session the page asks the visitor to wait 60 seconds.
- **Demo profiles** (`is_demo = 1`) have no password hash and cannot log in.
- **Session:** the log in lasts while the browser tab stays open. Reloading the page signs the user out, because Streamlit keeps `session_state` only for the open page.

**Database change.** `app_users` has two new columns, `password_hash VARCHAR(255) NULL` and `last_login_at TIMESTAMP NULL`. File 1 creates them, and for a `jobavenir_db` built before 6 Dec 2026 Part C of File 1 adds them: re-run File 1 in Workbench. It adds only the missing columns, changes no data and is safe to run again. If you skip it, the app adds the two columns to the existing `app_users` table itself when it starts (same statements, a permanent change, done once). Only if your MySQL user is not allowed to alter tables does the Log in page ask you to run File 1.

**Quick test:** sign up with a test email, sign out, log in again with a wrong password (refused) and the right one (opens Profile Analysis), then try to sign up again with the same email (refused). To remove a test account afterwards, run `DELETE FROM app_users WHERE email = 'your.test.account@example.com' AND is_demo = 0;` in Workbench; its skills and hidden skills are removed with it (ON DELETE CASCADE).

### Automatic job updates (December 6, 2026)

While the app is running, `jobavenir_updater.py` collects new Jobicy postings every 4 hours in a background thread and loads them into MySQL. There is no refresh button: the pages read MySQL again within five minutes, and straight after each update.

- Each update does the notebook and File 2 work in one pass: the same 17 searches as `02_Jobicy_Data_Collection.ipynb` (every response saved unchanged in `data/jobicy/raw/<UTC time>/`), the same cleaning and 10-keyword skill dictionary, and the SQL of File 2 Steps 2e and 6 to 9 run on temporary tables. The `stg_*` tables and the cleaned CSV files are not changed. Re-loading the two saved pulls through the updater leaves `job_postings`, `job_skills`, `companies` and `skills` exactly as File 2 built them.
- A posting seen again keeps its first-seen date (`collected_at`) and gets a new `last_seen_at`. Nothing is deleted.
- Jobicy's limit of one pull per hour holds for the app and the notebook together, because both look at the newest folder in `data/jobicy/raw/`. If Jobicy does not answer, the app tries again an hour later.
- When the last pull is older than 4 hours, the first update starts about 30 seconds after the app opens. The sidebar shows when jobs were last updated and when the next update is due. The terminal prints one line per update, for example `794 postings in the pull, 6 new, 18 new skill links, 851 in total`.
- Settings at the top of `jobavenir_updater.py`: `UPDATE_EVERY_HOURS = 4`, and `AUTO_UPDATE = 0` to switch it off (for example when working offline).
- Updates happen only while the app is running. Commit the new `data/jobicy/raw/` folders with your other changes; re-running notebook 02 rebuilds the cleaned CSVs from every pull, the app's included.

### Job roles (December 6, 2026)

`role_category` now holds one of **25 job roles** in two groups, instead of five tech roles plus `Other Tech` and `Non-Tech`. The rules are in `jobavenir_roles.py`, the one place they live:

| Group | Roles (postings on 6 Dec 2026, 1,316 in total) |
|---|---|
| **Tech** (516) | Software Engineer 159, Product Management 57, DevOps, Cloud & SRE 50, Solutions & Sales Engineering 49, Cybersecurity 37, AI Training & Data Annotation 37, Data Analyst 31, AI Engineer 30, UX/UI & Design 20, Data Scientist 19, IT & Network Support 12, Data Engineer 10, QA & Testing 5 |
| **Non-Tech** (800) | Sales & Business Development 296, Marketing & Growth 113, Finance & Accounting 58, Legal & Compliance 56, Healthcare & Medical 55, Customer Success & Support 54, Operations & Strategy 51, HR & Recruiting 41, Project & Program Management 31, Content & Writing 17, Education & Training 17, Admin & Assistance 11 |

- **How a role is chosen:** keyword rules on the job title are tried in order and the first match wins (1,094 postings), for example `data scien` gives Data Scientist and `account executive` gives Sales & Business Development. Job-function words are checked before domain words, so "Software Engineer, Internal Audit" is a Software Engineer and "Director, Patient Marketing" is Marketing. A title that no rule matches takes its role from Jobicy's industry (222 postings), for example a "Partner Enablement Manager" filed under Sales. `Other Tech` and `Other` remain only as last resorts and are empty today.
- **The five original roles keep their names** (AI Engineer, Data Scientist, Data Engineer, Data Analyst, Software Engineer), so queries that use them still work. Their counts changed because the rules now also catch titles such as "Machine Learning Engineer" or "BI Analyst" (on the same 1,316 postings, old rules to new: Software Engineer 93 to 159, Data Analyst 7 to 31, AI Engineer 13 to 30, Data Scientist 17 to 19, Data Engineer 11 to 10).
- **Where the rules apply:** File 2 Step 7 (fresh builds), `jobavenir_updater.py` (new pulls), and the app itself, which re-applies the rules to every posting once each time it starts, so older rows follow the current rules. Re-running File 2 does the same from Workbench. All three give identical results; this was checked posting by posting on all 1,316 postings.
- **Changing a rule:** edit `ROLE_RULES` or `INDUSTRY_FALLBACK` in `jobavenir_roles.py`, run `python jobavenir_roles.py`, and paste the printed CASE into File 2 Step 7. The app picks up the change on its next start.
- Numbers in the Milestone 2 report and File 3 that use `Non-Tech` or `Other Tech` describe the old grouping.

### December 8 changes

- **Sign out no longer overlaps the target occupation** under the name in the sidebar. Streamlit pulls the element after a markdown block up by 1rem; the profile card now has matching bottom padding.
- **Reset filters** (sidebar, under the filters) puts Job area back to Tech and clears Job role, Seniority, Skills, Title or company and the Companies page search. It is greyed out while nothing is filtered.
- **Readable buttons on every page.** A page-wide rule that colours paragraph text grey also reached button labels, because Streamlit wraps each label in a `<p>`; "Add to my profile" and "Save my answers" showed grey on purple (contrast 2.8:1). Filled buttons now have white text on the darker brand purple `#6658BD` (5.7:1, including Dashboard and My profile in the top bar), and outlined buttons have navy text. Every button on every page was measured at 5.7:1 or better (4.5:1 is the usual minimum).
- **Dashboard charts:** Top industries and Top 5 hiring companies stay; New postings over time and the company card were removed. After trying four styles (`"gradient bars"`, `"bars"`, `"lollipop"`, `"meter list"`), the team chose a **meter list** for Top industries (name, thin bar, count and share on each row) and a **lollipop** chart for Top 5 hiring companies. The choice is in `DASHBOARD_CHART_STYLE` at the top of `streamlit_app.py`; setting `DASHBOARD_TRY_STYLES = True` brings back a small switch above each chart for trying the others.
- **Navy frame.** Flat page tints (warm stone, lavender mist, cool grey, pale mint, plain white) were tried and rejected. The sidebar now uses the logo's own navy `#2B2E47`, with the logo on a white plate, light text, and the open page on a lavender bar instead of a radio circle; the page behind the cards is a cool off-white `#F2F2F8` instead of the beige `#F4F3ED`. Inputs stay white. All sidebar text is at least 5.8:1 contrast. Two settings near the top of `streamlit_app.py` control it: `FRAME = "navy"` (or `"light"` for the all-white sidebar of the first version) and `PAGE_BACKGROUND`. The CSS is in `NAVY_FRAME_CSS`.
- **Missing skills: I have it / Not for me.** On Profile Analysis, each skill in the What to learn next tables has two tick boxes. **I have it** adds the skill to `user_skills` at the level chosen under the tables (Beginner, Comfortable, Strong or Expert, the same words as the Workplace skills questions). **Not for me** stores the skill in the new table `user_hidden_skills`, which removes it from the gap tables and the missing-skills chart; the checklist shows it as "Not for me (hidden)", and the **Skills you marked as not for me** box shows it again. Target-skill coverage still counts hidden skills (it stays a share of what O*NET lists); **Skills to develop** leaves them out. A **Show all missing skills** switch lists every missing skill instead of the top 8 of each type. The old "Already have some of these?" form was replaced by the tick boxes.
- **New table `user_hidden_skills`** (`user_id`, `skill_id`, `hidden_at`; both keys cascade on delete). File 1 creates it, also when re-run on an existing database, and the app creates it on its first start if it is missing.

### December 11 changes

- **Fewer files.** The code of `jobavenir_dashboard_extras.py`, `jobavenir_workplace_skills.py` and `jobavenir_missing_skills.py` now lives in `streamlit_app.py`, each in a labelled section: **DASHBOARD: RANKED CHARTS** (with the two charts drawn in the Dashboard section next to the other charts), **MY PROFILE: WORKPLACE SKILLS QUESTIONS**, and **PROFILE ANALYSIS: "I HAVE IT" AND "NOT FOR ME" TICK BOXES**. `jobavenir_auth.py`, `jobavenir_updater.py` and `jobavenir_roles.py` stay separate: the updater runs in the background and both it and SQL File 2 use the role rules.
- **Fewer SQL files.** File 4 (log-in columns) became Part C of File 1, and File 6 (`user_hidden_skills`) was already table 12 of File 1. File 5 (re-apply job roles) is covered by File 2, Step 7, whose checks in Step 11 already count postings per role. The three files were moved to `_to_delete/`.
- **Tested:** File 1 on an empty server (19 tables), run a second time (no changes), and on an older database missing the log-in columns and `user_hidden_skills` (both restored, existing users kept); Files 1 and 2 on the full database (row counts unchanged, all 1,316 postings in one of the 25 roles); every app page as a visitor and signed in, with no errors; a Workplace skills answer, both tick boxes, Show again and Remove selected skill, each checked in MySQL.

### Start the app with a double-click (macOS)

`Start JobAvenir.command` in the project folder starts the app without typing a command. Double-click it in Finder: a Terminal window opens, runs `python -m streamlit run streamlit_app.py` with the AAG conda environment (or `python3` if that is missing), and the app opens in the browser. If MySQL is not answering on the port in `.streamlit/secrets.toml`, the script opens MAMP first and waits up to a minute. Keep the Terminal window open while using JobAvenir; closing it stops the app. For one-click access, drag the file to the right-hand side of the Dock. The first time, macOS may ask to confirm opening it (right-click the file, choose Open).

### Local folder structure

```text
JobAvenir/
├── streamlit_app.py                # Main application, including the Dashboard charts,
│                                   # Workplace skills questions and missing-skill tick boxes
├── jobavenir_auth.py               # Log in / Sign up pages and password hashing
├── jobavenir_updater.py            # Collects new Jobicy postings every 4 hours
├── jobavenir_roles.py              # The 25 job roles and their rules
├── Start JobAvenir.command         # Double-click to start the app (macOS)
├── requirements.txt               # Notebook + frontend Python packages
├── README.md                      # This document
├── .gitignore
├── assets/
│   ├── JobAvenir_Logo.png
│   └── JobAvenir_Icon.png
├── .streamlit/
│   ├── config.toml                 # Public, non-secret theme configuration
│   ├── secrets.toml                # LOCAL ONLY — DO NOT COMMIT
│   └── secrets.toml.example        # Optional sanitized template
├── notebooks/                      # Data collection, cleaning, imports, setup
├── sql/                            # Database creation/loading/analysis
├── data/                           # Cleaned datasets and saved API pulls
└── docs/                           # ER diagram, reports and screenshots
```

### Install and run locally

**Prerequisites:** Python 3, MySQL 8+, MySQL Workbench (or compatible client), and the populated `jobavenir_db` (including `market_skill_demand` and `occupation_skills`). Open Anaconda Prompt or a terminal **in the JobAvenir project root**.

1. Install the Python dependencies into the **same environment** that starts Streamlit:

   ```bash
   python -m pip install -r requirements.txt
   python -m streamlit --version
   ```

2. Ensure `.streamlit/secrets.toml` exists **inside the JobAvenir project**. This file contains your own MySQL credentials. For example (replace placeholders locally; never commit this file):

   ```toml
   [connections.mysql]
   dialect = "mysql"
   driver = "pymysql"
   host = "127.0.0.1"
   port = 3306
   database = "jobavenir_db"
   username = "YOUR_MYSQL_USERNAME"
   password = "YOUR_MYSQL_PASSWORD"
   ```

   **MAMP users:** use `port = 8889`, `username = "root"` and MAMP's MySQL password (`root` unless you changed it; MAMP's WebStart page lists it). A wrong password shows up in the app as "one of the expected JobAvenir tables or views could not be read".

3. Keep the public theme settings in `.streamlit/config.toml`, separate from secrets. The following matches the selected light/lavender palette:

   ```toml
   [theme]
   base = "light"
   primaryColor = "#8A79FC"
   backgroundColor = "#F7F7FB"
   secondaryBackgroundColor = "#FFFFFF"
   textColor = "#2B2E47"
   font = "sans serif"
   dataframeHeaderBackgroundColor = "#EDE8FF"
   dataframeHeaderTextColor = "#2B2E47"
   ```

   **Compatibility:** `theme.dataframeHeaderTextColor` was added in **Streamlit 1.65.0**. The updated `requirements.txt` requests `streamlit>=1.65.0`. If your terminal shows `"theme.dataframeHeaderTextColor" is not a valid config option`, check the running environment with `python -m streamlit --version` and reinstall with `python -m pip install -r requirements.txt`. To stay on an older version, remove **only** that unsupported setting. The lavender header background (`#EDE8FF`) is independent of the text color setting.

4. Start your local MySQL server, then launch the app:

   ```bash
   python -m streamlit run streamlit_app.py
   ```

5. Open the local address shown in the terminal (commonly `http://localhost:8501`), check the MySQL connection, test navigation/filters, and verify original job-posting links.

**Notes:** The app keeps each MySQL read for five minutes and then reads the database again, so newly imported data appears within five minutes without any button. After an automatic job update the saved reads are cleared at once. Never paste a password into `streamlit_app.py`, upload `.streamlit/secrets.toml` into a ZIP submission, or commit credentials to GitHub. `config.toml` is safe to commit if it contains no secrets.

### Data limitations and interpretation

- Jobicy postings are a **collected snapshot of remote jobs eligible for U.S. applicants**, not comprehensive or real-time coverage of all U.S. jobs. Opening the source link is necessary to confirm whether a job is still available.
- `job_geo` represents **remote geographic eligibility** at country level (for example `USA` or `Canada, USA`), not an office city or state. Jobicy has no state field, so the dashboard shows no geographic chart; each job card still lists the countries it accepts.
- “Extracted skills” counts **distinct skill names detected in saved postings** (the original demonstration snapshot had 10), whereas the O*NET **total skills catalog** contains 8,788 items. These are different metrics. Job–skill links numbered 580 in the original loaded snapshot.
- Skill-demand percentages are the share of **stored postings in the relevant role category** mentioning a skill. They are **not** percentages of every U.S. vacancy or definitive requirements.
- Salary charts include only records with **USD/yearly** salary metadata; missing salary values are not fabricated.
- The app does not record or track submitted job applications, interview outcomes, rejections, or application status. A **View / Apply** link leads to the original listing; it does not submit the application through JobAvenir.
- Log in and Sign up are built for a local course project: passwords are hashed, but there is no email verification, password reset or persistent log in across page reloads. Profile-skill overlap is an exploratory calculation, not a professional certification or algorithmically validated fit score.

### Current progress and next steps (November 30, 2026)

| Workstream | Status |
|---|---|
| O*NET + Jobicy data cleaning, relational schema, database imports and integrity checks | Completed for the Milestone 2 dataset |
| MySQL database (`jobavenir_db`): 18 tables, 2 views, sample queries/CRUD | Completed for Milestone 2 |
| Streamlit app connected locally to MySQL, with dashboard and original posting URLs | Implemented and observed locally; verify in each teammate's environment |
| Navigation/logo, lavender theme, hover job cards, charts and layout improvements | Implemented in the frontend |
| Explore Jobs, Skill Insights and company-specific current year/month KPIs | Implemented; validate counts after every new data load |
| Profile Analysis using O*NET and stored user skills | Works for signed-in accounts |
| Login/sign-up and personal account session management | Implemented 6 Dec 2026 (`jobavenir_auth.py`, File 1 Part C); tested locally |
| End-to-end tests, security review and public deployment | **Not yet verified / next phase** |
| Final report, screenshots, README, dependencies and AI-use disclosure | Documentation updated; final submission checks still required |

**Before final submission:** Run the full app locally, verify job/company counts and dates against MySQL queries, verify company-search updates both KPI cards, test sidebar collapse and responsive layout, confirm job links, merge teammate authentication code only after testing, make sure GitHub contains runnable code/data/instructions, and exclude every password or secret file from the repository and any ZIP. Include the project’s limitations and AI acknowledgement in the submitted documentation even though some explanatory callouts were removed from the dashboard UI.

## Cloud deployment note

A MySQL server running at `127.0.0.1` or on a team laptop cannot be accessed directly by a public Streamlit Cloud app. A public deployment requires an appropriately configured hosted or reachable MySQL database and separate secure cloud credentials. Do not expose a local database port or commit secrets to make a deployment work. No public deployment is claimed in this README.

## References and attribution

- [O*NET Database downloads](https://www.onetcenter.org/database.html) — U.S. Department of Labor, Employment and Training Administration; O*NET 31.0, CC BY 4.0, modified by the project team for data cleaning and relational use.
- [O*NET licensing and attribution](https://www.onetcenter.org/license_db.html)
- [Jobicy API](https://jobicy.com/jobs-rss-feed) — source of sampled remote job postings; preserve attribution and original links when displaying listings.
- [MySQL Workbench documentation](https://dev.mysql.com/doc/workbench/en/)

## AI Use Acknowledgement

The JobAvenir team used **AI** as an assistance tool during project development. AI support included brainstorming the data model and workflow, explaining and troubleshooting Python/Pandas and MySQL Workbench errors, suggesting example SQL queries and CRUD demonstrations, and helping draft or revise the GitHub README, milestone report, and project workflow documentation.

AI-generated suggestions were reviewed and adapted to the project's actual O*NET and Jobicy datasets and MySQL schema. The team carried out the data preparation, database creation and loading, SQL execution, testing, and interpretation of query results. We verified relevant outputs using MySQL Workbench results, record counts, and screenshots. **The team is responsible for the final database design, code, results, and submitted documentation.**
