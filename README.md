# ConfScan — Academic Conference & Journal Scanner

**ConfScan** is a local [Streamlit](https://streamlit.io) dashboard that helps
researchers, PhD students, and undergraduates **discover and track academic
venues** — both **conferences and journals** — from multiple public sources, in
one place. It scans, normalizes, enriches, and ranks venues so you can spend
less time hunting for where to submit and more time writing.

Everything runs locally on `http://localhost:8501`; your tracking data lives in
a local SQLite file. The UI ships fully translated in three languages:
🇻🇳 Tiếng Việt · 🇬🇧 English · 🇨🇳 中文.

> **Screenshots** — _(add `docs/overview.png`, `docs/table.png`,
> `docs/journal-detail.png` here once captured)._

---

## Features

- **Unified conferences & journals behind one filter.** A single entity toggle
  (🎓 Conferences / 📚 Journals) swaps the whole dashboard — facets, table,
  charts, and basket — between the two venue types.
- **Multi-source scanning** via a plugin registry (easy to extend):
  - `ccfddl` — [ccfddl/ccf-deadlines](https://github.com/ccfddl/ccf-deadlines):
    top CS conferences with built-in CCF + CORE ranks and accurate deadlines.
  - `wikicfp` — [WikiCFP](http://www.wikicfp.com): cross-discipline Calls for
    Papers, scanned by topic.
  - `conferenceindex` — [conferenceindex.org](https://conferenceindex.org):
    cross-discipline series (where predatory detection matters most).
  - `university` — discovery through a search-engine fallback chain for
    venues not listed in any index, plus **manual add from a URL** for small
    workshops / Google Sites pages.
- **Enrichment pipeline** that fills in the details automatically:
  - **CORE / CCF tier** classification for conferences (A\* → A → B → C → unranked).
  - **Scimago SJR quartile** (Q1–Q4), SJR score, and H-index for journals.
  - **APC / open-access** lookup via **DOAJ** and **OpenAlex**
    (article-processing charge, OA status, works & citation counts).
  - **DBLP** publication statistics for conferences (papers / editions / since).
  - **Deep-scrape** of conference websites for submission deadlines, fees, and
    registration links (best-effort, on demand).
- **Ranking & scoring.** Conferences sort by tier and region, or by a
  recommendation score with two modes — `top` (venue prestige first, for
  researchers) and `easy` (low/free fees + student support, for students).
  Journals rank by quartile and SJR.
- **Predatory warnings.** Heuristic flags (`high` / `caution`) cross-checked
  against known predatory organizers — important for early-career researchers.
- **Tracking basket.** Star any venue to keep it permanently; untracked entries
  are pruned by later scans so the database stays fresh.
- **Personalization profile + "For you" recommendations.** Set your field,
  role, ambition, and travel preference once; the dashboard surfaces a personal
  Top list and a personalized sort. Field matching measurably lifts relevance
  (~3.4× in our evaluation harness).
- **Publication pathway.** From a conference, see related journals to send an
  extended version to; from a journal, see related conferences in the same
  field — linking the two venue types.
- **Faceted filters.** Region, country, tier, SJR quartile, registration fee
  bucket, APC bucket, open-access, source, year, deadline window, and free-text
  search — every option shows a live count.
- **Flat, clean UI** with light and dark themes (toggle via Streamlit's menu).
- **Export** to CSV, Excel, a self-contained interactive **HTML dashboard**
  (Tabulator + Plotly, no Python needed), and an **`.ics` calendar** of your
  tracked deadlines.
- **Concurrent scanning** across sources, with real-time logs in the dashboard.
- **Quality safety net** — ~200 unit tests plus UX and user-persona evaluation
  harnesses guarding against regressions.

---

## Quick start (no Python knowledge required)

**Double-click [`Start-ConfScan.bat`](Start-ConfScan.bat).** On first run it
installs the dependencies (1–2 minutes), then opens the dashboard in your
browser automatically. Keep the black console window open while you use the app
(closing it stops the server). You only need Python installed on the machine
([python.org/downloads](https://www.python.org/downloads/) — tick *Add to PATH*).

---

## Manual installation (for developers)

Windows with Python 3.9, invoked via the `py` launcher (the code is 3.9-compatible):

```powershell
py -m pip install -r requirements.txt
```

### Optional: rendering JavaScript-heavy pages

Some conference sites (Google Sites, Wix, …) render entirely via JavaScript, so
their raw HTML is nearly empty. Install Playwright (optional, downloads
Chromium ~150–280 MB) and ConfScan will render those pages when needed:

```powershell
py -m pip install playwright
py -m playwright install chromium
```

Skipping it is fine — everything else works as usual; JS-rendered pages just
need manual entry. Deep-scrape uses Playwright automatically only when a page is
too text-poor *and* Playwright is installed.

---

## Usage

### Web dashboard (Streamlit)

```powershell
py -m streamlit run app.py
# or
py -m confscan web
```

Open `http://localhost:8501`. Four tabs: **Overview** (KPIs, deadline timeline,
Tier × Region matrix, "For you"), **Table** (full list with a detail panel on
row select), **Scan / Add** (scan sources or add a venue from a URL), and
**Profile** (personalization + privacy). Switch languages and entity type from
the sidebar.

### Command line

```powershell
# Scan conferences (default sources: ccfddl + wikicfp on "computer science")
py -m confscan scan

# Scan a specific WikiCFP topic, 5 pages, with CORE portal + fee extraction
py -m confscan scan --sources wikicfp --topic "machine learning" --pages 5 --core-portal --fees

# Scan journals from Scimago (+ DOAJ APC enrichment)
py -m confscan scan-journals --categories "computer science" --doaj-limit 200

# Enrich journals with OpenAlex (APC / OA / works / citations)
py -m confscan enrich-journals-openalex --limit 400

# Enrich conferences with DBLP publication statistics
py -m confscan enrich-dblp --limit 200

# Re-scan only the venues you track (keep tracked entries up to date)
py -m confscan refresh-tracked

# List conferences with filters
py -m confscan list --region Europe Asia --tier A* A --days-left 60 --topic security

# Export to Excel / CSV / standalone HTML dashboard
py -m confscan export --region Europe Asia --tier A* A -o conferences.xlsx
py -m confscan export -o conferences.csv
py -m confscan export --region Europe Asia -o dashboard.html
```

`dashboard.html` is a **single file** you can open in any browser without
Python: search, filter, sort by recommendation, a Plotly timeline, detail
modals, CSV export, and VI/EN/中文 switching — ready to share with colleagues.

---

## Architecture

| Module | Responsibility |
|---|---|
| `confscan/scrapers/` | Source plugins via a `@register` registry: `ccfddl`, `wikicfp`, `conferenceindex`, `university` (+ manual / search-engine fallback). |
| `confscan/enrich/` | CORE/CCF tier, predatory heuristics, fee extraction, deep-scrape of conference sites. |
| `confscan/journal_sources.py`, `journals.py`, `dblp.py` | Journal scanning (Scimago/DOAJ/OpenAlex), the `Journal` model + filters, and DBLP stats. |
| `confscan/query.py` | Filtering, sorting, and scoring (recommend `top`/`easy`, journal & personalized scores, fee buckets, topic synonyms, pathway). |
| `confscan/service.py` | Shared `run_scan` / `enrich_one` / `find_conference` used by both CLI and UI. |
| `app.py` | The 4-tab Streamlit dashboard. |
| `confscan/i18n.py` | All UI strings in vi/en/zh. |
| `confscan/html_export.py` | Standalone HTML dashboard (Tabulator + Plotly via CDN). |
| `confscan/ics_export.py` | `.ics` calendar export of tracked deadlines. |
| `confscan/db.py` | SQLite store (`data/confscan.db`) with auto-migration and the tracked/prune lifecycle. |
| `confscan/profile.py` | Personalization profile and personal-match scoring. |

---

## Tech

Python 3.9 · Streamlit · pandas · Plotly · BeautifulSoup · SQLite · optional
Playwright · pytest. Sources fetched concurrently; UI translated in three
languages.

---

## Data sources & credits

ConfScan aggregates **publicly available** data from:

- [ccfddl/ccf-deadlines](https://github.com/ccfddl/ccf-deadlines) — CS conference deadlines & ranks
- [WikiCFP](http://www.wikicfp.com) — Calls for Papers
- [conferenceindex.org](https://conferenceindex.org) — conference index
- [Scimago Journal Rank](https://www.scimagojr.com) — SJR scores & quartiles
- [DOAJ](https://doaj.org) — open-access journal directory & APC data
- [OpenAlex](https://openalex.org) — works, citations, APC, OA status
- [DBLP](https://dblp.org) — computer-science publication statistics

All trademarks and data belong to their respective owners. Extracted fields are
**best-effort** and should be verified against the official venue source.

---

## Notes & disclaimer

- ⚠️ Predatory warnings are **heuristics only** — always double-check at
  [thinkchecksubmit.org](https://thinkchecksubmit.org) before submitting.
- Registration fees and journal APCs are **auto-extracted, best-effort** values
  and may be incomplete or outdated.
- Conference "registration open" dates are rarely machine-readable; submission
  deadlines are used as the primary timeline anchor.
- All data is cached locally in `data/confscan.db` (SQLite) — nothing is sent
  anywhere, so your tracking and profile stay private. Re-scan any time;
  non-empty fields are merged so existing information is not lost.

---

## Extending with a new source (plugin)

Create `confscan/scrapers/<your_source>.py`:

```python
from .base import BaseScraper, register
from ..models import Conference

@register
class MyScraper(BaseScraper):
    name = "my_source"

    def scrape(self, **kwargs):
        return [Conference(source=self.name, acronym="...", ...)]
```

Import it in `confscan/scrapers/__init__.py`. The CLI then accepts
`--sources my_source` automatically.
