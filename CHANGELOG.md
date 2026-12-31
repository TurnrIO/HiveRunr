# Changelog — HiveRunr

All notable changes are documented here, newest first.

---

## [Unreleased]

### Email with Resend
- **HiveRunr can send its own emails with [Resend](https://resend.com)**: alerts, invites, sign-up links, approvals and password resets. Set `RESEND_API_KEY` and `RESEND_FROM` in `.env`; the domain of the sender must be verified at Resend. AgentMail keeps working, and Resend is used when both are set
- **New step: Resend** sends an email from a flow, as HTML or text, with an attachment, or later at a time you choose. It has its own credential type, which the Test button can check
- An invite whose email was refused no longer says it was sent; you get the link to pass on

---

### Steps for working with data
- **Ten new steps** in their own group, Data: Edit Fields, Sort, Remove Duplicates, Split, Group, JSON, XML, HTML, Markdown, and Hash / Encode. They do what took a Python expression before
- **Answer Webhook**: a flow can decide what the service that called its webhook gets back, as JSON or text. The caller waits up to 30 seconds; a flow without this step answers at once, as before
- Two packages are added: Beautiful Soup and markdown-it-py. Build the image again after updating

### AI steps
- **Claude, Gemini and Ollama** each have a step that sends a prompt to a language model. With Ollama the model runs on your own computer; set its address as `OLLAMA_URL` in `.env`
- **Classify Text** chooses which of your categories a text belongs to, and **Extract Fields** finds fields in a text, such as a name, an amount or a date. Both work with Claude, Gemini, OpenAI and Ollama, and fail when the model does not answer as asked
- Credential types for Claude and Gemini, which the Test button can check
- One package is added: `anthropic`. Build the image again after updating

### iCloud
- **Read iCloud Mail** and **Send iCloud Mail** work with your iCloud Mail address, and **iCloud Calendar** lists, adds and changes events in your calendars
- They share one credential type, iCloud: your Apple Account and an app-specific password, which the Test button can check
- Two packages are added: `icalendar` and `recurring-ical-events`. Build the image again after updating

### Examples to learn from
- **Seven new example flows**, one idea each, that run at once without an account: Choose a Path (Switch), Merge Two Results, When a Step Fails, Call Another Flow with its Add Tax, Ask Before Going On (approval) and Answer a Webhook. Every example has a note that explains it and says what to try. On an existing install, press **Restore examples** on the Flows page to get them
- **Approvals can be answered in HiveRunr**: leave the email address of Wait for Approval empty, and whoever may run the flow gets the question on the Dashboard and in the canvas

### Fixed
- **Security: Email Trigger now checks the certificate of the mail server** before it signs in. A mailbox on a server with a self-signed or expired certificate, or one for another name, is refused with a clear message; give that server a valid certificate
- **The Approve and Reject links in approval emails ended in an error**, so nobody could answer. The email and the page after the click now name the flow, and a flow goes on within seconds of the answer
- Sticky notes could hardly be read in the light theme
- A sticky note in a flow that another flow calls hid the result of its last step
- **The canvas could lose what you typed**: autosave stored the flow as it was at the first change, half a word included, and then showed it as saved. It now stores the flow as it is, 30 seconds after the last change
- **Run and Test in the canvas used the flow as it was last saved**; they now save your changes first
- Undo, redo and a new name count as changes, so they are saved too
- **A run never ended when HTTP Request was redirected**, which many websites do. A run whose result cannot be saved for another reason, such as an image, now fails and says so
- **HTTP Request failed the run when a site's name could not be found**, even when it was told to ignore errors, so a flow that checks a site gave no alert. That setting is now called "Go on when the request fails", and `error` says what went wrong
- **Resend was missing from the list of types when you add a credential**
- Email Trigger no longer fails on a message that names a text encoding that does not exist, and no longer doubles spaces in subjects with accents

## [0.6.0] — 2026-12-31 — Room for More People

Others can join your install and see only what is meant for them, workspaces can have limits, and it is easier to see what a flow does and why. **This release fixes security problems with invites, signing in and API tokens; updating is recommended for every install with more than one user.**

### Workspaces
- **Plans now limit a workspace**: Free allows 5 flows, 3 members and 100 runs in 24 hours, Pro 50, 20 and 5,000, and there is one without limits. The owner chooses the plan on the Workspaces page, which also shows what is used. A lower plan removes nothing; it only stops new flows, members and runs
- **Nothing changes until you choose a plan**: limits were never applied before, so workspaces on Free, which all of them got, move to the plan without limits. New workspaces start there too
- A schedule that is over the limit shows one failed run a day with the reason; a webhook gets status 429
- **The first owner is a member of the default workspace**, and stays in it after making another workspace
- Scripts started by a schedule show up on the Runs page
- The canvas shows the workspace you are in; with more than one, it always showed the first

### Signing up and invites
- **People can sign up, if you allow it** with `ALLOW_SIGNUP=true`. They enter their email address, get a link that works once, and choose a username and password. Email must be set up, because the link proves that the address is theirs. New accounts are viewers in the default workspace and see nothing until an admin gives them access to a flow. Off by default
- **Invites work for people without an account**; their link was always refused. They also work for flows outside the default workspace
- **An invite no longer signs in someone who has an account already**: they get access to the flow and sign in as usual
- **New accounts can be managed on the Users page**; changing their role, resetting their password and deleting them was refused. Accounts made there before this update must first be added to the workspace, on the Workspaces page
- Viewers no longer see the addresses of other members, system details, or pages in the menu that they cannot use. Someone without access to any flow does not see the names of credentials either
- After signing in you always stay on HiveRunr, whatever the address of the sign-in page says

### Timeline
- **See where the time goes**: the steps of a run have a timeline on the Runs page and the Dashboard, with when each step started and how long it took. A step in a loop spans all its items. Runs from before this update do not have one
- In the canvas, a bar under each step compares its time with the slowest step of the run

### Condition
- **A Condition that fails, but may continue, follows only "false"**; it used to run both paths

### Switch
- **Switch follows only the path of the matching case**; it used to run every step connected to it. In the canvas each case has its own path, and there is one for "no match"
- Connections made before this are not tied to a case, and still run every time. The canvas shows them under "every case" with a warning: draw them again from the right case
- A path whose case was removed makes the run fail with a clear message

### Help in the step editor
- **Every step explains itself**: what it does, what the chosen operation does, which credential it needs, and which fields it passes on. Close it once and it stays closed in that browser
- **Linear and OpenAI Assistant** can use credentials made on the Credentials page; they only accepted JSON with an `api_key` or, for OpenAI, the plain key
- The placeholder shown for Telegram and OpenAI credentials, `{{creds.name.secret}}`, now is the one that works

### First steps
- **A short list on the Dashboard** shows how to get going: run an example, build a flow, add a credential, set up email. Steps are ticked off by themselves, and the list goes away when all are done or when you hide it. Viewers do not see it

### API tokens
- **A token only works in the workspace it was made in.** It lists and changes only what is in there, and asking for another workspace with `X-Workspace-Id` is refused with status 403. Installs with one workspace notice nothing
- **Users, scripts, Python workflows, logs, general settings and other workspaces** need a token made in the default workspace
- **Deleting a token works**; it was always refused. Deleting a workspace deletes its tokens too
- Runs of a deleted workspace are listed in the default workspace, and no longer in every workspace

### Upgrade notes
1. Back up the database first; see [Updating](README.md#updating) in the README.
2. Run `docker compose up -d --build`. Migration 0023 runs by itself, and `.env` needs no changes.

What may behave differently afterwards:
- **Switch** follows one path. Connections made before keep running for every case until you draw them again from the right one; the canvas shows which they are.
- **A Condition that fails but may continue** no longer runs its "true" path.
- **API tokens** only work in the workspace they were made in. Users, scripts, logs and general settings need a token of the default workspace.
- **Workspaces on the Pro plan**, which could only be set through the API, are now held to its limits. All others have none.
- **Accounts made on the Users page before this update** must first be added on the Workspaces page before you can change them.
- **Viewers** see fewer pages, and no addresses of other members.

---

## [0.5.0] — 2026-12-30 — Every Step Does What It Says

Steps use every field you fill in, a mistake in a flow is reported instead of passed over, and flows only start when you want them to. **This release fixes a security problem with webhooks; read the upgrade notes below before updating.**

### Security
- **The webhook settings HMAC Secret and Allowed Origins are applied.** They were not checked before. If you set a secret, make sure the caller signs its requests: unsigned calls are now refused with status 401

### Mistakes in a flow are reported
- **Placeholders** — a run fails when a `{{placeholder}}` cannot be filled in, and says why. It used to send the placeholder as text. For a value that may be missing, write `{{step.field | other text}}`; to keep the braces, write `\{{text}}`
- **`{{input.field}}`** is what the step receives, as the examples in the step editor already suggested. `{{upstream.field}}` does the same
- **Filters** — an invalid filter fails instead of keeping every item. For RSS and email it used to skip the message; email now stays unread when the filter fails
- **List fields** — Loop and Filter fail when the input has no such field, and accept a path such as `body.items`
- **Settings with broken JSON**, such as headers, query parameters or cases, fail instead of being ignored
- **Email Trigger** works with a saved credential
- **Set Variable** also works in flows that run steps at the same time

### Sub-flows and HubSpot work
- **Call Sub-flow** — runs the flow whose ID is set in the canvas; it always failed before. Its output has the fields of the last step, and every step under its own ID. The flow must be switched on and in the same workspace
- **Extract to subflow** — is in the menu when you right-click a selection, the new flow runs, keeps its connections, and placeholders are adjusted. If a selection cannot be split off without changing what the flow does, a message says why
- **HubSpot** — uses the credential chosen in the step, *associate* works, and an error from HubSpot fails the run instead of being taken for a result

### GitHub, Google Sheets and Jira
- **Every field in the step editor works.** Ignored until now: *Owner*, *Issue / PR number*, *Branch / tag* and *Tag name* of GitHub; *Rows JSON*, *Service Account JSON* and *First row is header* of Google Sheets; *Fields to return* of Jira
- **GitHub and Notion** accept a credential of the type *API Key*. An empty branch means the default branch of the repository, instead of `main`
- **GitHub and HubSpot** no longer send a request again after something was created
- **Google Sheets** can sign in; a package it needs was missing, so the step always failed. *write_range* works too. An empty cell at the end of a row is an empty text in `records`
- **Jira** — *search* uses the address Jira has now. It returns `has_more` instead of `total`. An assignee can be an email address
- Errors say what the service answered

### MySQL, MongoDB and S3
- **They work on a normal install.** The packages they need were missing, so these steps always failed. MySQL in the *SQL Query* step works too. The Docker image grows by about 70 MB
- **Credentials** — new types *MySQL / MariaDB* and *MongoDB*. S3 reads the *AWS / S3-compatible storage* type, which has a field for the endpoint of another provider
- **S3** — *copy* has fields for the destination. *Content is: base64* stores a file that is not text as it is. *get* fails when the object does not exist; *head* tells whether it does
- **MongoDB** — `mongodb+srv://` addresses work, *Upsert: false* no longer creates documents, and `{"_id": {"$oid": "…"}}` finds a document by its ID. Changing or deleting one document needs a filter
- **SQL Query and MongoDB** — a connection string in the step goes before the credential, as the field says
- **PDF** — still not available, and now says why: a package it needs has a known security problem without a fix. The step itself is ready

### HTTP Request
- **Redirects** — a redirect to another site no longer takes tokens and other headers along. The Jira, Linear, Twilio and OpenAI Assistant steps refuse such a redirect. After a redirect, POST becomes GET as in a browser, and more than 10 redirects fail the run
- **Credentials** — the types *API Key* (with its header name) and *HTTP Basic Auth* work. A credential that does not exist fails the run instead of being left out

### Testing credentials
- **The Test button works** on the Credentials page. It signs in the way the step does, without sending or changing anything. For an API key, a user name with password, or a webhook other than Slack and Discord it says that only a step can tell
- **SSH** uses the private key of its credential; until now it was ignored. The password is then the passphrase of the key
- **Email Trigger** gives up after 30 seconds when the mail server does not answer

### Flows that start by themselves
- **Imported flows start switched off** — an imported flow with a schedule used to start running at once. The canvas shows that it is off, with a button to switch it on. This also goes for `POST /api/graphs/import`
- **A disabled Cron step no longer starts its flow.** It has no schedule until it is enabled again. Schedules left by steps that are disabled already are removed with this update
- Importing a file without a flow in it gives a message instead of an empty flow
- **Copied flows start switched off**, so a flow with a schedule does not run twice. Copies made on the Flows page now also get their own schedules and a first version
- **A disabled Webhook Trigger step refuses calls** to the flow's webhook address

### Installing
- **A new install always starts.** The API and the scheduler created the database tables at the same time, and sometimes the API stopped because of it

### Upgrade notes
1. Back up the database first; see [Updating](README.md#updating) in the README.
2. Run `docker compose up -d --build`. Migration 0022 runs by itself, and `.env` needs no changes. The first build takes longer, because there are new packages.

What may behave differently afterwards:
- **Webhooks with an HMAC Secret** refuse calls that are not signed, and *Allowed Origins* refuses other websites. Check that your callers sign their requests, or clear the field.
- **Flows with a mistake in them fail**, and send their failure alert: a placeholder without a value, an invalid filter, a missing list, or settings with broken JSON. For a value that may be missing, write `{{step.field | other text}}`.
- **Fields that were ignored are used now**, such as the branch and issue number of GitHub, and the private key of an SSH credential. Check what they contain.
- **HTTP Request steps with a credential that does not exist** fail.
- **Disabled Cron steps** no longer start their flow, and disabled Webhook Trigger steps refuse calls.
- **Imported and copied flows** start switched off.
- **Jira search** returns `has_more` instead of `total`.

---

## [0.4.0] — 2026-12-30 — Results You Can Trust

A flow that says *succeeded* now did what it should, and one that did not says so and why. Every page, template and example works, and the interface is calmer. **Read the upgrade notes below before updating.**

### Runs and results
- **A step that fails makes the run fail** — steps such as Slack, Google Sheets, Airtable, Redis, S3 and SSH reported some errors only in their output, and the run still counted as succeeded. To let a run go on, set "On failure" to "continue" in the step
- **Failed runs show their steps** — the Runs page lists the steps up to the failure
- **Invalid expressions fail the run** — a Condition used to take the "false" path, and a Transform counted as a success
- **Long runs are left alone** — opening the Runs page could start a script again after 5 seconds, or mark a flow as failed after 2 minutes
- **Flows run when Redis is down** — manual runs, replays and schedules continue inside the API. Webhooks and sign-ins still need Redis
- **The live view shows every step**, also when the canvas connects after the run started
- **Run from here** — right-click a step to start from there, with the results of the earlier steps
- **HTTP Request** — with "ignore errors" on, a site that cannot be reached gives `ok: false`

### Loops
- **Every step in a loop runs exactly once per item** — before, only the first two steps ran per item, and all steps ran one extra time after the last item, so a loop that sends messages sent one too many
- **A loop ends at an Aggregate step**, or at a step that is also connected to "Done". Everything after that runs once
- **Aggregate** collects the results of all items; it only got the last one
- **Conditions, retries and loops inside a loop** work for each item
- **An empty list** runs none of the steps in the loop
- **Errors** — every item is still tried; if any failed, the run fails and says how many
- **Runs page** — one line per step in a loop, with how often it ran

### Schedules
- **Schedules made in the canvas** are listed on the Schedules page, and saving a flow no longer deletes its other schedules
- **Edit, Pause and Delete** work, and an edited schedule uses its new time at once
- **Weekday numbers count from Sunday**, as in standard cron; `1-5` used to run Tuesday to Saturday
- **One invalid schedule** no longer stops the scheduler
- **A flow that is switched off** is no longer started by its schedule

### Templates, examples and steps
- **Templates work, and ask for what they need** — a short form asks for addresses and credentials. If something is left out, the flow starts switched off and the canvas lists what is left to do
- **Example flows are listed**, and new installs get four that run without setup. A deleted example stays deleted until you use Restore examples
- **The loop example** handles its items; it never found any
- **More expressions** — list comprehensions, f-strings, `json.dumps()` and `json.loads()`, and `{{step.a.b}}` or `{{step.items[0].name}}` in any field
- **New steps** — Linear and OpenAI Assistant
- **New credential types** — mailbox (IMAP) and PostgreSQL

### Interface
- **Grouped menu, one page style and readable colours** in a light and a dark theme, also on a phone
- **Dashboard** starts with totals and recent runs; Metrics has two charts, and its totals follow the chosen period
- **Script runs** have a readable name and a "script" tag
- **Script editor and API docs** (`/docs`) work without loading anything from other sites
- **Hints** on trigger steps explain how to start a flow that has never run
- **Webhook address** — "Copy URL" in the flow list copies the address that works
- **Canvas** — hovering a step highlights what it depends on, and you can pan by scrolling or with the space bar, also while a step is open
- **Switching workspace** no longer reloads the page, and asks before dropping unsaved changes in the canvas
- **Dialogs** no longer move the cursor back to the first field while you are typing
- **Fixed** — crashes on the Flows and Schedules pages, search opening the wrong page, the canvas Save button on existing flows, the missing run history in the canvas, and the repeating "regexp_replace" error on the Dashboard

### Access
- **Roles and API token levels** are checked on every endpoint. A `read` token can only read, a `run` token can also start and cancel, and changing anything else needs `manage`
- **Viewers** only see the runs, metrics and schedules of flows they were given access to. They do not see scripts, server logs, or webhook addresses of flows they may not run
- **Workspaces** — every action on a flow or run checks that it belongs to the active workspace, and a schedule can only start a flow of its own workspace

### Installing and running
- **Settings are checked at the start** — missing required settings stop the start with a full list; other mistakes are in the log and on the System page
- **Exact package versions** — Docker installs Python packages from `requirements.lock`, so every install gets the same ones. They are checked for known vulnerabilities every week
- **Scripts can be saved on any Linux host** — the containers run as `APP_UID`
- **Fresh installs** no longer miss the interface files
- **Setup** — `setup.sh` reuses existing values and adds missing ones; `CADDY_HTTP_PORT` and `CADDY_HTTPS_PORT` choose other ports
- **Busy moments** — requests wait for a free database connection instead of failing
- **Security updates** for Python and frontend packages

### Upgrade notes
1. Back up the database first; see [Updating](README.md#updating) in the README.
2. Add `APP_UID` to `.env` with the output of `id -u`. Without it, scripts may not be saved from the Scripts page.
3. Check that `.env` has its own `API_KEY`, and that `DATABASE_URL` (starting with `postgresql://`) and `REDIS_URL` are set. Without them the app does not start, and says what is missing.
4. Run `docker compose up -d --build`. Migrations 0018 to 0021 run by themselves.

What may behave differently afterwards:
- **Flows that failed quietly show up as failed**, and send their failure alert.
- **Loops without an Aggregate step or a "Done" connection:** steps further down the "Body" line now run for every item. Connect them to "Done" to run them once.
- **Schedules with weekday numbers** run on the day they say. If you shifted the numbers to work around the old behaviour, correct them.
- **Viewers see less** until an admin gives them access to flows (⋯ menu in the canvas).
- **API tokens** with the level `read` or `run` get a 403 where they need a higher level.
- **Webhook addresses do not change.** If a service uses one with `/api/webhooks/` in it, replace that part with `/webhook/`.
- **Examples** you already have are kept. To get the new version of one, delete it and use Restore examples.

---

## [0.3.1] — 2026-04-27 — Stability & Bug Fixes

Patch release covering the stability hardening sprint and a set of workspace-scoping bug fixes discovered after 0.3.0.

### Stability (S1–S4)
- **Duplicate route audit** — removed `GET /api/templates` and `POST /api/templates/{slug}/use` from `admin.py` which had been silently shadowing `templates_router` since F4; templates now work correctly from both the admin page and the canvas
- **Startup duplicate-route guard** — `main.py` scans all registered routes after `include_router()` calls and logs `ERROR: DUPLICATE ROUTE DETECTED` at boot
- **API smoke tests** — `tests/test_api_smoke.py` covers 19 key endpoints; runs in CI without live infrastructure (DB/Redis mocked)
- **Global exception handler** — all unhandled exceptions now log full traceback at ERROR level and return structured JSON `{"detail": "..."}` instead of silent `Internal Server Error`
- **Dist files removed from git** — Vite build output no longer tracked in git; built into Docker image at `docker compose up --build`; `static_dist` named volume prevents bind-mount from clobbering built assets
- **VM push script** — `scripts/vm-push.sh` wraps the git plumbing workflow for the VirtioFS development environment

### Bug fixes
- **Templates 500** — `POST /api/templates/{slug}/use` was passing a raw Python dict to `create_graph()` instead of a JSON string; fixed in `admin.py`
- **Canvas blank styling** — `canvas.html` referenced a CSS hash that didn't exist on disk after git operations; fixed by rebuilding dist and removing dist from git
- **Logs page traces blank** — psycopg2 returns JSONB as raw strings on some configurations; `list_runs()` and `get_run_by_task()` now explicitly parse `traces`, `result`, and `initial_payload` if they come back as strings
- **Templates `/api/templates/undefined`** — template list returned `slug` but not `id`; canvas OpenModal used `t.slug`, admin page used `t.id`; both fields now returned
- **`/health` version** — was returning hardcoded `"version": "8"`; now returns real `__version__`
- **REDIS_URL consistency** — `webhooks.py`, `runs.py`, and `worker.py` were reading `CELERY_BROKER_URL` instead of `REDIS_URL`; unified to `REDIS_URL` with `CELERY_BROKER_URL` as fallback in `worker.py`

### Workspace scoping fixes
- **Script/replay/webhook runs missing from Logs** — all five run-creation paths now stamp `workspace_id`; previously `POST /api/scripts/{name}/run`, `POST /api/runs/{id}/replay`, `POST /api/webhooks/{token}`, and `POST /api/workflows/{name}/run` inserted runs without `workspace_id`, making them invisible to workspace-scoped queries
- **Historical NULL-workspace runs** — `list_runs()` now uses `(workspace_id = X OR workspace_id IS NULL)` filter so pre-fix runs remain visible
- **Analytics not workspace-scoped** — `GET /api/metrics`, `GET /api/analytics/flows`, and `GET /api/analytics/daily` now resolve the active workspace and filter accordingly; Dashboard and Metrics page now show workspace-specific data

### Upgrade notes
No database migrations required for this patch. Run `docker compose up -d --build` — the `--build` is important to pick up the dist file change (no longer tracked in git, baked into Docker image).

If upgrading from a deployment where `docker compose down -v` was recently run, a fresh `docker compose up -d --build` will correctly initialise the `static_dist` volume from the new image.

---

## [0.3.0] — 2026-04-22 — Full React Canvas, Integrations & Workflow Intelligence

This release completes the Vite + React frontend migration (F-series), ships five new integration nodes, adds collaborative canvas features (multi-select, alignment, subflow extraction), introduces flow tagging & health badges, run annotations, and completes the flow analytics suite.

### Frontend migration complete (F-series)
- **Vite + React multi-page app** — all six pages (admin SPA, canvas, login, signup, reset, invite) are now fully React; the two monolithic `admin.html` / `canvas.html` files are deleted
- **Canvas rebuilt** in `CanvasApp.jsx` with full feature parity: SSE run streaming, real-time node state, autosave (30 s debounce), dirty-state badge, undo/redo, multi-select + clipboard, alignment toolbar, subflow extraction, `Ctrl+F` node search, minimap toggle, keyboard shortcuts modal
- **Shared component library** — `Toast`, `ConfirmModal`, `ReplayEditModal`, `TraceRow`, `StatusDot`, `RoleBadge`, `ViewerBanner`, `useFocusTrap` all in `frontend/src/components/`
- **Error boundaries** — `ErrorBoundary.jsx` wraps admin SPA (per-route) and canvas; dark-themed fallback with "Try again" / "Reload" and collapsible stack trace

### Canvas: power-user features
- **Multi-select + clipboard** (`Ctrl+A/C/V/D`) — `SelectionMode.Partial`, paste staggers nodes by +60 px
- **Alignment toolbar** — floating bar when ≥2 nodes selected; 8 ops: align left/centre/right/top/middle/bottom + distribute H/V; each op is undoable
- **Subflow extraction** — right-click → "Extract N nodes to subflow…"; creates a new flow via the API and replaces the selection with a `call_graph` node
- **Node search** (`Ctrl+F`) — floating bar with text filter + group chips; jump-to-node centres viewport

### New integration nodes
- **`action.mysql`** — pymysql DictCursor; host/port/user/pass/db or DSN; `last_insert_id` in output
- **`action.jira`** — Jira REST API v3; Basic auth (email + api_token); 8 operations: get/create/update/delete issue, add-comment, JQL search, get-transitions, transition-issue; ADF body wrapping
- **`action.wait_for_approval`** (N7) — human-in-the-loop gate; Celery polls Redis; styled HTML email with Approve/Reject buttons; public decision endpoints return themed result page
- **`action.redis`** — GET/SET/DEL/LPUSH/RPOP/INCR/EXPIRE; credential: connection URL
- **`action.graphql`** — query/mutation with variables; credential stores endpoint + Authorization header
- **`action.pdf`** — HTML → PDF via xhtml2pdf; output: `pdf_bytes` (base64)
- **`trigger.rss`** — RSS/Atom feed polling; lookback window + filter expression; output: `entries[]`
- **`action.airtable`** — Airtable REST API; list/get/create/update/delete-record

### Flow analytics (A2)
- **Metrics page** rebuilt with Overview + Per-flow tabs; 7/14/30/90 d range selector
- **Per-flow table** — sortable by total/succeeded/failed/error-rate/avg-ms/P95/P99
- **Daily chart** — stacked volume bars + SVG duration overlay
- **`GET /api/analytics/flows`** + **`GET /api/analytics/daily`** — server-side `PERCENTILE_CONT` aggregation

### Flow management
- **Flow tags** — `tags TEXT[]` column (migration 0013) + GIN index; inline chip editor in admin; tag filter bar on Flows page
- **Flow health badges** — colour-coded error-rate pill per flow (green ≤5%, amber ≤25%, red >25%); fetched from analytics API on page load
- **Run annotations** — `note TEXT` column (migration 0014); `PUT /api/runs/{id}/note` endpoint; inline note editor on every run row in Logs page

### Upgrade notes

**Database migrations required** — run Alembic before starting:
```
docker compose exec api alembic upgrade head
```

New migrations: `0012_approvals.py`, `0013_flow_tags.py`, `0014_run_notes.py`

**New Python dependencies** (already in `requirements.txt`):
- `pymysql` — MySQL/MariaDB support (`action.mysql`)
- `boto3` — S3 + AWS SDK (added in 0.2.0, unchanged)
- `xhtml2pdf` — HTML → PDF conversion (`action.pdf`)

**No new env vars** required for this release. All new features are opt-in or self-contained.

---

## [0.2.0] — 2026-04-20 — Resilience, Observability & Power-User Features

This release covers all work since 0.1.0: operations hardening, DB resilience, credential OAuth, nine new node types, full mobile + accessibility overhaul, canvas power-user features, and the webhook rate-limit config UI.

### Credential OAuth flows (Sprint 18)
- **One-click OAuth connect** — `GET /api/oauth/{provider}/start` redirects to the provider; `GET /api/oauth/{provider}/callback` exchanges the code and saves the credential automatically
- Supported providers: **GitHub** (repo + read:user scopes), **Google** (Sheets + Drive, offline refresh token), **Notion** (Basic token exchange)
- `GET /api/oauth/providers` lists which providers have client credentials configured
- `OAuthConnectModal` in the admin Credentials page; success/error surfaced via toast + auto-navigate; `?oauth_success` / `?oauth_error` query params handled on mount
- New env vars: `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `NOTION_CLIENT_ID`, `NOTION_CLIENT_SECRET` (all optional)

### System diagnostics & startup validation (S-A / S-B)
- **System page** (`GET /api/system/status`) — 9 subsystem checks: DB, Redis, Celery, scheduler leader, email, secrets, API key security, HTTPS, disk; each returns `{status, message, fix?}`; new **System** nav page with colour-coded checks and inline fix guidance, auto-refreshes every 30 s
- **Startup validation** — `_validate_config()` runs on startup; fatal checks (DB + Redis) call `sys.exit(1)` on failure with a clear error; warning checks (SECRET_KEY, API_KEY, APP_URL, AgentMail) log actionable messages

### Ops hardening (S-C)
- `OPERATIONS.md` runbook: health check, start/stop/restart, DB ops, worker/scheduler ops, common errors table, env vars reference
- `PrometheusMiddleware` rewritten as pure ASGI (no `BaseHTTPMiddleware`) — handler exceptions now propagate correctly to uvicorn's logger instead of being swallowed
- Two `email.py` bug fixes backported: `inbox_id` uses the full `AGENTMAIL_FROM` address; send endpoint corrected to `/messages/send`
- Inline `NOTE` comments added to `db.py`, `worker.py`, and `email.py` for operational clarity

### DB performance + Celery retry resilience (S-D)
- **Migration `0011_performance_indexes`** — adds `runs.retry_count INT DEFAULT 0`; new indexes on `runs(workspace_id, created_at DESC)`, `runs(status)`, `runs(graph_id, created_at DESC)`, `audit_log`, and `schedules`
- **Celery retry with backoff** — `enqueue_graph` now has `max_retries=3` with 30/60/120 s exponential backoff for transient DB/Redis failures
- **Run status lifecycle** gains `retrying` and `dead` states; Runs page shows **DEAD** and **RETRY N** badges; status filter adds Dead/Retrying options

### Runs page bulk-delete (Polish)
- Checkbox per row, select-all header checkbox, "Delete selected (N)" button using `POST /api/runs/bulk-delete`; checked rows highlighted in purple
- Ruff `--fix` cleanup: removed unused imports across 8 files

### Test coverage expansion (P2-20)
- `tests/test_permissions.py` — 26 tests covering `_check_admin`, token scope hierarchy, role guards, per-flow access, workspace resolution
- `tests/test_executor_failures.py` — 26 tests covering abort/continue/retry failure modes, condition branching, scheduler lock Lua helpers
- `tests/test_webhook_ratelimit.py` — 13 tests covering rate-limit pipeline logic, Redis fail-open, login brute-force lockout/clear
- `tests/integration/test_e2e_playwright.py` — Playwright E2E: login, dashboard, canvas create/save/run, logout (auto-skipped unless `HIVERUNR_BASE_URL` set)
- Total unit suite: 118 tests, all green

### Responsive & accessibility overhaul (P2-21 / P3-22 / P3-23)
- **Admin pages** — hamburger toggle + sidebar slide-in overlay (`≤1024px`); `useFocusTrap` hook; all modals get `role="dialog" aria-modal="true"`; icon buttons get `aria-label`; nav gets `role="navigation"` + keyboard navigation; Runs split-pane stacks on mobile; Credentials / Schedules / Audit Log tables convert to mobile card lists via `td::before { content:attr(data-label) }`
- **Canvas** — topbar collapses to icon-only at `≤768px`; sidebar becomes off-canvas overlay with hamburger; config panel hides on mobile; all modals get `role="dialog" aria-modal="true" aria-label="..."`; overlay wrappers `aria-hidden="true"`

### Canvas keyboard shortcuts & minimap (P3-24 / P3-25)
- **Shortcuts** — `Ctrl+S` save, `Ctrl+Z` undo, `Ctrl+Y`/`Ctrl+Shift+Z` redo, `Escape` deselect/close, `?` toggle cheatsheet; `kbRef = useRef({})` pattern prevents stale closures; `ShortcutsModal` with 4 sections / 15 entries; admin has its own `AdminShortcutsModal`
- **Minimap** — `<MiniMap>` pannable + zoomable with styled colours; toggle via topbar 🗺 button (desktop) and MoreMenu (mobile)

### Canvas search (P4-26)
- `Ctrl+F` floating `NodeSearchBar` with text filter + group chips; jump-to-node centres viewport via `setCenter`; 🔍 topbar button + MoreMenu item

### Run replay with payload override (P4-27)
- `GET /api/runs/{id}/payload` returns the original trigger payload
- `POST /api/runs/{id}/replay` accepts optional `{payload}` body to override
- `ReplayEditModal` pre-filled with the original payload in both the canvas run inspector and the admin Logs page
- Audit log records `payload_overridden` flag

### Flow templates gallery (P4-28)
- `app/routers/templates.py` — `GET /api/templates` and `GET /api/templates/{slug}`; 9 bundled JSON templates in `app/templates/`
- Canvas OpenModal gains a "Start from template" tab with category chips and 2-column cards; selecting a template calls the existing import endpoint

### Webhook trigger improvements (P4-29)
- **HMAC-SHA256 signature verification** — configurable shared secret; verifies `X-Hub-Signature-256` header (same convention as GitHub webhooks); rejects unsigned requests when a secret is set
- **Allowed-origins CORS** — configurable per-webhook origin allowlist; `OPTIONS` preflight handler added
- `WebhookUrlPanel` in NodeEditorModal with copy button; `secret` and `allowed_origins` fields added to NODE_DEFS

### Sticky note enhancements (P4-30)
- `NOTE_COLORS` palette: amber, blue, green, purple, red, slate (6 options)
- `StickyNote` component applies colour and `minWidth`/`minHeight` dynamically from config
- NODE_DEFS gains colour select, width, and height fields; hint panel shows inline colour swatches
- `zIndex: -1` set in all 4 node-load paths so notes always render behind other nodes

### New node types (P5)
- **`action.redis`** — GET/SET/DEL/LPUSH/RPOP/LRANGE/INCR/DECR/EXPIRE/TTL/EXISTS/KEYS/HGET/HSET/HDEL/HGETALL/SADD/SMEMBERS/SREM/PUBLISH operations; credential: `url` or `host`/`port`/`password`/`db`; useful for caching, counters, and cross-flow signalling
- **`action.graphql`** — GraphQL query/mutation via httpx; credential: endpoint + optional `Authorization` token + extra headers; template rendering in `query` and `variables_json`; output: `data`, `errors[]`, `has_errors`, `status_code`
- **`action.pdf`** — generate a PDF from an HTML template using xhtml2pdf (optional dep, gracefully disabled if absent); auto-wraps HTML fragments; output: `pdf_bytes` (base64), `size_bytes`, `filename`
- **`trigger.rss`** — poll an RSS 2.0 or Atom 1.0 feed using stdlib only (`xml.etree`, `urllib`); sliding `lookback_minutes` window; Python `filter_expression` (use `entry`); output: `entries[]`, `count`, `feed_title`, first-entry shortcuts
- **`action.airtable`** — Airtable REST API via httpx; credential: `api_key` (PAT) + `base_id`; operations: list_records, search, get_record, create_record, update_record, upsert_record, delete_record; auto-pagination on list/search; output: `records[]`, `record`, `id`, `deleted`

### Webhook rate-limit configuration UI (P6-36)
- Rate-limit config moved from compile-time constants to the `app_settings` KV store (live-readable via `get_ratelimit_policy()`)
- `GET /api/settings/ratelimit` returns current policy (`limit`, `window`) + live per-token Redis hit counters
- `PUT /api/settings/ratelimit` persists new values; `WEBHOOK_RATE_LIMIT` / `WEBHOOK_RATE_WINDOW` env vars remain as initial defaults
- **Rate Limits card** on the admin Settings page: editable limit + window inputs, Save button, Refresh button, live counter table per active token; `limit=0` disables checking

### Upgrade notes
- Run `docker compose pull && docker compose up -d --build`
- Apply pending Alembic migration: `docker compose exec api alembic upgrade head`
  - Migration `0011` adds `runs.retry_count` and performance indexes — safe to run against live data
- New **optional** env vars:
  - `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` — enable GitHub OAuth for credentials
  - `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` — enable Google OAuth for credentials
  - `NOTION_CLIENT_ID` / `NOTION_CLIENT_SECRET` — enable Notion OAuth for credentials
  - `WEBHOOK_RATE_LIMIT` / `WEBHOOK_RATE_WINDOW` — initial defaults for the rate-limit policy (can now be overridden at runtime via the Settings UI)
- xhtml2pdf (`action.pdf` node) is an optional dependency — install with `pip install xhtml2pdf` inside the container only if needed; the node gracefully disables itself if the library is absent
- boto3 remains required for `action.s3`; all other new nodes use stdlib or httpx (already a dependency)

---

## [0.1.0] — 2026-04-15 — First versioned release

This release consolidates all work from the initial commit through the P1 sprint series into the first tagged version of HiveRunr.

### Workspace multi-tenancy (W-series)
- **Workspace foundation** — `workspaces` + `workspace_members` tables; full CRUD API; default workspace seeded for existing installs
- **Scoped graphs + runs** — `workspace_id` FK on `graph_workflows` + `runs`; `_resolve_workspace()` helper (header → cookie → first workspace → default); canvas sends `X-Workspace-Id` header
- **Scoped credentials, schedules, tokens** — `workspace_id` FK on `credentials`, `schedules`, `api_tokens`; executor only loads the correct workspace's secrets at run time
- **Workspace management UI** — `WorkspacesPage` in admin.html: rename, member table with role dropdowns, super-admin all-workspaces view with create + delete
- **Self-serve onboarding** — `ALLOW_SIGNUP` gate; `POST /api/auth/signup` + `signup.html`; subdomain routing (`SUBDOMAIN_ROUTING` + `APP_DOMAIN`); plan limits + usage endpoint + progress bars in UI

### Security & reliability hardening (P0)
- API key fail-closed: disabled when unset, loud warning for `dev_api_key` default
- `is_secure_context()` drives `secure=True` on all session cookies when `APP_URL` starts with `https://`
- Startup exceptions logged instead of silently swallowed
- `GET /api/runs/stats` server-side aggregates replace fragile `?page_size=200` calls on Dashboard and Metrics pages

### Canvas improvements (P1-editor)
- **Dirty-state indicator + autosave** — amber "● Unsaved" badge; 30 s autosave timer resets on each edit; "✓ Saved" timestamp tooltip; node IDs upgraded to RFC 4122 v4 UUIDs
- **Node test button** — `POST /api/graphs/{id}/nodes/{node_id}/test`; collapsible Test panel with JSON input + pin-output; workspace credential isolation fixed
- **Version diff / restore** — `HistoryModal` two-pane layout; colour-coded `+`/`−`/`~`/`=` diff vs current; defaults to Diff tab; restore reloads canvas in-place
- **Flow import / export** — `GET /api/graphs/{id}/export` returns self-contained JSON bundle (credential slot names only, no secrets); `POST /api/graphs/import` creates graph in workspace with audit log entry

### New node types (P1-nodes)
- **`trigger.email`** — IMAP poller using stdlib `imaplib`; configurable search criteria, Python filter expression, mark-as-read; outputs `emails[]` list + first-email shortcuts
- **`action.postgres`** — SQL Query node; PostgreSQL (psycopg2), MySQL (pymysql), SQLite (stdlib); supports DSN string or individual host/port fields; parameterised queries; outputs `rows[]`, `count`, `row`, `columns`, `affected`
- **`action.s3`** — S3 Storage node via boto3; operations: get/put/list/delete/presigned_url/head/copy; compatible with AWS S3, MinIO, Cloudflare R2, Backblaze B4
- **`trigger.file_watch`** — polls local filesystem or SFTP for recently-modified files; glob pattern, `lookback_minutes` sliding window, `min_age_seconds` write-guard, recursive scan

### Credential UX (P1-credentials)
- **Test connection button** — `POST /api/credentials/{id}/test`; auto-detects type (SMTP, SFTP, SSH, IMAP, PostgreSQL/MySQL/SQLite, S3/AWS, Telegram, OpenAI); returns `{ok, message, type, latency_ms}`; inline green/red pill result in admin UI

### Upgrade notes
- Run `docker compose pull && docker compose up -d --build` to get the new image
- Apply pending Alembic migrations: `docker compose exec api alembic upgrade head`
  - Migrations `0008` through `0010` add workspace tables and scope FKs; they include default-workspace backfills so existing data is preserved
- New env vars (all optional, safe to omit):
  - `ALLOW_SIGNUP` — enable public self-serve signup (default: off)
  - `SUBDOMAIN_ROUTING` + `APP_DOMAIN` — map `<slug>.domain` to workspaces
  - `APP_TIMEZONE` — server timezone for scheduler display (auto-detected if unset)
- boto3 is now a required dependency (previously commented out in `requirements.txt`); the Docker image build handles this automatically

---

## [Pre-0.1 Archive] — 2026-04-07 — Sprint 4: UX polish — duplicate flow, version preview, cron validation

### Duplicate/clone flow (#7)
- New `POST /api/graphs/{id}/duplicate` endpoint — server-side clone with smart naming: appends "(copy)", "(copy 2)", etc. until a unique name is found; replaces the previous client-side GET+POST workaround in the dashboard

### Version preview (#8)
- New `GET /api/graphs/{id}/versions/{vid}` endpoint returns full `graph_data` for any stored version without altering the live graph
- Version History modal now shows a side-by-side preview panel: click 👁 on any version to see its node list (type + label), edge count, optional note, and collapsible raw JSON diff — all before committing to a restore
- The "Restore" action is available directly from the preview panel for a single-click workflow

### Cron validation + next-run preview (#9)
- New `GET /api/schedules/next-run?cron=&timezone=&count=` endpoint uses APScheduler's own `CronTrigger.from_crontab()` for validation — same parser the scheduler uses, so the preview is always accurate
- **CronBuilder** now shows the next two upcoming fire times in green below the expression, or a red "⚠ invalid" error for bad expressions; updates debounced at 500 ms while typing in expression mode
- **Schedules table** gains a "Next run" column — each row fetches its own next fire time on render; paused schedules show "paused" rather than a date

---

## [Unreleased] — 2026-04-07 — Sprint 3: API token scoping + session cleanup

### API token expiry + permission scoping (#3)
- New columns `scope` (TEXT, default `manage`) and `expires_at` (TIMESTAMPTZ, nullable) on `api_tokens` — Alembic migration `0002` with `IF NOT EXISTS` guards; backwards-compatible (existing tokens inherit `manage` scope and no expiry)
- Three scopes in ascending order — **read** (GET only), **run** (read + trigger/cancel/replay runs), **manage** (full API access matching previous behaviour)
- `get_api_token_by_hash()` now checks `expires_at > NOW()` in SQL — expired tokens return `None` and yield HTTP 401
- New helpers in `deps.py`: `_require_run_scope()` and `_require_manage_scope()` enforce scope on state-changing endpoints; session-cookie users are never affected
- Scope applied across routers: delete/clear/trim runs → `manage`; cancel/replay/trigger runs → `run`; workflow toggle → `manage`; workflow run → `run`
- `POST /api/tokens` now accepts `scope` and `expires_days` (optional; `None` = never expires)
- Settings UI — token form gains a scope dropdown and optional expiry-in-days field; token table shows Scope badge, Expires column; reveal modal shows scope + expiry + preferred `Authorization: Bearer` usage hint
- Also fixes maturity item #18: Settings page now documents `Authorization: Bearer` as the preferred method

### Session cleanup nightly job (#5)
- `purge_expired_sessions()` was defined but never called; now wired into both the HA leader scheduler and the standalone fallback as a `CronTrigger(hour=2, minute=0)` job (fires at 02:00 server time every night)

---

## [Unreleased] — 2026-04-07 — Sprint 2: Run log pagination + backend filtering

### Run log pagination + backend filtering (#6)
- `list_runs()` in `db.py` now accepts `page`, `page_size` (max 200), `status`, `flow_id`, and `q` parameters; returns `{runs, total, page, pages}` instead of a bare array
- `GET /api/runs` router updated with typed `Query` params: `?page=`, `?page_size=`, `?status=`, `?flow_id=`, `?q=` — all optional, defaults to page 1 × 50 rows
- Search (`?q=`) matches against flow name (ILIKE), task_id (ILIKE), or exact run ID
- Frontend **Run Logs** panel replaced client-side `.filter()` with server-driven filtering: search field triggers a fresh API call on Enter / blur, status dropdown fires immediately, Prev/Next pagination controls appear when there is more than one page
- Dashboard and Metrics call sites updated to use `?page_size=200` and extract `.runs` from the response (backward-compatible `?? r` fallback)

---

## [Unreleased] — 2026-04-07 — Sprint 1: Cancel flows + login brute-force protection

### Cancel running flows
- New endpoint `POST /api/runs/{id}/cancel` — revokes the Celery task with `terminate=True` (sends SIGTERM to the worker process) and marks the run as `cancelled` in the database
- Only valid for runs in `queued` or `running` state; returns HTTP 400 for already-finished runs
- `_sync_stuck_runs` now correctly marks Celery-revoked tasks as `cancelled` instead of `failed`
- The Cancel button already existed in the Run Logs UI — it now works end-to-end

### Login brute-force protection
- `POST /api/auth/login` now tracks failed attempts per client IP in Redis
- After **5 consecutive failures** the IP is locked out for **15 minutes**; the response is HTTP 429 with the remaining wait time in the message
- A successful login immediately clears the failure counter
- Uses `X-Forwarded-For` when present (Caddy proxy sets this) so the real client IP is tracked rather than the proxy address
- Fails open if Redis is unavailable — logins still work, protection is simply suspended

---

## [Unreleased] — 2026-04-07 — Production hardening + HA scheduler (P3)

### Production deployment profile
- **Non-root Docker user** — `Dockerfile` now creates a `hiverunr` user (UID 1001) and switches to it before the `CMD`; the process can no longer write to the image filesystem or escalate privileges if a dependency is compromised
- **`docker-compose.prod.yml` overlay** — merge on top of the default compose file to get a production-safe stack:
  - API runs `uvicorn --workers 2` (no `--reload`)
  - Source-code volume mounts removed — code is baked into the image at build time
  - CPU + memory resource limits on all services (api: 1 CPU / 512 MB, worker: 2 CPU / 1 GB, scheduler/flower: 0.25 CPU / 128 MB)
  - `restart: unless-stopped` on all services
  - Usage: `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`

### HA scheduler with leader election
- **Redis distributed lock** (`SET NX PX`) prevents duplicate job firing when multiple `scheduler` replicas run side-by-side
- Each replica generates a unique instance ID on startup; only the replica that holds the lock executes jobs — others sit in standby and poll every `SCHEDULER_STANDBY_POLL_S` seconds (default 10 s)
- The leader atomically refreshes its lock TTL every `SCHEDULER_LOCK_REFRESH_S` seconds (default 15 s) using a Lua script, so a stale/dead leader's lock expires within `SCHEDULER_LOCK_TTL_MS` (default 45 s) and a standby takes over
- Lock release uses a Lua compare-and-delete so a slow process can never accidentally release a lock already claimed by a new leader
- **Graceful fallback** — if Redis is unreachable at startup the scheduler falls back to the previous single-instance behaviour with no HA; existing deployments are unaffected
- Tunable via env vars: `SCHEDULER_LOCK_TTL_MS`, `SCHEDULER_LOCK_REFRESH_S`, `SCHEDULER_STANDBY_POLL_S`

---

## [Unreleased] — 2026-04-02 — Security hardening (Critical fixes)

### Error handling
- **Replaced all 15 bare `except:` clauses** across node handler files with specific exception types (`json.JSONDecodeError`, `ValueError`, `TypeError`) — prevents accidental swallowing of `KeyboardInterrupt`, `SystemExit`, and other non-error exceptions, and makes failures easier to trace in logs
- Files updated: `action_http_request.py`, `action_notion.py`, `action_github.py`, `action_call_graph.py`, `action_google_sheets.py`

### Authentication
- **`Authorization: Bearer <token>` header** is now the recommended and highest-priority authentication method for API clients — safer than query parameters because it never appears in server access logs or browser history
- Legacy `x-api-token` / `x-admin-token` headers continue to work unchanged
- `?token=` query parameter is still accepted for backwards-compatibility but now emits a `WARNING` log line on every use with the request path, making it easy to find and migrate callers
- Logic extracted into a standalone `_extract_raw_token()` helper in `deps.py` for clarity and future testability

---

## [Unreleased] — 2026-04-02 — Alembic migrations (P3)

### Database schema management
- **Alembic** replaces the hand-rolled `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE ADD COLUMN IF NOT EXISTS` block in `init_db()` with proper versioned migrations under `migrations/`
- `migrations/versions/0001_initial_schema.py` — initial migration capturing the full v12 schema; uses `IF NOT EXISTS` throughout so it is safe to run against a database that was already created by the legacy `init_db()`
- `app/core/db.py` — new `run_migrations()` function calls `alembic upgrade head` via the Python API at startup; `init_db()` is now a one-line wrapper that calls `run_migrations()` for backwards compatibility; the original implementation is preserved as `_init_db_legacy()` for reference
- All three process entry points (`main.py`, `worker.py`, `scheduler.py`) continue to call `init_db()` unchanged — they transparently get Alembic
- `alembic.ini` + `migrations/env.py` configured to read `DATABASE_URL` from the environment — no credentials in source control
- Future schema changes: add a new file in `migrations/versions/` with `alembic revision --autogenerate -m "description"` and deploy as usual
- `alembic>=1.13.0` added to `requirements.txt`

---

## [Unreleased] — 2026-04-02 — External secrets provider (P3)

### External secrets provider
- `app/core/secrets.py` — lightweight adapter that fetches secrets from an external provider at startup and merges them into `os.environ`; existing env vars always take precedence so local `.env` overrides keep working
- **AWS Secrets Manager** (`SECRETS_PROVIDER=aws`): fetches a JSON secret by `AWS_SECRET_NAME`; credentials resolved automatically via IAM role, `~/.aws`, or standard AWS env vars; requires `boto3` (optional, not in default `requirements.txt`)
- **HashiCorp Vault KV v2** (`SECRETS_PROVIDER=vault`): reads from `VAULT_SECRET_PATH` (default `secret/data/hiverunr`) using either a static `VAULT_TOKEN` or AppRole (`VAULT_ROLE_ID` + `VAULT_SECRET_ID`); uses `httpx` which is already a HiveRunr dependency — no extra package needed
- `load_secrets()` wired into `app/main.py`, `app/worker.py`, and `app/scheduler.py` before any env-var reads — covers all three process entry points
- Both providers fail gracefully (log error, continue with env vars) so a provider outage never prevents the app from starting
- `.env.example` extended with all new provider variables and inline comments

---

## [Unreleased] — 2026-04-02 — SMTP fix + Observability

### SMTP STARTTLS / SSL fix
- Extracted `app/core/smtp.py` — single `send_message()` helper that auto-selects the connection mode by port: 587 → STARTTLS, 465 → implicit TLS (SMTP_SSL), 25/other → plain
- `action_send_email.py` and `worker.py` both use the shared helper; inline `smtplib.SMTP_SSL` hardcoding removed
- Default port changed from 465 to 587 (matching `.env.example` and the vast majority of modern providers)
- `.env.example` updated with a comment explaining each port's connection mode

### Observability: Prometheus metrics + structured JSON logging
- `app/observability.py` — single module housing all observability concerns
- **Structured logging**: `configure_logging()` replaces the root handler with a JSON formatter (`python-json-logger`); every log line is a single parseable JSON object with `service`, `level`, `name`, `message`, and timestamp fields; falls back to plain logging if the library is absent
- **HTTP metrics** via `PrometheusMiddleware` (Starlette `BaseHTTPMiddleware`): tracks `hiverunr_http_requests_total` (counter, labels: method / path template / status_code) and `hiverunr_http_request_duration_seconds` (histogram); path is normalised to the route template to prevent per-ID cardinality explosion
- **Run-count metrics** via `_RunMetricsCollector` (custom Prometheus collector): queries PostgreSQL on each scrape to expose `hiverunr_runs_total{status}` — avoids multi-process counter sync issues between the API and Celery worker processes
- `/metrics` endpoint added (auth-gated) — returns standard Prometheus text exposition
- `prometheus_client>=0.20.0` and `python-json-logger>=2.0.7` added to `requirements.txt`

---

## [Unreleased] — 2026-04-02 — Codebase refactor

### Router / services split
- `app/main.py` reduced from ~1100 lines to ~130 lines — now contains only app wiring, static mounts, page routes, health, and startup lifecycle
- `app/deps.py` — shared auth guards (`_check_admin`, `_require_writer`, `_require_owner`, `_auth_redirect`) extracted into one place
- `app/seeds.py` — example graph seed data and `seed_example_graphs()` function extracted from main
- `app/routers/auth.py` — auth, user management, and API token endpoints
- `app/routers/graphs.py` — graph CRUD, graph versions, graph-run endpoint; helpers `_graph_with_data` and `_sync_cron_triggers` co-located
- `app/routers/runs.py` — run list/delete/trim/replay and `_sync_stuck_runs` reconciliation logic
- `app/routers/schedules.py` — schedule CRUD + toggle
- `app/routers/credentials.py` — credential CRUD
- `app/routers/webhooks.py` — webhook trigger + per-token Redis rate limiting
- `app/routers/admin.py` — system status, metrics, run logs, admin reset, maintenance, node registry, scripts, and workflow templates
- All 53 unit tests pass; ruff reports zero violations across the new files

---

## [v12] — 2026-04-01 — Auth · Encryption · Security Hardening

### Session-based authentication
- Replaced token-in-URL auth with session cookies (`hr_session`, 30-day rolling window, SHA-256 hash stored in DB)
- First-run setup wizard at `/setup` — creates the owner account before any other route is accessible
- Login page at `/login` with username + password; redirects preserve the intended destination via `?next=`
- All protected routes (`/`, `/admin`, `/canvas`, `/docs`, `/flower/*`) redirect to `/login` if unauthenticated

### Role system
- Three roles: `owner` > `admin` > `viewer`
- Viewer role is read-only across all pages (no create/edit/run/delete)
- Role badge and user avatar in sidebar footer
- Role documentation card on the Users page

### User management
- Owner-only Users page: create users, change roles, reset passwords, delete users
- Inline role-change dropdown; one-time password reset modal

### API tokens
- Owners generate named API tokens from Settings (replaces `ADMIN_TOKEN` env var)
- Tokens have `hr_` prefix, stored as SHA-256 hashes — shown only once at creation
- Accepted via `x-api-token` header for CI/CD and service-to-service calls

### Credential encryption-at-rest
- All credentials now encrypted using **Fernet** (AES-128-CBC + HMAC-SHA256) via the `cryptography` library
- `SECRET_KEY` env var holds the master key; `setup.sh` auto-generates a unique key on first install
- Transparent migration: existing plaintext credentials are read normally and re-encrypted on next save
- Credentials page shows 🔒 green badge when `SECRET_KEY` is set, ⚠️ amber banner when it is not
- `encryption_configured` flag exposed in `/api/auth/status`

### Flower and API docs protected
- `/flower/*` gated via Caddy `forward_auth` calling `/api/auth/check` — unauthenticated requests redirect to `/login`
- `/docs`, `/redoc`, `/openapi.json` replaced with auth-gated equivalents (FastAPI auto-routes disabled)

### setup.sh replaces bootstrap.sh
- `bootstrap.sh` removed — it was 10k lines and substantially out of date with the codebase
- New `setup.sh` (35 lines): copies `.env.example` → `.env` and generates a unique `SECRET_KEY`
- Quick Start is now: `git clone` → `bash setup.sh` → `docker compose up -d --build`

### CI pipeline + unit tests
- `.github/workflows/ci.yml` with four jobs: **lint** (ruff), **audit** (pip-audit), **test** (pytest), **build** (docker build), and a non-blocking **scan** (Trivy CRITICAL/HIGH CVEs)
- Integration smoke test in `tests/integration/test_smoke.py` — auto-skipped unless `HIVERUNR_BASE_URL` is set; runs as a separate CI job on push to main (spins up docker compose, waits for health, exercises auth → graph create → run → trace assertions)
- 53 unit tests across `tests/test_executor.py`, `tests/test_crypto.py`, `tests/test_run_script.py`, `tests/test_utils.py`
- `pyproject.toml` with ruff config (select E/F/W/I/UP, ignore E501/E402) and pytest config (`pythonpath = ["."]`)
- pyright omitted for now — too noisy without full stub coverage; tracked as future P2 item
- `/api/admin/reload_nodes` confirmed working — hot-reloads `app/nodes/custom/` without restart

### Run Script node — feature flag + audit logging
- `action.run_script` is now **disabled by default** — set `ENABLE_RUN_SCRIPT=true` in `.env` to allow execution
- Every execution writes two audit log entries (before and after) to the `audit` Python logger at `WARNING` level, capturing a SHA-256 hash and 120-character preview of the script
- Run log messages also include the audit entry so it appears inline in run traces
- Canvas warning boxes replaced with red ⚠️ danger banners explaining the risk and the feature flag
- `.env.example` documents `ENABLE_RUN_SCRIPT=false` with a threat model note

### Housekeeping — HiveRunr rename complete
- All remaining `automations`/`auto` DSN fallbacks replaced with `hiverunr` across `db.py`, `.env.example`, workflow scripts
- Health check User-Agent updated to `hiverunr-health-check/1.0`
- Added HiveRunr favicon (`app/static/favicon.svg` — purple hexagon + lightning bolt) served on all pages and `/favicon.ico`

### Bug fixes
- Canvas black screen: removed stale `getToken()` call left over from auth migration
- Note nodes (`type:"note"`) no longer crash graph execution — skipped silently by the executor
- Login redirect now preserves destination via `?next=` (previously always sent to `/` after login)
- Removed false "stored encrypted" claim from Credentials UI copy

### Docs / config
- README rewritten: auth model, roles, API tokens, credential encryption, setup flow
- `ADMIN_TOKEN` removed from `.env.example` and all documentation
- `CHANGELOG`, `README`, and `.env.example` aligned with actual codebase behaviour

---

## [v11] — 2026-03-26 — Modular Nodes · HiveRunr Brand · Run Logs · URL Persistence

### Platform rename
- Project renamed from "Automations" to **HiveRunr**
- All UI titles, email notifications, and API docs updated to reflect the new name
- Flow URLs now use brand-consistent slugs: `#flow-a3f2e1c9` instead of `#graph-42`

### Modular node filesystem
- All 23 node types extracted from `executor.py` into individual files under `app/nodes/`
- Auto-discovering registry in `app/nodes/__init__.py` — add a file, it's available instantly
- Shared `_render()` template helper in `app/nodes/_utils.py`
- `app/nodes/custom/` — hot-loadable directory; drop a `.py` file and call `POST /api/admin/reload_nodes`, no restart needed
- `executor.py` reduced to ~200 lines of pure orchestration

### New nodes
- `action.merge` — merges outputs from multiple upstream nodes (modes: `dict`, `all`, `first`)
- `action.github` — GitHub API integration (issues, PRs, releases)
- `action.google_sheets` — read/write Google Sheets rows
- `action.notion` — create/update Notion pages

### Continue-on-error
- Per-node `fail_mode` setting: `abort` (default) or `continue`
- In `continue` mode, errors are stored in context and the flow keeps running
- Canvas shows a warning when `continue` mode is selected

### Run replay
- `POST /api/runs/{id}/replay` re-enqueues a run using its original payload
- ▶ Replay button in the dashboard

### Webhook rate limiting
- Redis token-bucket rate limiting per webhook token
- Configurable via `WEBHOOK_RATE_LIMIT` and `WEBHOOK_RATE_WINDOW` env vars

### Run Logs page (rebuilt)
- Previous file-based log viewer replaced with a DB-backed run trace viewer
- Per-node execution trace: status, duration, retry count, collapsible input/output/error inspector
- Filterable by status, searchable by flow name or run ID

### URL state persistence
- Admin dashboard: hash-based routing — `#dashboard`, `#logs`, `#metrics`, etc. — survives refresh and browser back/forward
- Canvas: open flow is reflected in the URL (`#flow-{slug}`), restored on refresh

### Flow slugs
- Each flow gets a unique 8-character hex slug on creation (e.g. `a3f2e1c9`)
- `GET /api/graphs/by-slug/{slug}` endpoint for slug-based lookup
- Automatic migration backfills slugs for existing flows on first startup

### Bug fixes
- SFTP `list` operation: fixed `module 'paramiko' has no attribute 'S_ISDIR'` — corrected to `stat.S_ISDIR` from Python stdlib
- Metrics/Dashboard: flows now show their actual name instead of `graph #12` — fixed via `LEFT JOIN graph_workflows` in `list_runs()`

---

## [v10] — 2026-03-25 — Integration Nodes · Live Data Inspector · Flow Templates

### New nodes
- `action.github` — GitHub API (issues, PRs, releases)
- `action.google_sheets` — Google Sheets read/write
- `action.notion` — Notion page creation/update

### Live data inspector
- "🔬 Inspect run…" dropdown in the canvas topbar
- Select any past run to overlay per-node input and output directly on the config panel
- Shows duration, attempt count, and truncation warning for large payloads

### Node input in traces
- Each trace record now stores the node's input alongside its output
- Inputs larger than 2000 characters are stored as a `__truncated` marker

### Flow templates
- `GET /api/templates` — lists available templates
- `POST /api/templates/{id}/use` — instantiates a template as a new flow
- Templates UI page in the admin dashboard with category grouping and tag badges
- Six built-in templates: Daily Health Check, GitHub Issue → Slack, Notion Daily Log, Sheets → Slack Report, LLM Summariser, Webhook → Notion

---

## [v9] — 2026-03-25 — True If/Else Branching · Run Output Viewer · Failure Notifications

### True If/Else branching
- The Condition node now genuinely branches — nodes on the un-taken handle are skipped
- BFS from each handle computes which nodes belong to each branch
- Nodes reachable from both handles (convergence points) always execute
- Skipped nodes appear in the trace with `status: "skipped"` for visibility

### Run output viewer
- Expanding a run in the dashboard now shows its output or error inline
- Script runs show full `stdout` in a monospace box
- Fixed "Invalid Date" in the Started column

### Failure notifications
- `_notify_failure()` helper in `worker.py`
- Sends Slack message and/or email when any run fails
- Configurable via `NOTIFY_SLACK_WEBHOOK` and `NOTIFY_EMAIL` env vars

---

## [v8] — 2026-03-24 — Sub-flows · Slack Node · Export/Import · Edge Labels · Pre-run Validation

### Sub-flow composition
- `action.call_graph` — invoke another flow and receive its output as a node result
- Circular dependency detection prevents infinite loops

### Slack node
- `action.slack` — post messages to Slack via incoming webhook
- Supports templated message body

### Flow export/import
- Export any flow as a JSON file from the canvas toolbar
- Import JSON to create a new flow — nodes and edges fully restored

### Edge labels
- Click any edge to add a label (shown on the canvas)
- Labels are saved with the flow

### Pre-run validation
- "▶ Validate" button checks for disconnected nodes, missing required fields, and invalid configs before running
- Validation issues shown in a panel with jump-to-node links

### Auto-layout
- One-click Dagre-based automatic graph layout

---

## [v7] — 2026-03-24 — SSH/SFTP · Loop Node · Credentials Store · Undo/Redo

### SSH and SFTP nodes
- `action.ssh` — execute commands on remote servers over SSH
- `action.sftp` — upload, download, list files over SFTP
- Both nodes support credential store references

### Loop node
- `action.loop` — iterate over an array, running downstream nodes once per item
- Loop context available in each iteration as `{{loop.item}}` and `{{loop.index}}`

### Credentials store
- Encrypted credential storage in the database
- Credentials panel in the admin UI — add/edit/delete credentials by name and type
- Nodes can reference credentials by name via `{{cred.name}}`

### Undo/redo
- Full undo/redo history in the canvas (Ctrl+Z / Ctrl+Shift+Z)
- History is reset when a new flow is loaded

### Node disable/enable
- Toggle individual nodes off without deleting them
- Disabled nodes are skipped during execution and shown greyed-out on the canvas

---

## [v6] — 2026-03-23 — LLM Node · Telegram Node · Script Manager · Version History

### LLM call node
- `action.llm_call` — OpenAI chat completion
- Configurable model, system prompt, and user prompt with `{{variable}}` templating

### Telegram node
- `action.telegram` — send messages to a Telegram chat via bot token

### Script manager
- Scripts page in the admin UI — create, edit, and delete Python scripts
- Scripts are executed by `action.run_script` nodes

### Version history
- Save named snapshots of any flow from the canvas toolbar
- Restore any previous version with one click
- Version list shows timestamp and optional note

---

## [v5] — 2026-03-23 — Metrics Dashboard · Retry Policy · Filter Node · Set Variable Node

### Metrics dashboard
- Run volume chart (7-day bar chart, success/failure split)
- Top failing flows
- Recent runs table
- Key stats: total runs, success rate, active runs, avg duration

### Retry policy
- Per-node retry configuration: max attempts and delay between retries
- Retry state visible in the run trace

### Filter node
- `action.filter` — evaluates a condition; stops flow execution if false

### Set variable node
- `action.set_variable` — stores a value in flow context for use by downstream nodes

---

## [v4] — 2026-03-22 — Canvas Flow Editor · React Flow · Graph Persistence

### Visual canvas editor
- Full React Flow v11 integration
- Drag-and-drop node placement, edge drawing, node deletion
- Flows saved to PostgreSQL as JSON

### Node types (initial)
- `trigger.manual`, `trigger.webhook`, `trigger.cron`
- `action.http_request`, `action.transform`, `action.condition`
- `action.log`, `action.delay`, `action.run_script`, `action.send_email`

### Graph API
- `GET/POST /api/graphs` — list and create flows
- `GET/PUT/DELETE /api/graphs/{id}` — read, update, delete a flow
- `POST /api/graphs/{id}/run` — trigger a flow run

---

## [v3] — 2026-03-21 — Admin UI · Schedules · Log Viewer

### Admin UI
- Single-page React admin dashboard
- Workflow enable/disable toggle
- Manual workflow trigger
- Recent runs table with cancel and delete

### Schedules
- Cron schedule manager with timezone support
- DB-driven scheduler (`app/scheduler.py`) polls for due schedules and enqueues tasks
- `next_run_at` calculated and stored after each enqueue

### Log viewer
- Per-run log files written to `runlogs/`
- Log list + viewer in the admin UI

---

## [v2] — 2026-03-20 — PostgreSQL · Run History · Celery Result Backend

### PostgreSQL integration
- Replaced in-memory state with PostgreSQL
- `runs` table stores task ID, status, result, timestamps
- `workflows` table stores enabled/disabled state

### Run history
- All runs persisted — survives worker restarts
- API endpoints to list, cancel, and delete runs

### Celery result backend
- Redis configured as both broker and result backend

---

## [v1] — 2026-03-19 — Initial Release

### Foundation
- FastAPI API server with `/run/{workflow}` trigger endpoint
- Celery + Redis task queue
- Example `health_check` and `daily_summary` workflows
- `docker-compose.yml` with Caddy reverse proxy
- Bootstrap script generates all files from scratch
- Flower worker monitor at `/flower/`
