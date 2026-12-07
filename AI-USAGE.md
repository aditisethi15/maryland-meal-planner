# AI Usage

This document covers how our team used AI tools to build Maryland Meal Planner. For how the app itself uses AI, see [AI Architecture](README.md#ai-architecture).

## Tools we used

We mainly used **Claude Code**, Anthropic's coding assistant, throughout the project. Kaavya used the VS Code extension with Claude Opus 5.5 for the work described below from Nov 30–Dec 6.

## How we used AI

Claude Code wrote most of the project's code and documentation. We used it to:

- **Build the app:** backend, database, AI planner and tools, login, tracking, favorites and the React frontend
- **Write tests:** backend and frontend tests
- **Set up infrastructure:** Docker and GitLab CI
- **Fix issues:** problems found by security scans and merge conflicts between branches
- **Write documentation:** README and architecture document

We decided what the app should do and chose its features. We also tested the results and decided what to merge.

### Example: Kaavya, Nov 30–Dec 6

| Task | What Claude did | How we checked it |
|---|---|---|
| Resolve the `.gitlab-ci.yml` merge conflict on `part2-m2` | Compared both sides and combined the security fix with the incoming `REQUIRE_DB` setting | Checked the YAML and ran Ruff and backend tests. Database tests were skipped because PostgreSQL wasn't running. |
| Compare the project with the assignment | Checked `main` against each requirement | Ran all 66 backend tests with a temporary PostgreSQL database, plus 5 frontend tests, the type check and the build. Also tested a trial merge of `part2-m2` into `main`. |
| Write `docs/architecture.md` | Wrote the diagram and component descriptions based on the code | Checked the code behind each arrow and confirmed that every referenced file exists |
| Write `README.md` | Replaced the course template with the required sections | Ran `docker compose up --build` from a clean copy and tested login, menus and the error shown without an API key. Also checked test counts and links. |

## Where AI-generated code was used

Claude Code wrote most code across `backend/`, `frontend/`, the tests, the Docker files, `.gitlab-ci.yml` and the documentation. We reviewed and tested the results before merging.

## How we checked AI-generated code

- **Feature testing:** we mainly checked AI-generated code by running the app and testing features, such as creating plans, logging meals and logging in.
- **Automated checks:** Ruff, TypeScript checks, pytest, Vitest and the frontend build. CI is set up to run these checks on merge requests and `main`, along with GitLab's security scans.
- **Real-system checks:** we tested the database with real PostgreSQL and started the full app from a clean copy with Docker.

**Limitation of our review:** checking that a feature works doesn't catch every problem. The first failure below passed the existing tests but would have dropped real data. A security fix can also seem to work while still missing the issue. In the future, we would review the changed code line by line and test it with real data, not just made-up test data.

## Significant AI failures

### 1. A scraper security fix would have dropped real menu items

A security scan found that values taken from UMD's HTML were used to build URLs. Commit `422a028` added a format check that only allowed IDs like `060064*2`. But UMD also uses IDs with fractional portions, such as `040060*4 1/2` and `150313*1/4`. On a project review, Claude Code found that **3–6 real items in each saved menu** don't match that format, so a new scrape would skip them without any error.

The tests didn't catch it because they use made-up IDs like `T-CHICKEN` and don't run new data through this check.

- **Status:** not fixed. The change is only on `part2-m2`.
- **Lesson:** a fix can solve the reported problem but break valid data. Run security fixes on real data before merging.

### 2. Documentation needed human review

Claude Code wrote the README's problem statement and explanations of technology choices from the code and the assignment. Those parts are partly inference, because Claude can't know our actual reasons for building the app or choosing these tools.

Earlier documentation could also be wrong without breaking a test. `prototype.md` still says login, meal logging, favorites and CI haven't been started, even though they're now built.

- **Status:** documentation details were checked against the code. The problem statement and technology choices still need review.
- **Lesson:** documentation needs review, and tests don't catch outdated claims.

### 3. Small tool and script errors

While working on documentation, Claude Code made several small errors. It caught each one when a command failed or when it checked the output.

- **Python syntax:** a script used syntax that the Python version on the computer didn't support. Claude rewrote the script.
- **Shell command:** a Docker command was stored in a way zsh couldn't run. The first setup test never started, so Claude fixed the command and ran it again.
- **Diagram tool:** Claude tried to download and run a diagram tool, but Claude Code's permissions blocked it. Claude stopped and didn't try another way around the block.

- **Lesson:** check whether a command actually ran before trusting its result, especially for setup tests.
