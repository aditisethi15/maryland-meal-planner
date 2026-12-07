# Maryland Meal Planner

Maryland Meal Planner helps University of Maryland students plan meals from real dining hall menus. An LLM agent suggests a plan, and ordinary Python code checks it against the student's nutrition targets, allergens and diet before it can be marked **verified**.

> **Allergy warning:** This is a class project, not medical advice. "Verified" means a plan passed our checks using saved UMD data. It doesn't guarantee that food is allergen-free. Check with dining hall staff if you have an allergy.

## Team Members

- Aditi Sethi
- Kaavya Radhakrishnan

## Problem

UMD posts dining hall menus and nutrition labels online, but planning a day of meals still means comparing hundreds of items across three halls. Students also have to add up nutrition and check every label for allergens. This is hardest for students with allergies, dietary restrictions or specific nutrition goals.

An LLM can turn a request like "high protein, and I'm at South Campus for lunch" into a meal plan. But it can also invent menu items, add numbers incorrectly or miss an allergen. Our system lets the LLM choose food, while separate code checks the rules.

## Features

Users can:

- Create an account, log in and log out.
- Set calorie, protein, carb and fat targets.
- Save allergens and dietary restrictions, including vegan, vegetarian, halal, no pork and no alcohol.
- Browse menus by date, dining hall and meal, with nutrition and allergen information, and filter them by dietary tag.
- Request a full-day or single-meal plan and describe their preferences in plain English.
- See whether a plan passed every check, what problems remain, and which earlier attempts were rejected and why.
- View past plans.
- Save favorite foods, which the AI agent can look up when planning.
- Log menu items or a whole saved plan, and delete log entries.
- Track daily and weekly nutrition.

## Architecture

If component A sends messages to component B, the arrow goes from A to B. Responses aren't drawn.

```text
                    +---------------+
                    |  React/TS UI  |
                    +-------+-------+
                            |
                            v
                    +---------------+
                    |    FastAPI    |
                    +-------+-------+
                            |
            +---------------+---------------+
            v                               v
       PostgreSQL                       AI Agent
                                            |
                    +-----------------------+-----------------------+
                    v                       v                       v
               Query tools              Plan tools               LLM API
              search_menu               check_plan          (NRP or Anthropic)
              get_nutrition             submit_plan
              get_favorites                 |
                    |                       v
                    v                   Verifier
               PostgreSQL          (plain Python, no LLM)
            (same database)


Menu data (loaded separately from user requests):

    Daily scraper job -----> nutrition.umd.edu        (optional, once a day)
           |
           v
       PostgreSQL

    Seed script -----> JSON snapshots                 (saved menus, read at startup)
           |
           v
       PostgreSQL
```

The browser only talks to our API, never directly to an LLM. FastAPI handles login, application logic and saving data. Before each planning run, it loads the user's targets and restrictions, plus the relevant menu. The verifier checks plans against that data.

UMD's website isn't contacted during user requests. When the optional daily scraper job is running, it loads today's menu and the next two days' menus into PostgreSQL each morning. The repository also includes saved menus as JSON files, which the seed script loads when the backend starts. All application state is stored in PostgreSQL.

See [docs/architecture.md](docs/architecture.md) for more about the components, data flow, authentication and external services.

## Technology Stack

| Part | Technology | Why we use it |
|---|---|---|
| Frontend | React 18, TypeScript, Vite | Reusable views and type checking |
| Backend | Python 3.12, FastAPI, Pydantic | Input validation and automatic API docs. The API, agent and verifier can share Python code. |
| Database | PostgreSQL 16, SQLAlchemy, Alembic | Relational data, plus arrays and JSONB for labels and plan history. Alembic manages schema changes. |
| AI | NRP gateway (`gpt-oss` by default) or Anthropic | Both providers use the same agent loop, tools and verifier. |
| Scraping | HTTPX, Beautiful Soup | Download and parse UMD's HTML pages |
| Login | bcrypt, PyJWT | Password hashing and signed sessions |
| Testing | pytest, Vitest, React Testing Library | Backend and frontend tests |
| Linting | Ruff, TypeScript | Python linting and frontend type checking |
| Infrastructure | Docker Compose, GitLab CI | Repeatable local setup and automated checks |

## AI Architecture

The agent uses **tool calling** and **structured plan submissions**. It doesn't use RAG or embeddings. Menu data is already structured, so SQL can search it directly.

```text
Load the user's targets and restrictions, plus the menu
        |
        v
LLM searches for food and can check drafts  <-------+
        |                                           |
        v                                           |
LLM calls submit_plan                               |
        |                                           |
        v                                           |
Server checks the format and runs the verifier      |
        |                                           |
        +-- problems found, attempts remain --------+
        |
        v
Save the result and show its status
```

1. The LLM receives the planning rules, date, meals, dining halls, targets, restrictions and the student's request. It must use tools to find food because the full menu isn't in the prompt.
2. It searches the menu and can check drafts. The verifier calculates the totals, so the LLM doesn't need to do the math.
3. When the LLM calls `submit_plan`, the server always runs the verifier. If a plan fails, the LLM gets the list of problems and can try again.
4. By default, the agent is limited to 14 LLM turns and 3 correctly formatted submissions. Badly formatted submissions return an error. They use a turn, but don't count as one of the three submissions.

### What happens when the AI is wrong?

| What the verifier checks | Rule |
|---|---|
| Menu | Each item must be served at that hall, for that meal, on that date. |
| Allergens | Both nutrition labels and menu icons are checked. Missing allergen information is treated as unsafe for users with an allergen restriction, including no pork or no alcohol, and for users who choose halal. |
| Diet | Vegan and vegetarian items need a matching menu tag. Halal items need a halal tag, or a vegan or vegetarian tag with no pork or alcohol listed. |
| Nutrition targets | If set, calorie, carb and fat targets must be within 10%. Protein must reach at least 90% of its target and can go over. |
| Nutrition data | Items with missing calories or macros are rejected. So are items with more than 1,500 kcal or 90 g of protein per serving, which are likely whole-recipe labels. |
| Plan structure | Requested meals can't be missing, repeated or empty, and extra meals aren't allowed. Each meal can have up to 6 items, with 1–3 whole servings of each. |

For a single meal, the verifier uses part of the daily targets: breakfast 25%, lunch 35%, and brunch or dinner 40%.

| Result | What the user sees |
|---|---|
| `verified` | A plan that passed every check |
| `best_effort` | The plan with the fewest problems, with ties decided by how close it is to the targets. It's labeled as unverified, and its problems are listed. |
| `failed` | An explanation that no correctly formatted plan was submitted |

The app saves every correctly formatted submission, including rejected ones, and a summary of the agent's tool calls. If the LLM service fails, the app shows an error and doesn't save a plan.

## Tools

The agent has five tools. The server sets the user and plan date, so the LLM can't change them. None of the tools can change the database. After the agent finishes, the API saves the result.

| Tool | What it does | Why it can't just be part of the prompt |
|---|---|---|
| `search_menu` | Searches the requested meals on the selected date by name, hall or station, and can sort by nutrition. By default, it leaves out items that don't fit the user's restrictions or have unusable nutrition data. | It searches live database records. A day's menu has over 1,600 entries in our saved data. |
| `get_nutrition` | Gets nutrition, allergens and ingredients for specific items. | It looks up exact facts for the items the agent is considering. |
| `get_favorites` | Finds the user's favorites on the relevant menu and marks which ones fit their restrictions. | It combines private user data with that day's menu. |
| `check_plan` | Calculates a draft's totals and lists any problems. | It runs code on a plan that didn't exist when the prompt was written. |
| `submit_plan` | Submits a final plan for the server to verify. | It controls whether the plan is accepted, sent back for changes, or returned as unverified. |

## Database

The app uses 13 PostgreSQL tables, plus Alembic's version table. In this list, PK means primary key and FK means foreign key.

```text
users                 user_id PK, name, email UNIQUE, password_hash,
                      calorie_target, protein_target, carb_target, fat_target, created_at
dietary_restrictions  restriction_id PK, code UNIQUE, name, type (allergen | diet)
user_restrictions     PK (user_id FK, restriction_id FK)

dining_halls          hall_id PK (UMD's location number), name
menu_items            item_id PK, rec_num UNIQUE, name, dietary_tags[]
nutrition             item_id PK/FK, serving_size, calories, protein_g, carbs_g, fat_g,
                      allergens[], allergens_raw, ingredients, scraped_at
menu_entries          menu_entry_id PK, item_id FK, hall_id FK, date, meal, station

meal_plans            plan_id PK, user_id FK, plan_date, scope, request_text, status,
                      summary, totals JSONB, violations JSONB, trace JSONB, created_at
meal_plan_items       plan_item_id PK, plan_id FK, item_id FK, hall_id FK, meal, servings
plan_attempts         attempt_id PK, plan_id FK, attempt_no, plan_json JSONB,
                      violations JSONB, passed

meal_logs             log_id PK, user_id FK, date, meal, plan_id FK (optional), created_at
meal_log_items        PK (log_id FK, item_id FK), servings
favorites             PK (user_id FK, item_id FK)
```

**Relationships**

- Users and dietary restrictions have a many-to-many relationship, as do users and favorite items.
- A menu item has at most one nutrition record. It can have many menu entries because it may be served on different dates or at different halls, meals or stations.
- Each user can have many plans and meal logs. Each plan has its own items and attempts, and a meal log can link to the plan it came from.

**Design choices**

- `menu_entries` can't contain duplicates of the same item, hall, date, meal and station. It's indexed by `(date, hall_id, meal)` for menu searches.
- Indexes on `meal_plans (user_id, created_at)`, `meal_logs (user_id, date)` and `meal_logs (plan_id)` support plan history, tracking and checking whether a plan has already been logged.
- If `nutrition.allergens` is `NULL`, the allergens are **unknown**. An empty list means the label didn't list any allergens we recognize.
- A database rule requires logged servings to be greater than zero.

Schema changes are in [backend/alembic/versions/](backend/alembic/versions/).

## Installation

You'll need Git and Docker with Docker Compose. To create AI plans, you'll also need an NRP or Anthropic API key. The rest of the app works without one.

1. Clone the repository using its GitLab URL:

   ```bash
   git clone <repository-url>
   cd final-project-asethi15-kradhak1
   ```

2. Create your settings file:

   ```bash
   cp .env.example .env
   ```

3. Add your LLM settings to `.env`. Never commit this file.

   For NRP (default):

   ```dotenv
   LLM_PROVIDER=nrp
   LLM_MODEL=gpt-oss
   NRP_API_KEY=your-key
   ```

   For Anthropic:

   ```dotenv
   LLM_PROVIDER=anthropic
   LLM_MODEL=claude-opus-5-5
   ANTHROPIC_API_KEY=your-key
   ```

   The provider and model must match. For example, a Claude model won't work with `LLM_PROVIDER=nrp`.

These are the main settings. [.env.example](.env.example) lists them all.

| Setting | Purpose |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Database login and name. Use a strong password for any deployment. |
| `SECRET_KEY` | Signs login sessions. It can be blank for local development. The app won't start with the development key when `ENVIRONMENT=production`. |
| `ENVIRONMENT`, `COOKIE_SECURE` | For an HTTPS deployment, use `production` and `true`. |
| `DEMO_PASSWORD` | Password for the demo account. It's applied each time the backend starts. |
| `CORS_ORIGINS` | Websites allowed to call the API directly from a browser |
| `PLAN_MAX_SUBMISSIONS`, `PLAN_MAX_TURNS`, `LLM_TIMEOUT` | Agent limits and, for NRP, the response timeout |
| `SCRAPE_TIME`, `SCRAPE_TIMEZONE`, `SCRAPE_DAYS_AHEAD` | When the optional daily scraper runs and how many days ahead it loads |
| `SCRAPE_RETRY_MINUTES`, `SCRAPE_MAX_RETRIES` | How the daily scraper retries days that failed or looked incomplete |
| `DB_PORT`, `BACKEND_PORT`, `FRONTEND_PORT` | Ports used on your computer |

## Running Locally

From the project folder, run:

```bash
docker compose up --build
```

This starts PostgreSQL, the backend and the frontend. The backend automatically updates the database schema, creates the demo account and loads the saved menus.

| What | Address |
|---|---|
| App | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| Health check | http://localhost:8000/api/health |

**Demo login:** `demo@terpmail.umd.edu` / `terrapin-demo` (unless you changed `DEMO_PASSWORD`)

The repository includes menus for **October 27, November 30, December 1 and December 2, 2026**. To get current menus, start the [daily scraper](#keep-menus-up-to-date).

**If something doesn't work:**

- **A port is already in use:** change `FRONTEND_PORT`, `BACKEND_PORT` or `DB_PORT` in `.env`. Use the new ports in the addresses above.
- **Plans return a 503 error:** add the API key for your chosen provider, then run `docker compose up -d --force-recreate backend`.
- **You want to start over:** `docker compose down` stops the app and keeps its data. `docker compose down -v` also **permanently deletes the local database**.

### Keep menus up to date

The daily scraper job is a separate service, so `docker compose up` doesn't contact UMD's website by default. To start it:

```bash
docker compose --profile scraper up -d
```

**What it does:**

- **On startup:** loads any day from today through `SCRAPE_DAYS_AHEAD` days ahead (default 2) that has no menu yet.
- **Every morning:** at `SCRAPE_TIME` (default 6:00 a.m. Maryland time), downloads those days again and loads them into the database.
- **Protects saved menus:** if a download fails, returns no menu, or has fewer than half the menu entries already saved for that day, it keeps the existing menu and retries later. By default, it retries every 60 minutes, up to 3 times before the next daily run.

To see what it did, run `docker compose logs scraper`.

To refresh menus once without the service, run this while the app is running:

```bash
docker compose exec backend python -m app.scraper.daily --once
```

Each day takes a few minutes, because the scraper downloads hundreds of nutrition labels.

### Add a saved menu to the repository

Menus loaded by the daily scraper are only stored in the database. To add a JSON menu file to the repository, replace the example date and run this while the app is running:

```bash
docker compose exec backend python -m app.scraper 2026-12-03
docker compose exec backend python -m app.seed
docker compose cp backend:/app/data/snapshots/2026-12-03.json backend/data/snapshots/
```

The first two commands download the menu and load it into the database. The last one copies the file to your computer, so it's included the next time you build the backend.

### API endpoints

Full request and response details are in the API docs.

| Method | Path | Login required | Purpose |
|---|---|---|---|
| GET | `/api/health` | No | Check that the API is running |
| POST | `/api/auth/register`, `/api/auth/login`, `/api/auth/logout` | No | Manage the login session |
| GET | `/api/halls`, `/api/menu/days`, `/api/menu` | No | Browse halls, available dates and menus |
| GET | `/api/restrictions` | No | List allergen and diet options |
| GET, PUT | `/api/me` | Yes | View or update the user's profile |
| POST, GET | `/api/plans` | Yes | Create a plan or list past plans |
| GET | `/api/plans/{plan_id}` | Yes | View a plan |
| POST | `/api/plans/{plan_id}/log` | Yes | Log a plan as eaten |
| POST, GET | `/api/logs` | Yes | Add meal logs or view a day's logs |
| DELETE | `/api/logs/{log_id}` | Yes | Delete a meal log |
| GET | `/api/progress`, `/api/progress/week` | Yes | View daily or weekly nutrition |
| GET | `/api/favorites` | Yes | List favorites |
| PUT, DELETE | `/api/favorites/{rec_num}` | Yes | Add or remove a favorite |

## Deployment

**Live app:** https://maryland-meal-planner.onrender.com/

**Test account:** `demo@terpmail.umd.edu` / `test123`

The app is hosted on [Render](https://render.com/). FastAPI serves the API and the built frontend from the same address, over HTTPS.

**Things to know when testing:**

- **The first load can take over a minute** if the site hasn't been used recently. The hosting plan pauses inactive apps, and the first request starts the app again.
- **Plan requests run in the background.** Creating a plan returns right away with a `running` status. In our test on December 6, a verified lunch plan was ready about 40 seconds later.
- **The live app currently only has menus for October 27, November 30, December 1 and December 2.** Choose one of those dates.
- **Everyone with the test login shares one account,** so its saved plans, meal logs and favorites may change.

<!-- TODO (deployment): add the Render setup (services, build and start commands, where Postgres
     runs and whether it's reachable from outside Render, where secrets are stored) and how to
     redeploy. -->

### Keep the live menus up to date

Render's free plan doesn't include scheduled jobs, so a scheduled GitLab pipeline refreshes the live menus at no cost. The `scrape-menus` job in `.gitlab-ci.yml` runs `python -m app.scraper.daily --once` against the Render database. It loads today's menu and the next two days' menus, using the same protections as the [daily scraper](#keep-menus-up-to-date). The live database must accept connections from outside Render for this to work.

**One-time setup** (needs Maintainer access to the GitLab project and the Render dashboard):

1. In Render, open the database and copy its **External Database URL**.
2. In GitLab, go to **Settings > CI/CD > Variables** and add `RENDER_DATABASE_URL` with that value. Turn on **Mask variable**. The URL contains the database password, so never commit it.
3. Go to **Build > Pipeline schedules** and create a schedule for `main`. For example, use `0 6 * * *` with the `America/New_York` time zone for 6:00 a.m. every day.
4. Click **Run** (the play button) next to the schedule to test it. The job takes a few minutes. It's marked as failed if any day couldn't be downloaded or loaded.

Scheduled pipelines only run `scrape-menus`. Lint, tests, builds and security scans are skipped. If `RENDER_DATABASE_URL` isn't set, the job doesn't run.

<!-- TODO (deployment): confirm that the schedule is set up and the first run succeeded, then
     update the "only has menus for" note above. -->

### Production settings

The Docker Compose setup is for local development. Any public deployment needs to:

- Use HTTPS, with `ENVIRONMENT=production` and `COOKIE_SECURE=true`.
- Have a random `SECRET_KEY`, a strong database password and a `DEMO_PASSWORD` chosen for that deployment.
- Keep API keys and other secrets out of the repository.
- Keep PostgreSQL off the public internet where possible. The scheduled menu job needs outside access to the live database. If the database host supports it, allow only the GitLab runner's address.
- Serve a production build of the frontend and route `/api` to the backend. The current frontend container runs Vite's development server.
- Allow enough time for plan requests, which make several LLM calls.

## Testing

There are **74 backend tests** and **5 frontend tests**. They use scripted LLM responses, so they don't need an API key or make paid API calls. They test how our code handles AI responses, not how well a real LLM plans meals. That's what the [evaluation](#evaluation) is for.

### What kinds of failures are caught by your tests?

| Tests | Level | Failures caught |
|---|---|---|
| `test_checker.py` (14) | Unit | Unsafe or unknown allergens, invented or unavailable food, diet conflicts, missed targets, invalid servings, bad nutrition data and incorrect plan structure |
| `test_planner.py` (6) | AI behavior with scripted responses | Errors in retries, submission limits, choosing the closest plan, or handling bad formats, refusals and missing submissions. Also catches requests that could break out of their `<user_request>` tags. |
| `test_nrp.py` (9) | LLM client | Errors translating messages and tool calls for NRP, or handling malformed arguments, refusals and service errors |
| `test_scraper.py` (4) | Unit | Errors reading saved UMD pages, including treating unknown allergens as "none" |
| `test_daily.py` (8) | Unit and database | Wrong daily run times, including when daylight saving time ends; empty, partial or failed downloads replacing a saved menu; and startup downloading days that already have a menu |
| `test_api.py` (5) | API and database | Errors reading menus, validating profiles, or creating, retrying and saving plans |
| `test_auth.py` (22) | Unit, API and database | Unprotected routes; forged, expired or unsigned sessions; password-hashing, registration and login errors; and different login errors that reveal whether an account exists |
| `test_logs.py` (6) | API and database | Tracking and favorites errors, logging a plan twice, and access to another user's data, including through the agent's favorites tool |
| `LoginView.test.tsx` (3) | Frontend component | Broken login, error messages or registration form |
| `PlanResult.test.tsx` (2) | Frontend component | Verified and unverified plans displayed incorrectly |

These tests don't catch poor real-model choices, changes to UMD's live website, problems that only appear in a deployed app, or bugs in full browser workflows.

### Run the tests

**Backend:** you'll need Python 3.12. From the project folder, run:

```bash
docker compose up -d db
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
REQUIRE_DB=1 pytest -v
ruff check .
```

The tests create a separate `mealplanner_test` database and **reset it on each run**. With `REQUIRE_DB=1`, the tests fail if PostgreSQL isn't available. Without it, database tests are skipped.

If you changed the database login or port, set `TEST_DATABASE_URL` before running the tests. Always use a separate test database, because **its data will be deleted**:

```bash
export TEST_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@localhost:PORT/mealplanner_test
```

**Frontend:** you'll need Node.js 20. From the project folder, run:

```bash
cd frontend
npm ci
npx tsc -b
npm test
npm run build
```

### CI

[GitLab CI](.gitlab-ci.yml) runs for merge requests and updates to `main`. Pushes to a branch without a merge request don't start a pipeline. CI is set up to run:

1. **Lint:** Ruff and TypeScript checks
2. **Tests:** all backend tests with PostgreSQL, plus the frontend tests
3. **Build:** a production build of the frontend
4. **Security:** GitLab's code security scan (SAST) and secret detection

## Evaluation

> **Status: Not run yet. There are no results to report.** Passing automated tests doesn't show how well a real LLM performs.

<!-- TODO (evaluation): replace the status note with the actual setup, results, failures and what
     the results don't show. Include the model, date, number of cases and how to reproduce them.
     Report poor results too. Update Limitations with what we learn. -->

**Our plan:** run 20–50 test cases covering different menu dates, full-day and single-meal plans, nutrition targets, allergens, diets and difficult combinations.

| Metric | What it measures |
|---|---|
| **Constraint satisfaction rate** (main metric) | Percentage of all test cases that end with a plan passing every verifier rule |
| Violations by type | Which rules fail most often |
| Response time | How long users wait |

We'll compare the full system with a version where `check_plan` and verifier feedback are turned off, then check both sets of plans afterward. First attempts from the full system aren't a fair comparison because the LLM can use `check_plan` before submitting.

**What these metrics won't show:** whether a meal is appealing, follows preferences the verifier doesn't check, or is medically appropriate. They also can't show whether UMD's data is correct. The same rules guide and score the full system, so a high score wouldn't prove that those rules cover everything that matters.

## Security

| Threat | Protection |
|---|---|
| Stolen passwords | Passwords are hashed with bcrypt, and the API never returns the hashes. |
| Forged or stolen sessions | Sessions are signed and expire after 7 days by default. `HttpOnly` cookies keep page scripts from reading them. With `COOKIE_SECURE=true`, they're only sent over HTTPS. |
| Access to another user's data | Private routes get the user from their session, and data queries are limited to that user. Requesting another user's plan or meal log returns the same 404 error as one that doesn't exist. |
| Discovering accounts through login | An unknown email and a wrong password give the same error, and both run a password check to make response times similar. Registration does reveal whether an email is already in use. |
| SQL injection | The app uses SQLAlchemy queries with bound values. The LLM can't write or run SQL. |
| XSS | React escapes displayed text by default, and scripts can't read the session cookie. |
| CSRF | `SameSite=Lax` keeps browsers from sending the session cookie with cross-site POST, PUT or DELETE requests. The API only allows cross-origin browser access from approved sites. |
| Unsafe tools or too much agent access | Tool inputs are validated. The server sets the user and date, and the tools can't change the database. |
| Exposed API keys | LLM keys stay on the backend. `.env` is ignored by Git, and CI is set up to scan for secrets. |

The app doesn't accept file uploads. Scraped menu text is still treated as untrusted.

### Prompt injection

An attacker could put instructions in their request, and UMD's menu data could contain harmful text. For example, an attack might try to make the LLM ignore an allergy, change the nutrition targets or look up another user's favorites.

We use several protections:

1. **Prompt rules:** the system prompt says to ignore instructions in menu data and any attempt to change the rules through a user request. The request is placed inside `<user_request>` tags, and its angle brackets are escaped so it can't close them early. These rules can still fail, so they aren't our only protection.
2. **Limited access:** the LLM can't choose the user or date, run SQL or change the database.
3. **Independent verification:** the verifier uses the restrictions and targets saved in the database. A prompt can't change them. Even if the LLM follows an attack, its plan still has to pass these checks to be marked `verified`.

A plan that fails may still be shown as `best_effort`, so it **could contain a restricted allergen**. The app labels it as unverified and lists the problems.

> **Attack demonstration: Not run yet.** We still need to record a real attack, what it did before our protection, and what happened afterward.

<!-- TODO (security): add the exact attack input, model and test setup, plus the real results before
     and after the protection. If the attack fails in the unprotected version, say so and try others. -->

## Limitations

**Where does your system fail?**

**Food and allergy data**

- **We depend on UMD's data.** If both the label and menu icons miss an allergen, our verifier will miss it too. It doesn't check the ingredient list or account for cross-contact in the kitchen.
- **Unusual allergen wording can be missed.** The scraper only recognizes allergens it has been programmed to find.
- **Some safe food may be rejected.** Labels may include "may contain" warnings, and food with missing information is excluded for many restrictions. Vegan and vegetarian checks rely on UMD's tags.
- **Halal checks aren't a certification.** Vegan or vegetarian food can pass without a halal tag if no pork or alcohol is listed.
- **Our limits for bad nutrition data are estimates.** We chose 1,500 kcal and 90 g of protein after looking at one day of data. They could reject a real item or miss an incorrect label.
- **Menus depend on the daily scraper.** Without it running, only the four saved dates are available. On the live app, menus stay current only while the scheduled GitLab pipeline is set up and succeeding. Changes to UMD's website could break the scraper. It keeps the existing menu when a download looks empty or incomplete, but it only reports problems in its logs and doesn't send alerts.
- **Smaller menu changes may not be caught.** The scraper only rejects downloads with fewer than half the entries already saved for that day. A download with some missing items can still replace a complete menu.
- **Saved files can replace newer menus.** On startup, the backend reloads the repository's JSON menus. If one has the same date as a menu loaded by the daily scraper, the older file replaces it.

**Planning**

- **Allergies must be saved in the user's profile.** If someone only types "I'm allergic to peanuts" in a request, the LLM may follow it, but **the verifier won't check it**.
- **Preferences aren't verified.** A plan can be marked `verified` even if it ignores a request such as "South Campus for lunch" or includes food the user dislikes.
- **Unset targets aren't checked.** For example, a plan with no calorie target could have too few or too many calories.
- **Verified meals may not be appealing or balanced.** The rules don't judge taste or overall nutrition quality.
- **Some targets may be impossible to meet.** Whole servings, strict limits and multiple restrictions may leave no valid plan, especially for one meal.
- **Planning can be slow or fail.** Each plan takes several LLM calls and depends on an outside service. Progress isn't shown step by step, and results can vary between runs.

**Security and testing**

- **There are no rate limits.** Someone could make repeated login attempts or use up the LLM quota with too many plan requests.
- **Logging out doesn't cancel copied sessions.** It clears the browser's cookie, but a stolen session token works until it expires. Email verification and password reset aren't available.
- **The local database isn't ready for public use.** Docker Compose has a default database password and may make the database port available to other devices on the network. Change both before deploying.
- **We haven't measured real-model performance or prompt-injection resistance.** The evaluation and attack demonstration are still pending.
- **Testing has gaps.** There are no full browser or load tests, and frontend tests only cover login and plan results.

## Future Work

- Send an alert when a daily scrape fails or UMD's page format changes.
- Detect allergies mentioned in a request and ask the user to add them to their profile.
- Let users set rules the verifier can check, such as a dining hall for each meal or foods to avoid.
- Swap one item in a plan, then verify the updated plan.
- Show progress while a plan is being created.
- Answer questions about a user's meal history.
- Add rate limits, session cancellation, email verification and password reset.
- Review the nutrition limits using more menu dates.
- Add full browser tests and regularly check that the scraper still works with UMD's website.
