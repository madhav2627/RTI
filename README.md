# RTI · Requirement Traceability Intelligence

**Team Arrow · CodeWarriors India 2026 · Round 3**

[![RTI homepage — click to open the live website](docs/rti-homepage-round3.png)](https://rti-team-arrow.vercel.app/)

[Open the product](https://rti-team-arrow.vercel.app/) · [Workspace](https://rti-team-arrow.vercel.app/workspace) · [Final product PDF](docs/RTI-Round-3.pdf) · [Round 2 proposal](docs/Requirement_Traceability_Intelligence.pdf)

A customer asks for a public store, then says every page should require login. RTI keeps both statements visible, asks what the customer meant and records the decision alongside the affected work. Freelancers and small teams can take a message from intake to a reviewed scope and PDF handoff.

## Evaluate in five minutes

Choose **Try sample brief** on the homepage to explore a brief without registration, OTP or an API key.

For the full team demo, open [Account](https://rti-team-arrow.vercel.app/account) and select **Use demo account** or sign in as `judge.demo` with password `ArrowDemo26!`. Each browser profile gets a separate clothing store project with eight requirements, two sample teammates and four assignments. Select **Edit brief** on the dashboard to begin.

1. **Find the conflict.** In the brief, select REQ-004 and follow the source highlights. Compare public browsing with mandatory login.
2. **Trace the impact.** Select **View dependency map**. REQ-004 affects the product catalog, shopping cart and payment integration. Follow a node or filter by risk.
3. **Get client input.** Choose **Share with client**, create a link and copy it before closing the dialog. Open the full link in a private window with JavaScript enabled. Answer the public browsing question, enter a name and approve REQ-004 separately. Refresh the original brief to see the decision.
4. **Coordinate work.** Open **Team dashboard**. Filter by **My work**, reassign a requirement and leave a project or requirement comment. Check the activity feed.
5. **Review a revision.** Change the description of the approved requirement and save. Check the approval reset and version history, then export a PDF. Revoke the review link when finished.

For a new project, choose **Open workspace**. Paste a customer request or import a text or Markdown file. Use **Analyse**, **Create manually without AI**, or **Open sample brief**. Avoid sensitive information in demos and live AI requests.

## Complete feature inventory

### Original product and completed workflows

- Guest workspace, project naming, examples, input length checks, text import, manual entry, offline sample and live Gemini extraction.
- Pydantic validation, structured summary, confirmed / unclear / missing labels, conflict detection, possible interpretations, stable requirement codes, exact source verification and two-way highlighting.
- Editable requirement register, filters, review checks, prioritized questions, recorded responses, separate clarification and approval decisions, notes and decision dates.
- Linked deliverables with dependencies, status, completion checkboxes and progress. Traceability matrix, brief preview, clipboard actions and PDF export. Rejected scope stays in history.
- Saved briefs, reopen, delete, version snapshots, revision notes and comparisons. Scope changes to approved requirements trigger fresh review.
- Responsive layouts, keyboard controls, empty states, loading feedback, error messages, health check, request limits, CSRF protection and browser ownership checks.

### Exactly three Round 3 commitments

| Improvement | Delivered behavior | Where to find it |
|---|---|---|
| Client Collaboration Portal | One active link per project with 24-hour, 7-day or 30-day expiry. Client answers, named approvals, progress, replacement and revocation. | Share with client |
| Advanced Change Impact Analysis | Linked deliverables, dependencies, schedule warnings, downstream chains, cycles, risk filters and per-revision reports. | Change impact and Version history |
| Team Collaboration and Activity Tracking | Owner, Editor and Reviewer access, registration, guest import, assignment counts, member profiles, workload filters, comments and decision history. | Team dashboard and Account |

Owners control project settings, sharing, assignments, exports and deletion. Editors can revise requirement descriptions and comment. Reviewers can read and comment. Participants access shared projects through Account. To test real collaboration, register a separate username in another browser and add that username as the owner. Removing a member clears their assignments.

## Clone and run

Use Git and Python 3.12. Node.js 20+ is only needed for the JavaScript tests. No frontend build, database server or API key is needed for the local demo.

```sh
git clone https://github.com/madhav2627/RTI.git
cd RTI
```

**Windows PowerShell** — run `start.bat` or use the commands below.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

**macOS / Linux**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open [localhost:5000](http://127.0.0.1:5000/). The first run creates `data/rti.db`. If port 5000 is busy, set `PORT` before starting. The guest sample works without Gemini. If a form expires after a restart, reload the page.

### Configuration and deployment

Optionally copy `.env.example` to `.env`. Keep secrets out of source control. Restart the app after changes.

| Setting | Purpose |
|---|---|
| SECRET_KEY | Stable random Flask signing secret required across production instances. Local fallback changes on restart. |
| GEMINI_API_KEY | Enables live extraction. Only the server uses this key. |
| GEMINI_MODEL / GEMINI_MODEL_FALLBACKS | Primary model and optional comma-separated fallback list. |
| GEMINI_TIMEOUT_SECONDS | Shared analysis time budget, default 25 seconds. |
| DATABASE_PATH | Local SQLite file. |
| DATABASE_URL / POSTGRES_URL | PostgreSQL connection URI, in precedence order ahead of SQLite. Use a dedicated database with TLS in production. |
| RATELIMIT_ANALYSE | Shared PostgreSQL/SQLite rolling limit per owner and client IP (default 8/hour, 2/minute). Duplicate replays do not consume AI quota. |
| RATELIMIT_AI_GLOBAL | Shared project-wide AI-call ceiling (default 60/hour, 200/day); configure below your provider's actual quota. |
| RATELIMIT_STORAGE_URI | Optional Flask-Limiter backend for other endpoints (process-local by default). |

Production runs on Vercel with Flask, Python 3.12 and managed PostgreSQL. Import the repository root as a Flask project, configure the production variables above and deploy. The included `vercel.json` bundles templates, static assets and schema files with a 60-second function limit. Never rely on a serverless function’s local disk for shared projects. Confirm [health](https://rti-team-arrow.vercel.app/health) returns `status: ok` and `storage: postgresql`, then exercise the judge demo.

## Architecture and implementation

```text
Browser · Jinja templates / Bootstrap / vanilla JavaScript
    |
Flask · app.py + services/collaboration.py
    |-- services/ai_service.py ---------- Gemini structured output
    |-- services/requirement_service.py - validation and quote matching
    |-- services/impact.py -------------- reference graph and risk rules
    |-- services/brief_service.py ------- text and ReportLab PDF
    '--- database/db.py ---------------- SQLite or PostgreSQL adapter
```

The browser submits the original text. The server validates each extraction and checks quotations against that original text. A project stores requirements, questions, deliverables and version snapshots. Saves compare the browser’s base version with the current record inside a transaction. SQLite uses a write lock and PostgreSQL locks the project row. A stale edit returns HTTP 409. Reload before retrying.

Impact analysis follows explicit REQ codes in titles, descriptions and dependency notes. The map shows the saved graph. Revision reports also include removed references. High risk flags conflicts, circular references, blocked work or rejected prerequisites. Medium flags include open clarification, changed scope awaiting review, downstream dependencies, unresolved references and schedule language. Low means none of those signals fired. Timeline warnings do not predict delay duration.

## Reliability safeguards

Every creation request receives an idempotency identifier. A database receipt prevents duplicate sample, manual and AI briefs, even across separate serverless instances; an in-flight replay returns a clear pending message, a completed replay opens the same brief, and a failed request can be retried. A temporary browser-tab draft restores inputs after an interrupted analysis and clears on success or after its recovery window. No client message is stored in the receipt table.

AI quotas use atomic rolling-window checks in the existing database, with a configurable project-wide ceiling. The app reserves time for the configured fallback model if the primary fails; manual and sample briefs still work without AI. Saves and deliverable toggles require a matching revision, and unsaved changes are protected with warnings. A concurrent update produces a clear conflict response rather than overwriting another teammate's work.

## Tests and verification

With the virtual environment active, run from the repository root.

```sh
python -m pytest -q
node --test tests/review-checks.test.mjs
```

To exercise PostgreSQL, set `RTI_TEST_POSTGRES_URL` to a disposable direct PostgreSQL URI that permits creating schemas. Run the Python suite again. The route fixture creates and drops an isolated schema per test. SQLite migration tests remain on SQLite. Do not point tests at production.

- **47 Python tests passed** on a clean SQLite clone, including new concurrency, durable replay, provider retry, lease expiry, shared quota and stale-deliverable checks. The earlier 39-test suite also passed the disposable PostgreSQL route fixture. **4 JavaScript tests passed**. Cases include invalid inputs, guest isolation, CSRF, demo re-entry, roles, assignment removal, repeated comments, competing saves, approval resets, expired and replaced links, dependency cycles, PDF output and AI error handling.
- Automated Gemini tests use controlled responses. A separate production test with a synthetic library request returned five requirements and three questions. A separate public demo test exercised client response, approval, revocation, team activity and PDF export. The synthetic briefs were deleted.
- Browser checks covered the judge entry point, team filters, link creation, inline graph and a 375-pixel viewport. These are targeted checks, not a full browser compatibility or load test.

## Limitations and roadmap

Anyone holding an active link can read the current scope and submit decisions. Client names are self-reported. Share privately and revoke access after review. A recorded approval is not a verified signature. Refresh to see another person's changes. A cleared guest cookie loses access to guest projects. AI interpretations require human review. Explicit references are needed to discover indirect dependencies.

| Next stage | Product work | Completion check |
|---|---|---|
| Client review | Optional verified reviewers, reminders and accessible response drafts | A reviewer can resume without losing unfinished answers |
| Impact analysis | Editable dependency links and milestone dates | A changed milestone lists affected work with an explanation |
| Team operations | Notifications, account recovery and activity filters | Members can find changes since their last visit |
| Reliability | Quota dashboards, retention controls, restore drills and multi-browser regression tests | Document a successful restore and repeatable release checks |

## Team Arrow

- **Yegnavajjula VSK Madhav Prasad**, team leader — product planning, Flask, Gemini, traceability, database integration and deployment.
- **Shaik Subhani** — frontend, responsive layouts, review interactions, feature validation and demo preparation.
