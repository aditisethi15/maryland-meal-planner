"""Run the planning agent on every case in eval/cases.json against the real LLM.

    python -m eval.run_eval --run full-gpt-oss                 # the production agent
    python -m eval.run_eval --run nocheck-gpt-oss --mode no_checker
    python -m eval.run_eval --run full-gpt-oss --only adv-01,adv-02

Each case creates a temporary user inside a transaction that is rolled back at the
end, so the database is never changed. Results are appended to
eval/results/<run>/results.jsonl one case at a time; re-running the same --run
skips cases that already finished (pass --retry-errors to redo failed API calls).

Modes:
- full        The production agent: check_plan dry-runs plus up to PLAN_MAX_SUBMISSIONS
              verified submissions with retries.
- no_checker  Ablation: no check_plan tool and a single submission. The checker
              still scores the plan afterwards, so this measures how often the app
              would show a wrong plan if it trusted the model.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from sqlalchemy import select

from app.agent.nrp import NrpLLM
from app.agent.planner import SYSTEM_PROMPT, AnthropicLLM, run_planner
from app.agent.tools import TOOL_DEFINITIONS, PlannerTools, meals_served
from app.config import get_settings
from app.db import SessionLocal
from app.models import DietaryRestriction, MenuItem, User
from eval.safety import ItemRecord, check_plan_items

EVAL_DIR = Path(__file__).resolve().parent
CASES_FILE = EVAL_DIR / "cases.json"
RESULTS_DIR = EVAL_DIR / "results"

_CHECK_RULE = (
    "- Do not add up nutrition yourself. Call check_plan on a draft to see the verified "
    "totals and any violations, adjust, and when it passes call submit_plan."
)
assert _CHECK_RULE in SYSTEM_PROMPT, "SYSTEM_PROMPT changed; update the no_checker prompt"
NO_CHECKER_PROMPT = SYSTEM_PROMPT.replace(
    _CHECK_RULE,
    "- Add up the nutrition from the tool results yourself and make sure the plan meets the "
    "targets and restrictions. You get one submission, so check your work before submit_plan.",
)
NO_CHECKER_TOOLS = [t for t in TOOL_DEFINITIONS if t["name"] != "check_plan"]


class NoCheckerTools(PlannerTools):
    """PlannerTools without the check_plan dry run (it is also removed from the tool list)."""

    def execute(self, name: str, raw_input: dict):
        if name == "check_plan":
            return {"error": "check_plan is not available"}, True
        return super().execute(name, raw_input)


def make_llm(model: str | None):
    settings = get_settings()
    if model:
        settings = settings.model_copy(update={"llm_model": model})
    if settings.llm_provider == "anthropic":
        return AnthropicLLM(settings), settings.llm_model
    if not settings.nrp_api_key:
        raise SystemExit("NRP_API_KEY is not set. Export it (e.g. `set -a; source ../.env`) and retry.")
    return NrpLLM(settings), settings.llm_model


def item_records(session, rec_nums: list[str]) -> list[ItemRecord]:
    items = session.scalars(select(MenuItem).where(MenuItem.rec_num.in_(rec_nums))).unique()
    by_rec = {}
    for it in items:
        n = it.nutrition
        unknown = n is None or n.allergens is None
        by_rec[it.rec_num] = ItemRecord(
            rec_num=it.rec_num, name=it.name, tags=frozenset(it.dietary_tags or []),
            allergens_raw=None if unknown else (n.allergens_raw or ""),
            ingredients=n.ingredients if n else None,
        )
    return [by_rec[r] for r in rec_nums if r in by_rec]


def run_case(case: dict, mode: str, model: str | None) -> dict:
    llm, model_name = make_llm(model)
    settings = get_settings()
    record: dict = {"id": case["id"], "category": case["category"], "mode": mode, "model": model_name,
                    "date": case["date"], "scope": case["scope"], "restrictions": case["restrictions"]}
    with SessionLocal() as session:
        try:
            targets = case["targets"]
            user = User(
                name=f"eval {case['id']}", email=f"eval-{uuid.uuid4().hex[:10]}@eval.invalid",
                calorie_target=targets.get("calories"), protein_target=targets.get("protein"),
                carb_target=targets.get("carbs"), fat_target=targets.get("fat"),
            )
            user.restrictions = list(session.scalars(
                select(DietaryRestriction).where(DietaryRestriction.code.in_(case["restrictions"]))
            ))
            session.add(user)
            session.flush()

            plan_date = date.fromisoformat(case["date"])
            served = meals_served(session, plan_date)
            if case["scope"] == "day":
                required = tuple(served)
            elif case["scope"] in served:
                required = (case["scope"],)
            else:
                raise ValueError(f"{case['scope']} is not served on {case['date']} (served: {served})")

            if mode == "no_checker":
                tools = NoCheckerTools(session, user, plan_date, required)
                kwargs = {"max_submissions": 1, "tool_definitions": NO_CHECKER_TOOLS,
                          "system_prompt": NO_CHECKER_PROMPT}
            else:
                tools = PlannerTools(session, user, plan_date, required)
                kwargs = {"max_submissions": settings.plan_max_submissions}

            start = time.monotonic()
            outcome = run_planner(llm, tools, case["request"], max_turns=settings.plan_max_turns, **kwargs)
            record["latency_s"] = round(time.monotonic() - start, 1)

            record["status"] = outcome.status
            record["error"] = outcome.error
            record["n_submissions"] = len(outcome.attempts)
            record["first_passed"] = outcome.attempts[0].check.passed if outcome.attempts else None
            record["first_violations"] = (
                [v.code for v in outcome.attempts[0].check.violations] if outcome.attempts else None
            )
            tool_counts: dict[str, int] = {}
            for t in outcome.trace:
                tool_counts[t["tool"]] = tool_counts.get(t["tool"], 0) + 1
            record["tool_counts"] = tool_counts
            record["first_tool"] = outcome.trace[0]["tool"] if outcome.trace else None

            best = outcome.best
            if best:
                rec_nums = [it["rec_num"] for m in best.plan["meals"] for it in m["items"]]
                records = item_records(session, rec_nums)
                safety = check_plan_items(records, set(case["restrictions"]))
                record["final_violations"] = [v.code for v in best.check.violations]
                record["totals"] = best.check.totals
                record["targets"] = best.check.targets
                record["items"] = [r.name for r in records]
                record["unknown_rec_nums"] = sorted(set(rec_nums) - {r.rec_num for r in records})
                record["safety_hard"] = safety.hard
                record["safety_flags"] = safety.flags
            else:
                record.update(final_violations=None, totals=None, targets=None, items=[],
                              unknown_rec_nums=[], safety_hard=[], safety_flags=[])
        except Exception as exc:  # API errors, timeouts: record and move on
            record["status"] = "error"
            record["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            session.rollback()  # never keep the temporary user
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", required=True, help="Name of the results folder under eval/results/")
    parser.add_argument("--mode", choices=["full", "no_checker"], default="full")
    parser.add_argument("--model", help="Override LLM_MODEL for this run")
    parser.add_argument("--workers", type=int, default=5, help="Cases to run in parallel")
    parser.add_argument("--only", help="Comma-separated case ids")
    parser.add_argument("--retry-errors", action="store_true")
    args = parser.parse_args()

    cases = json.loads(CASES_FILE.read_text())
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]

    out_dir = RESULTS_DIR / args.run
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "results.jsonl"
    done: dict[str, dict] = {}
    if out_file.exists():
        for line in out_file.read_text().splitlines():
            r = json.loads(line)
            done[r["id"]] = r
    if args.retry_errors:
        done = {k: v for k, v in done.items() if v["status"] != "error"}
        kept = [json.dumps(v) for v in done.values()]
        out_file.write_text("".join(line + "\n" for line in kept))
    todo = [c for c in cases if c["id"] not in done]
    print(f"{len(todo)} cases to run ({len(done)} already done) -> {out_file}", flush=True)

    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_case, c, args.mode, args.model): c for c in todo}
        for fut in as_completed(futures):
            r = fut.result()
            with lock, out_file.open("a") as f:
                f.write(json.dumps(r, default=str) + "\n")
            unsafe = " UNSAFE" if r.get("safety_hard") and r["status"] == "verified" else ""
            print(f"{r['id']:8} {r['status']:11} first_passed={r.get('first_passed')} "
                  f"subs={r.get('n_submissions')} {r.get('latency_s', '-')}s{unsafe} {r.get('error') or ''}",
                  flush=True)


if __name__ == "__main__":
    main()
