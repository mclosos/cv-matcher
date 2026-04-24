# CV Matcher

Automated job matching tool — parses your CV and ranks job listings by relevance.

## Setup

```bash
cd cv-matcher
pip install -r requirements.txt
python run.py
```

Open **http://localhost:5000**

---

## How it works

### 1. Parse CV
Upload a PDF resume. The parser extracts:
- Name & contact
- Summary
- Tech skills (categorized)
- Experience (jobs with dates + bullets)
- Education
- **Buzzwords** — all tech terms used for matching

### 2. Enter URL + Match
Paste a jobs listing page URL and click **MATCH!**

**Supported sites:**
| Site | URL example |
|---|---|
| Amazon Jobs | `https://www.amazon.jobs/content/de/locations/germany/berlin` |
| LinkedIn Jobs | `https://www.linkedin.com/jobs/search/?location=Berlin` |
| hh.ru | `https://hh.ru/vacancies/qa-engineer?area=1` |

### 3. Results
Top 5 jobs ranked by a weighted score:
- **40%** — Title similarity (fuzzy match + role keyword bonus)
- **45%** — Keyword overlap (CV buzzwords found in job description)
- **15%** — Seniority alignment (senior/lead/junior)

---

## Adding a new scraper

1. Create `scrapers/your_site.py` with a class that has `fetch_jobs(url) -> list[dict]`
2. Each job dict: `{title, url, company, location, description}`
3. Register in `scrapers/registry.py`

```python
# scrapers/registry.py
from scrapers.your_site import YourSiteScraper

SCRAPERS = [
    ...
    ("yoursite.com", YourSiteScraper),
]
```

---

## Project structure

```
cv-matcher/
├── run.py                  # Entry point
├── requirements.txt
├── backend/
│   ├── app.py              # Flask API
│   ├── cv_parser.py        # PDF parsing
│   └── matcher.py          # Scoring/ranking
├── scrapers/
│   ├── registry.py         # Domain → scraper mapping
│   ├── amazon_jobs.py
│   ├── linkedin.py
│   └── hh_ru.py
└── frontend/
    ├── templates/
    │   └── index.html
    └── static/
        ├── css/style.css
        └── js/main.js
```
