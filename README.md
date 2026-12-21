# RTI – Requirement Traceability Intelligence

> **Understand the request. Trace every requirement. Confirm before you build.**

**[Open the live demo](https://rti-team-arrow.onrender.com/)** · **[Read the project proposal (PDF)](docs/Requirement_Traceability_Intelligence.pdf)**

[![RTI landing page with options to open the workspace or try a sample brief](docs/rti-landing.png)](https://rti-team-arrow.onrender.com/)

Built by **Team Arrow** for **CodeWarriors India 2026 – Round 2** (formerly prototyped under the working name *BriefReady*).

RTI (Requirement Traceability Intelligence) is an AI-powered web application that converts vague, informal, and incomplete customer project requests into clear, structured, editable, traceable, and reviewable project requirements.

Includes a dark landing page (`/`) with a mountain panorama and interactive requirement examples, leading directly into the no-login workspace (`/workspace`). Visitors can also explore a ready-made sample brief offline (`POST /analyse/sample`) with zero Gemini API calls.

---

## Try it locally

On Windows, run **start.bat** and open the local address displayed in the terminal. Use **Create manually without AI** to start with a blank register or **Open sample brief** to explore the review workflow. A Gemini key is only needed for live analysis.

In **Brief**, expand the traceability matrix to see linked questions, evidence, deliverables and decisions. Compare changes in **Version history**. Editing approved scope requires fresh approval. Rejected items stay in history and are excluded from exported scope.

## 1. Project Overview

Freelancers and small software teams routinely receive project scopes via WhatsApp messages, emails, and informal calls. RTI accepts the pasted original wording, analyses it through Google’s Gemini API using structured JSON output, and separates facts from gaps—preserving exact verbatim source quotations for every confirmed or unclear item.

**Core principle:** *AI suggests. Humans review and approve.*

---

## 2. Problem Statement

Informal customer requests frequently contain ambiguous terms (e.g., *“delivery tracking”*, *“modern design”*, *“public website”*) and omit essential decisions (payment gateway, admin panel, user roles, deadlines, content ownership).

Without requirement-level traceability:
- Different team members interpret the same sentence differently.
- Silent assumptions turn into scope creep and missed deliverables.
- Revisions overwrite earlier context, making it hard to distinguish agreed scope from new requests.

**How might we help freelancers and small teams convert informal project requests into clear, evidence-backed requirements and maintain a transparent record of clarifications, changes, and approvals?**

---

## 3. Target Users

1. **Freelancers** working directly with clients.
2. **Small software development teams** sharing a common requirement register.
3. **Project managers / coordinators** tracking unresolved questions and approvals.
4. **Web and application development agencies** preparing project handoff briefs.
5. **Service providers** scoping client requests before estimation or development.

---

## 4. Solution Explanation

Unlike a generic AI summariser that returns one flat block of text, RTI enforces **requirement-level traceability**:

- Every extracted requirement gets a unique ID (`REQ-001`, `REQ-002`, …).
- Items are strictly classified as **Confirmed** (Green), **Unclear** (Amber), or **Missing** (Red).
- Quoted source phrases are verified **verbatim** against the original customer request in the Python backend. Fabricated or paraphrased AI quotes are never presented as verified evidence.
- **Clarification status** and **Approval status** are tracked separately (*Clarified ≠ Approved*).
- Edits preserve earlier states in SQLite version snapshots without requiring another Gemini API call.

---

## 5. How RTI Works

1. **Paste customer request** — Enter an optional project name and paste the raw message (or pick an example chip / open the ready-made sample brief).
2. **Validate & send to Gemini** — Flask validates length, enforces CSRF and rate limits, wraps untrusted text inside `<customer_request>` data fences, and calls Gemini via the official `google-genai` SDK with a Pydantic JSON schema. Transient errors retry once and configured fallback models are tried on 404/429/5xx.
3. **Traceability & quote verification** — The backend validates the JSON with Pydantic, assigns `REQ-###` IDs, verifies exact substring quotes, flags potential contradictions, and stores everything in SQLite scoped to the visitor’s anonymous `rti_owner` cookie as **Version 1**.
4. **Human review & editing** — Inspect side-by-side source highlights, edit requirement text, add/edit clarification questions, record customer responses, update deliverables, and set manual approval statuses.
5. **Save, copy & export** — Save edits into a new version snapshot (`v2`, `v3`, …), copy the full 8-section brief / questions / deliverables checklist, or download a formatted PDF brief.

---

## 6. Architecture

```text
Browser (HTML5, CSS3, Bootstrap 5.3, Vanilla JS)
        │  HTTPS + HttpOnly `rti_owner` cookie + `X-CSRFToken`
        ▼
Render Proxy → Gunicorn (`gunicorn.conf.py`, `--forwarded-allow-ips="*"`)
        │
        ▼
Flask Application (`app.py`, `ProxyFix`)
  ├── Security layer: CSRFProtect, Flask-Limiter, CSP, no-store on briefs
  ├── Per-browser privacy: random `rti_owner` token scoping all DB queries (404 on mismatch)
  ├── `services/ai_service.py`          → Google Gemini API (`google-genai` SDK, retries + fallbacks)
  ├── `services/sample_data.py`         → Offline clothing-store sample request w/ deliberate conflict
  ├── `services/requirement_service.py` → Pydantic validation, `REQ-###` IDs, exact substring check
  ├── `services/brief_service.py`       → 8-section brief, copy builders, ReportLab PDF export
  └── `database/db.py` + `schema.sql`   → SQLite (WAL mode, busy_timeout=15s, atomic transactions)
```

### Project Structure

```text
codeworriors/
├── app.py                        # Flask application factory, security, routes
├── config.py                     # Centralised env configuration & default model
├── gunicorn.conf.py              # Production Gunicorn config (forwarded_allow_ips="*")
├── requirements.txt              # Python dependencies
├── Procfile                      # Gunicorn start command for Render
├── render.yaml                   # Render blueprint configuration
├── .env.example                  # Placeholder environment variables
├── .gitignore                    # Excludes .env, .venv, SQLite files, caches
├── README.md
├── database/
│   ├── __init__.py
│   ├── schema.sql                # 5-table normalized SQLite schema (with owner_token)
│   └── db.py                     # WAL init, safe migrations, owner-scoped CRUD, snapshots
├── services/
│   ├── __init__.py
│   ├── ai_service.py             # Official google-genai wrapper w/ retries & fallbacks
│   ├── sample_data.py            # Offline realistic sample brief (contradiction included)
│   ├── requirement_service.py    # Pydantic schemas, quote check, edit validator
│   └── brief_service.py          # Brief formatter, copy builders, ReportLab PDF
├── templates/
│   ├── base.html                 # Shared shell, SEO/OG/CSRF meta, skip link, footer
│   ├── landing.html              # Pure-black landing page + FAQ accordion
│   ├── index.html                # Workspace form, sample action, staged progress
│   ├── result.html               # Sticky summary bar, conflict card, editable tabs
│   ├── history.html              # Version snapshot timeline
│   ├── saved.html                # Per-browser saved briefs cards
│   └── error.html                # Friendly 400/404/413/429/500 glass error page
├── static/
│   ├── css/
│   │   ├── theme.css             # Tokens, contrast, focus-visible, nav/footer, pills
│   │   ├── landing.css           # Hero background, step strip, FAQ accordion
│   │   └── style.css             # Workspace, sticky summary, conflict card, mobile tap targets
│   ├── images/
│   │   ├── background.jpeg       # Hero purple glass circular ring background
│   │   └── rti-logo.png          # RTI navbar & favicon emblem
│   └── js/
│       ├── effects.js            # Menu toggle, Esc focus return, spotlight, scroll reveal
│       └── script.js             # CSRF fetches, staged loading, relative time, tooltips, highlights
└── tests/
    ├── __init__.py
    ├── test_database.py
    ├── test_requirement_validation.py
    └── test_routes.py
```

---

## 7. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, Vanilla JavaScript, Bootstrap 5.3 |
| Backend | Python 3.12, Flask 3.1 |
| Security & Limiting | Flask-WTF (`CSRFProtect`), Flask-Limiter, Werkzeug `ProxyFix`, strict CSP |
| AI Provider | Google Gemini API (default configurable model: `gemini-3.5-flash-lite`) |
| AI SDK | Official `google-genai` Python SDK (Interactions API) |
| Data Validation | Pydantic v2 |
| Configuration | `python-dotenv` |
| Database | SQLite (WAL mode, `synchronous=NORMAL`, `busy_timeout=15000`, foreign keys ON) |
| PDF Generation | ReportLab |
| Production WSGI | Gunicorn |
| Testing | pytest |
| Hosting | Render |

---

## 8. Features Implemented

- Landing page (`/`) with pure-black aesthetic, preloaded purple glass circular ring, `01 Paste → 02 Analyse → 03 Approve` strip, sample-brief link, and 4-item FAQ accordion.
- No-login immediate workspace (`/workspace`) with per-browser anonymous privacy (`rti_owner` HttpOnly cookie).
- Ready-made offline sample brief (`POST /analyse/sample`) demonstrating a deliberate contradiction and verified verbatim quotes with zero Gemini API key required.
- Input validation for empty, short (<15 characters), and oversized (>15,000 characters) requests, duplicate-submit prevention, horizontal mobile example chips, and staged loading hints (`aria-live="polite"`) with a 45-second slow-response message.
- Calm visitor-facing banner when live AI is temporarily unavailable (never leaks `.env` or server instructions).
- Live Google Gemini structured JSON extraction (`google-genai` SDK + Pydantic validation) with single retry on transient errors and optional fallback models (`GEMINI_MODEL_FALLBACKS`).
- Confirmed (Green), Unclear (Amber), and Missing (Red) requirement classification with possible interpretations for vague items.
- Prominent red-bordered `Conflict detected` card above requirements with jump button to conflicting `REQ-###` items.
- Sticky summary bar on the result page (Confirmed / Unclear / Missing / Conflicts / Approval + compact Save, Copy, PDF actions).
- Unique `REQ-001`, `REQ-002`, … IDs with backend verbatim substring verification; unverified quotes are hidden behind a muted tooltip tag.
- Interactive bidirectional highlighting between `REQ-###` buttons and the verbatim Original Customer Request panel (with mobile collapse toggle, 2-second pulse respecting reduced motion, toast confirmation, and `Esc` to clear).
- Prioritised Clarification Questions generator with editing, linking to `REQ-###`, customer response recording, adding/removing, and copy button.
- Deliverables Checklist linked to `REQ-###` with dependency notes, instant checkbox persistence (`POST /api/analysis/<id>/deliverables`), adding/removing, progress bar, and copy button.
- Final editable 8-section Project Brief with one-click copy buttons and formatted PDF brief export (`POST /analysis/<id>/export` via ReportLab).
- Separate manual Clarification Status and Approval Status tracking (*Clarified ≠ Approved*).
- Per-browser Saved Briefs card grid (`/saved`) with client-side relative timestamps, version badges, `Sample` badge, stretched click target, and delete confirmation modal.
- Version history snapshots (`/analysis/<id>/history`) created on every manual save without calling Gemini.
- Security & accessibility hygiene: CSRF tokens on every form and `fetch` POST, per-IP rate limiting, strict Content-Security-Policy, `Cache-Control: no-store` on briefs/PDFs, `noindex` meta on private views, skip link, WCAG AA muted text contrast, `:focus-visible` outlines, and 44×44 px mobile tap targets.

---

## 9. Installation Instructions

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

---

## 10. Environment-Variable Setup

Copy `.env.example` to `.env` and fill in your values:

```powershell
Copy-Item .env.example .env
```

```env
GEMINI_API_KEY=your_real_google_ai_studio_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_MODEL_FALLBACKS=gemini-4-hydrogen
SECRET_KEY=
DATABASE_PATH=data/rti.db
RATELIMIT_ANALYSE=8 per hour;2 per minute
FLASK_DEBUG=false
PORT=5000
```

- Obtain a `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/).
- `GEMINI_MODEL_FALLBACKS` accepts an optional comma-separated list of fallback model names tried once each if the primary model returns 404, 429, or 5xx.
- `RATELIMIT_ANALYSE` defaults to `8 per hour;2 per minute` per client IP (`memory://` storage behind `ProxyFix`).
- **Never commit `.env` or paste API keys into frontend files.**

---

## 11. How to Run Locally

```powershell
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5000` in your browser. The SQLite database is initialised and migrated automatically on startup.

To run with Gunicorn (Linux / Render):

```bash
gunicorn app:app -c gunicorn.conf.py
```

---

## 12. Database Information

SQLite tables defined in `database/schema.sql` (`PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=15000`, `foreign_keys=ON`):

| Table | Purpose |
|---|---|
| `analyses` | Project metadata, anonymous `owner_token`, verbatim `original_request`, overview summary, conflict notes, current version, timestamps |
| `requirements` | `REQ-###` items, classification, verified source quote & character offsets, interpretations, separate clarification & approval statuses |
| `deliverables` | Checklist items linked to `requirement_id`, completion flag, status, dependency note |
| `clarification_questions` | Prioritised questions linked to `requirement_id`, reason, customer response, status |
| `analysis_versions` | Immutable JSON snapshots (`v1`, `v2`, …) with change summary and timestamp |

- Existing legacy rows with `owner_token IS NULL` are never exposed to any visitor.
- `init_db` runs a safe `ALTER TABLE` migration if an older database lacks `owner_token`.
- All queries use parameterised SQL placeholders (`?`), multi-table writes execute in atomic transactions, and deleting an analysis cascades cleanly across child tables.

---

## 13. Gemini Integration

- Implemented exclusively inside `services/ai_service.py` using the official `google-genai` SDK (`client.interactions.create`). Does **not** use the deprecated `google-generativeai` library.
- Enforces JSON schema output generated directly from Pydantic (`GeminiAnalysisResult.model_json_schema()`).
- Retries once with a short backoff on timeout/connection errors and tries optional `GEMINI_MODEL_FALLBACKS` once each on 404/429/5xx.
- Wraps untrusted customer input inside `<customer_request>` data fences (escaping any closing tag embedded inside the user text) to mitigate prompt injection.
- Never falls back silently to fake data during a live `/analyse` failure—returns a calm error message while preserving the user’s pasted input. The ready-made sample brief is only created when the user explicitly clicks **Open sample brief** (`POST /analyse/sample`).

---

## 14. Testing Instructions

Run the offline checks with Python and Node.js. Gemini responses are mocked.

```powershell
.\.venv\Scripts\python.exe -m pytest tests audit/proposal_checks.py -q
node --test tests/review-checks.test.mjs
```

Automated tests cover:
- Empty, too-short, and oversized request validation (ensuring Gemini is not called).
- Exact verbatim source-quote validation vs fabricated quotes and missing decisions.
- Requirement ID assignment, deduplication, and separate clarification vs approval states.
- Prompt-injection tag fencing and XSS escaping.
- SQLite WAL mode, legacy `owner_token` migration, `NULL`-owner invisibility, version snapshots, deliverable toggles, and cascade deletion.
- Per-browser ownership isolation (user A cannot GET, save, copy, export, or delete user B’s briefs; all return 404).
- Rate limiting (`429` JSON and HTML) with limiter enabled.
- CSRF enforcement (`400` session-expired response) when CSRF is enabled.
- Offline `POST /analyse/sample` with no API key (`Sample` badge, conflict card, verified quotes) plus mocked fallback-model and retry logic.
- `/health` shape (`status`, `app`, `db`, `gemini_configured`; never leaks keys or model names).
- Template-render checks for landing FAQ/en-dash text and workspace API-key banner visibility.

---

## 15. Deploy to Render

1. Push this repository to GitHub (confirm `.env`, `.venv`, and `data/*.db` are **not** staged).
2. In [Render](https://render.com/), create a **New Web Service** connected to your GitHub repo (or deploy via the included `render.yaml` Blueprint).
3. Configure Build & Start settings:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app -c gunicorn.conf.py` (sets `--forwarded-allow-ips="*"` so `ProxyFix` and `Secure` cookies work behind Render)
   - **Health Check Path:** `/health` (checks SQLite `SELECT 1` and returns `"db": "ok"`)
4. Set Environment Variables in the Render dashboard:
   - `GEMINI_API_KEY` — your Google AI Studio API key (secret)
   - `GEMINI_MODEL` — `gemini-3.5-flash-lite` (or another model supported by your key)
   - `GEMINI_MODEL_FALLBACKS` — optional comma-separated fallback model IDs
   - `SECRET_KEY` — strong random string (required so CSRF tokens stay valid across workers/restarts)
   - `DATABASE_PATH` — `/tmp/rti.db` (or `/var/data/rti.db` if using a Render Persistent Disk)
   - `RATELIMIT_ANALYSE` — `8 per hour;2 per minute`
   - `FLASK_DEBUG` — `false`
5. **Avoid free-tier cold starts:** Configure a free monitor (e.g., [UptimeRobot](https://uptimerobot.com/)) to send an HTTP `GET` ping to `https://<your-service>.onrender.com/health` every **5 minutes**.
6. Deploy and verify `/health`, **Open sample brief**, PDF export, and a live Gemini request end to end.

> **Important storage note:** On Render’s free web service tier, the filesystem is **ephemeral**—SQLite data stored under `/tmp/rti.db` may be reset when the server restarts or redeploys. For persistent storage across restarts, attach a Render Persistent Disk (paid tier) or migrate to managed PostgreSQL.

---

## 16. Known Limitations

- **Temporary storage on free plan:** SQLite on `/tmp/rti.db` is cleared whenever Render restarts or redeploys the free web service.
- **Per-browser privacy only (no accounts):** Briefs are scoped to an anonymous `rti_owner` browser cookie so judges can test immediately with no login. Clearing cookies or switching devices hides previously saved briefs.
- **AI can be wrong:** Gemini may still miss nuance, over-generalise, or misclassify ambiguous statements. Every generated item should be reviewed by a human.
- **Humans approve:** Clarification status and approval status are manual tracking labels—they are **not** legally binding electronic signatures.
- **In-memory rate limiting:** Limits reset on server restart and are tracked per worker process on multi-worker deployments unless backed by Redis.
- **Manual input only:** Requires pasting customer requests and recording responses manually (no WhatsApp, email, or CRM integrations yet).

---

## 17. Future Scope (Planned Round 3 Improvements)

1. **Client Collaboration Portal** — Secure shareable project review links allowing customers to answer clarification questions directly, review requirements, and record approvals.
2. **Advanced Change Impact Analysis** — When a requirement changes, automatically flag potentially affected deliverables, dependencies, timelines, and related requirements.
3. **Team Collaboration and Activity Tracking** — Multi-user accounts, role-based assignments, comments, and a full project activity log of requirement decisions and revisions.

---

## 18. Team Information

- **Hackathon:** CodeWarriors India 2026 (Round 2)
- **Team Name:** **Arrow**
- **Project:** RTI – Requirement Traceability Intelligence

| Member | Responsibilities |
|---|---|
| **Yegnavajjula VSK Madhav Prasad** (Team Leader) | Product planning, Flask backend, Gemini API integration, requirement extraction & traceability, SQLite database, overall integration |
| **Shaik Subhani** | Frontend implementation, responsive UI, result presentation, editing & copy functionality, feature validation/testing, documentation & demo prep |
