# CV Matcher

Automated job-matching tool — parses your CV and ranks job listings by relevance.
Up to **10 independent scheduled searches**, each with its own URLs, CV, cron
expression, location filter and optional Telegram notifications.

## Setup

```bash
cd cv-matcher
pip install -r requirements.txt
python run.py
```

Open **http://localhost:8080**

---

## Features

### 1. CV parsing
Upload a PDF resume. The parser extracts: name & contact, summary, tech skills
(categorised), experience with dates, education, and a **buzzword set** used
for matching.

### 2. Job scraping & matching
Paste a job-board URL and click **MATCH** — the top 5 jobs are ranked by a
weighted score (title similarity, keyword overlap, seniority alignment).

#### Supported sites

| Site                       | Example URL                                                              |
| -------------------------- | ------------------------------------------------------------------------ |
| Amazon Jobs                | `https://www.amazon.jobs/de/search?base_query=SDET`                      |
| Apple Jobs                 | `https://jobs.apple.com/en-us/search?location=germany-DEU`               |
| Welcome to the Jungle      | `https://app.welcometothejungle.com/jobs/search?query=SDET+Berlin`       |
| **Greenhouse** (any board) | `https://job-boards.eu.greenhouse.io/moia`                               |

The Greenhouse scraper covers **any company** that hosts on Greenhouse —
boards.greenhouse.io, job-boards.greenhouse.io, job-boards.eu.greenhouse.io,
and legacy `{company}.greenhouse.io` subdomains. Both board listings and
single-job URLs are supported.

### 3. Location filter & regions
Every scheduled task can declare a location filter — a list of country names,
ISO codes (alpha-2 / alpha-3) or **predefined regions**:

| Region key     | Includes                                                                 |
| -------------- | ------------------------------------------------------------------------ |
| `dach`         | DE, AT, CH                                                               |
| `benelux`      | BE, NL, LU                                                               |
| `nordics`      | SE, NO, DK, FI, IS                                                       |
| `baltics`      | EE, LV, LT                                                               |
| `iberia`       | ES, PT                                                                   |
| `uk_ireland`   | GB, IE                                                                   |
| `eu`           | All 27 EU member states                                                  |
| `eea`          | EU + IS, NO                                                              |
| `europe`       | All European countries                                                   |
| `emea`         | Europe + Middle East + Africa                                            |
| `mena`         | Middle East + North Africa                                               |
| `north_america`| US, CA, MX                                                               |
| `latam`        | Latin America                                                            |
| `apac`         | Asia-Pacific                                                             |
| `anz`          | AU, NZ                                                                   |

Special tokens: `remote` (accept remote postings) · `any`/`*` (accept jobs we
can't geo-parse).

The filter is applied **inside the scraper** — Greenhouse uses it natively,
others are wrapped transparently so post-fetch filtering happens automatically
(no per-scraper changes needed).

Endpoints exposed for autocomplete UI:

- `GET /scheduler/locations/search?q=DA` — fuzzy search regions + countries
- `GET /scheduler/locations/regions` — full region catalogue
- `GET /scheduler/locations/countries` — full country catalogue

### 4. Scheduled searches
Up to 10 tasks, each running on its own cron schedule, with per-task:

- CV PDF
- list of URLs
- location filter
- cron (hour, minute, weekday expression)
- Telegram bot/chat config (optional)

REST API:

| Method  | Path                                | Purpose                       |
| ------- | ----------------------------------- | ----------------------------- |
| `GET`   | `/scheduler/tasks`                  | list all tasks + count/limit  |
| `POST`  | `/scheduler/tasks`                  | create (multipart, with PDF)  |
| `GET`   | `/scheduler/tasks/<id>`             | single task                   |
| `PUT`   | `/scheduler/tasks/<id>`             | update (multipart or JSON)    |
| `DELETE`| `/scheduler/tasks/<id>`             | delete                        |
| `POST`  | `/scheduler/tasks/<id>/run-now`     | fire immediately (background) |
| `GET`   | `/scheduler/tasks/<id>/results`     | last run results              |

The UI at `/scheduler/` shows all schedules in a grid and offers a
create/edit wizard.

### 5. Telegram notifications
Optional per-task. After each successful run the top matches are sent to the
configured chat with title, company, location, score and a link.

---

## Adding a new scraper

1. Create `scrapers/your_site.py` with a class that exposes
   `fetch_jobs(url, **kwargs) -> list[dict]`.
2. Each job dict must have: `{title, url, company, location, description}`.
3. Register the URL pattern in `scrapers/registry.py`:

```python
from scrapers.your_site import YourSiteScraper

SCRAPERS.append(("yoursite.com", YourSiteScraper, "Your Site", "yoursite"))
SUPPORTED_SITES.append({"pattern": "yoursite.com", "name": "Your Site",
                        "icon": "yoursite",
                        "example_url": "https://yoursite.com/jobs"})
```

If your scraper natively supports a `location_filter` kwarg (recommended for
APIs that allow server-side filtering), the registry's wrapper will forward
it. Otherwise the wrapper applies post-fetch filtering for free.

---

## Tests & CI

```bash
pytest tests/ -v
```

CI runs on every push and pull request via GitHub Actions
(`.github/workflows/tests.yml`) on Python 3.11 and 3.12.

Test suites:

- `tests/test_regions.py` — country/region taxonomy & lookup
- `tests/test_filter.py` — location filter logic
- `tests/test_greenhouse.py` — Greenhouse scraper (mocked HTTP)
- `tests/test_registry.py` — registry + transparent filter wrapper
- `tests/test_scheduler_models.py` — multi-task SQLite storage + MAX_TASKS
- existing: `test_core.py`, `test_normalizer.py`, `test_keywords.py`

---

## Project structure

```
cv-matcher/
├── run.py                       # entry point
├── requirements.txt
├── .github/workflows/tests.yml  # CI
│
├── backend/
│   ├── app.py                   # Flask, blueprints
│   ├── cv_parser.py             # PDF → structured data
│   └── matcher.py               # scoring / ranking
│
├── scrapers/
│   ├── registry.py              # URL → scraper, with filter wrapper
│   ├── regions.py               # countries + region taxonomy
│   ├── _filter.py               # shared location filter
│   ├── greenhouse.py            # Greenhouse (any board)
│   ├── amazon_jobs.py
│   ├── apple_jobs.py
│   └── wttj.py
│
├── scheduler/
│   ├── api.py                   # /scheduler/* REST API
│   ├── models.py                # SQLite, ScheduledTask, MAX_TASKS=10
│   ├── runner.py                # APScheduler bridge, one job per task
│   └── telegram.py              # Telegram notifications
│
└── frontend/
    ├── templates/scheduled.html
    └── static/{css,js}/scheduled.{css,js}
```
