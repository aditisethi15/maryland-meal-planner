# Architecture

Maryland Meal Planner uses an LLM agent to choose meals from UMD dining hall menus. Regular Python code checks each submitted plan against trusted database facts. The model proposes a plan, but only the verifier can mark it **verified**.

## System diagram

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

## Components

| Component | Responsibility | Code |
|---|---|---|
| React UI | Displays the app and its loading, error and unverified-plan states. It never calls an LLM directly. | `frontend/src/` |
| REST API | Validates requests, runs application logic and saves results | `backend/app/main.py`, `backend/app/routers/` |
| Session check | Identifies the logged-in user from a signed cookie | `backend/app/deps.py`, `backend/app/security.py` |
| Plan context | Loads the user's targets and restrictions, plus menu facts for the requested date and meals | `load_plan_context` in `backend/app/agent/tools.py` |
| Planner loop | Sends messages to the LLM, runs its tool calls and limits turns and submissions | `backend/app/agent/planner.py` |
| LLM clients | Connect the same planner loop to NRP or Anthropic | `backend/app/agent/nrp.py`, `AnthropicLLM` in `backend/app/agent/planner.py` |
| Tools | Query data and check draft plans | `backend/app/agent/tools.py` |
| Verifier | Recalculates totals and applies the plan rules without using an LLM | `backend/app/agent/checker.py` |
| Daily scraper job | Optionally loads today's menu and upcoming menus into PostgreSQL each morning. It won't replace a saved menu with a download that looks empty or incomplete. | `backend/app/scraper/daily.py` |
| Scraper and seed script | Save a day's menu as a JSON file and load saved files into PostgreSQL when the backend starts | `backend/app/scraper/`, `backend/app/seed.py` |

## Data flow: creating a plan

1. The UI sends the date, the scope (a full day or one meal) and any preferences to `POST /api/plans`.
2. The API identifies the user from the session cookie. It then loads their targets, restrictions and the relevant menu data into the plan context.
3. The planner sends this request information to the LLM: the targets, restrictions, meals, dining halls and the student's preferences. The full menu isn't included, so the model must use tools to find food.
4. The LLM requests tools. The backend runs them and returns the results.
5. When the LLM calls `submit_plan`, the planner intercepts the call, checks its format and runs the verifier. If the plan breaks a rule, the violations go back to the LLM so it can try again. A submission with an invalid format returns an error and doesn't count toward the three submissions.
6. The API saves the result, all correctly formatted submissions (including rejected ones) and a summary of the tool calls. It then returns one of these statuses:

| Status | Meaning |
|---|---|
| `verified` | A submitted plan passed every check. |
| `best_effort` | Plans were submitted, but none passed. The closest one is shown as unverified, with its problems listed. |
| `failed` | No correctly formatted plan was submitted. |

If the LLM service returns an error, the API returns an error response and doesn't save a plan.

## AI architecture

The agent uses tool calling and structured plan submissions. It doesn't use RAG or embeddings.

| Tool | What it does | Reads from |
|---|---|---|
| `search_menu` | Searches food served on the selected date for the requested meals. By default, it leaves out unsuitable items and those with missing or implausible nutrition data. | PostgreSQL |
| `get_nutrition` | Gets nutrition, allergens and ingredients for specific items | PostgreSQL |
| `get_favorites` | Gets the current user's favorites that are on the relevant menu | PostgreSQL |
| `check_plan` | Checks a draft without submitting it | Plan context, through the verifier |
| `submit_plan` | Submits a plan, which the server always verifies | Plan context, through the verifier |

**Trust boundary:** LLM output, student requests and scraped text are untrusted.

- **Limited access:** The model can't choose the user or plan date. Its tools can't change the database; the API saves the result after the planner finishes.
- **Limited influence:** Student preferences are marked as untrusted text, and the prompt tells the model not to follow instructions in scraped data. These prompt defenses can fail, so the verifier doesn't rely on them.
- **Independent checks:** The verifier uses restrictions and nutrition facts from the database, not the model's claims. It can't detect errors in the source data itself, such as an allergen missing from both the UMD label and menu icons.

## Database architecture

PostgreSQL stores all application state. SQLAlchemy defines the models, and Alembic manages schema changes. The JSON snapshots are only import files for menu data. The daily scraper job writes menus directly to the database.

| Area | Tables | Main relationships |
|---|---|---|
| Users | `users`, `dietary_restrictions`, `user_restrictions` | Users and restrictions have a many-to-many relationship. |
| Menus | `dining_halls`, `menu_items`, `nutrition`, `menu_entries` | Each menu entry links an item to a hall, date, meal and station. An item has at most one nutrition record. |
| Plans | `meal_plans`, `meal_plan_items`, `plan_attempts` | A user has many plans. Each plan has its own items and submission attempts. |
| Tracking | `meal_logs`, `meal_log_items`, `favorites` | Users have meal logs and favorite items. A log can link to the plan it came from. |

Indexes support menu searches by date, hall and meal, as well as each user's plan history and meal logs. In `nutrition`, a null allergen list means **unknown**, not allergen-free. The verifier rejects items with unknown allergens for users with allergen restrictions.

## Authentication and authorization

- **Passwords** are hashed with bcrypt.
- **Sessions** use a signed, expiring JWT in an `HttpOnly`, `SameSite=Lax` cookie. `COOKIE_SECURE=true` limits the cookie to HTTPS in production.
- **Protected routes** get the user from the session. Plans, meal logs, favorites and profiles are limited to that user. Agent tools are tied to the same user.
- **Public routes** include registration, login, logout, the health check, menu data and the list of dietary restriction options.

## External services

| Service | Purpose | When it's used |
|---|---|---|
| NRP gateway | Default LLM provider, using an OpenAI-compatible API | While creating a plan |
| Anthropic API | Optional LLM provider (`LLM_PROVIDER=anthropic`) | While creating a plan |
| `nutrition.umd.edu` | Source of menus and nutrition labels | Once a day while the daily scraper job or the scheduled GitLab pipeline is running, or when someone runs the scraper. It's never used during user requests. |

LLM API keys stay on the backend and are never sent to the browser.

## Deployment

**Local:** Docker Compose runs three services:

- **`frontend`:** Vite serves the UI and forwards `/api` requests to the backend.
- **`backend`:** applies database migrations, runs the seed script and starts FastAPI.
- **`db`:** runs PostgreSQL 16 and stores its data in a Docker volume.
- **`scraper`** (optional): runs the daily menu job. It only starts with `docker compose --profile scraper up`.

**Production:** the app runs on Render at https://maryland-meal-planner.onrender.com/. FastAPI serves the API and the built frontend from the same address. Render provides HTTPS.

Plan requests in production run in the background: `POST /api/plans` returns `202` with a `running` status, and the app checks `GET /api/plans/{plan_id}` until the plan finishes.

**Live menus:** Render's free plan has no scheduled jobs, so a scheduled GitLab pipeline runs the daily scraper instead. The `scrape-menus` job in `.gitlab-ci.yml` runs `python -m app.scraper.daily --once` on a GitLab runner. It connects to the Render database through the `RENDER_DATABASE_URL` CI/CD variable. Scheduled pipelines skip all other jobs. Setup steps are in the README.

<!-- TODO (deployment owner): add where Postgres runs, where secrets are stored, whether the menu
     schedule is set up, and how to redeploy. Update "Data flow" and the diagrams once the code for
     background plans and serving the frontend is merged. -->
