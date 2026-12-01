import logging
from datetime import timedelta

import anthropic
import openai
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.agent.nrp import NrpLLM
from app.agent.planner import AnthropicLLM, LLMClient, PlannerOutcome, run_planner
from app.agent.tools import PlannerTools, meals_served
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.deps import get_current_user
from app.models import MealLog, MealPlan, MealPlanItem, MenuItem, PlanAttempt, User
from app.schemas import AttemptOut, PlanItemOut, PlanListItem, PlanOut, PlanRequest

router = APIRouter(prefix="/api/plans", tags=["plans"])
log = logging.getLogger(__name__)

# A plan still "running" after this long was cut off (server restart, crash) and won't finish.
STALE_AFTER = timedelta(minutes=20)


def get_llm() -> LLMClient:
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        if not settings.anthropic_api_key:
            raise HTTPException(503, "ANTHROPIC_API_KEY is not configured on the server.")
        return AnthropicLLM(settings)
    if not settings.nrp_api_key:
        raise HTTPException(503, "NRP_API_KEY is not configured on the server.")
    return NrpLLM(settings)


def _plan_out(plan: MealPlan, logged: bool = False) -> PlanOut:
    items = []
    for pi in plan.items:
        n = pi.item.nutrition
        items.append(PlanItemOut(
            rec_num=pi.item.rec_num, name=pi.item.name, hall_id=pi.hall_id, meal=pi.meal,
            servings=pi.servings,
            calories=float(n.calories) if n and n.calories is not None else None,
            protein_g=float(n.protein_g) if n and n.protein_g is not None else None,
        ))
    return PlanOut(
        plan_id=plan.plan_id, plan_date=plan.plan_date, scope=plan.scope,
        request_text=plan.request_text, status=plan.status, summary=plan.summary,
        totals=plan.totals, violations=plan.violations, trace=plan.trace,
        progress=plan.progress, created_at=plan.created_at, items=items, logged=logged,
        attempts=[
            AttemptOut(attempt_no=a.attempt_no, passed=a.passed, violations=a.violations, plan=a.plan_json)
            for a in plan.attempts
        ],
    )


@router.post("", response_model=PlanOut, status_code=202)
def create_plan(
    body: PlanRequest,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
):
    """Start building a plan. Returns at once with status "running"; poll GET /api/plans/{id}.

    Planning takes minutes, longer than many proxies keep a request open, so the agent
    runs in a background task and reports progress on the plan row.
    """
    served = meals_served(db, body.date)
    if not served:
        raise HTTPException(404, f"No menu data for {body.date.isoformat()}.")
    if body.scope == "day":
        required = tuple(served)
    elif body.scope in served:
        required = (body.scope,)
    else:
        raise HTTPException(422, f"scope must be 'day' or one of: {', '.join(served)}")

    plan = MealPlan(
        user_id=user.user_id, plan_date=body.date, scope=body.scope, request_text=body.request,
        status="running", progress={"stage": "queued", "message": "Starting the planner", "turn": 0},
    )
    db.add(plan)
    db.commit()
    db.refresh(plan)
    background.add_task(build_plan, plan.plan_id, required, llm)
    return _plan_out(plan)


def build_plan(plan_id: int, required: tuple[str, ...], llm: LLMClient) -> None:
    """Run the agent for a saved "running" plan and store the outcome (or the error) on it."""
    settings = get_settings()
    with SessionLocal() as db:
        plan = db.get(MealPlan, plan_id)
        user = db.get(User, plan.user_id)

        def on_progress(progress: dict) -> None:
            # Separate short transaction so the student sees progress while the agent is still working.
            with SessionLocal() as s:
                s.execute(update(MealPlan)
                          .where(MealPlan.plan_id == plan_id, MealPlan.status == "running")
                          .values(progress=progress))
                s.commit()

        error = None
        try:
            tools = PlannerTools(db, user, plan.plan_date, required)
            outcome = run_planner(
                llm, tools, plan.request_text,
                max_submissions=settings.plan_max_submissions, max_turns=settings.plan_max_turns,
                on_progress=on_progress,
            )
        except (anthropic.RateLimitError, openai.RateLimitError):
            error = "The AI service is rate limited. Try again in a minute."
        except (anthropic.APIConnectionError, openai.APIConnectionError):  # includes timeouts
            error = "Could not reach the AI service, or it took too long to answer. Try again."
        except (anthropic.APIStatusError, openai.APIStatusError) as exc:
            error = f"The AI service returned an error ({exc.status_code}). Try again."
        except Exception:
            log.exception("planning failed for plan %s", plan_id)
            error = "Something went wrong while building the plan. Try again."

        db.refresh(plan)
        if error:
            plan.status = "error"
            plan.summary = error
        else:
            _store_outcome(db, plan, outcome)
        plan.progress = None
        db.commit()


def _store_outcome(db: Session, plan: MealPlan, outcome: PlannerOutcome) -> None:
    best = outcome.best
    plan.status = outcome.status
    plan.summary = (best.plan.get("summary") if best else None) or outcome.error
    plan.totals = {**best.check.totals, "targets": best.check.targets} if best else None
    plan.violations = [v.as_dict() for v in best.check.violations] if best else None
    plan.trace = outcome.trace
    for i, attempt in enumerate(outcome.attempts, start=1):
        plan.attempts.append(PlanAttempt(
            attempt_no=i, plan_json=attempt.plan,
            violations=[v.as_dict() for v in attempt.check.violations], passed=attempt.check.passed,
        ))

    if best:
        rec_nums = [it["rec_num"] for m in best.plan["meals"] for it in m["items"]]
        ids = dict(db.execute(
            select(MenuItem.rec_num, MenuItem.item_id).where(MenuItem.rec_num.in_(rec_nums))
        ).all())
        for meal in best.plan["meals"]:
            for it in meal["items"]:
                # Items the verifier flagged as not on the menu have no row to point at.
                if it["rec_num"] in ids:
                    plan.items.append(MealPlanItem(
                        item_id=ids[it["rec_num"]], hall_id=meal["hall_id"],
                        meal=meal["meal"], servings=it["servings"],
                    ))


def _expire_stale_plans(db: Session, user: User) -> None:
    """Mark this user's plans that have been "running" too long as interrupted."""
    result = db.execute(
        update(MealPlan)
        .where(MealPlan.user_id == user.user_id, MealPlan.status == "running",
               MealPlan.created_at < func.now() - STALE_AFTER)
        .values(status="error", progress=None,
                summary="Planning was interrupted before it finished. Try again.")
    )
    if result.rowcount:
        db.commit()


@router.get("", response_model=list[PlanListItem])
def list_plans(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _expire_stale_plans(db, user)
    plans = db.scalars(
        select(MealPlan).where(MealPlan.user_id == user.user_id).order_by(MealPlan.created_at.desc()).limit(50)
    ).all()
    return [
        PlanListItem(plan_id=p.plan_id, plan_date=p.plan_date, scope=p.scope, status=p.status,
                     request_text=p.request_text, created_at=p.created_at)
        for p in plans
    ]


@router.get("/{plan_id}", response_model=PlanOut)
def get_plan(plan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _expire_stale_plans(db, user)
    plan = db.get(MealPlan, plan_id)
    # Same 404 for "doesn't exist" and "belongs to someone else" so ids can't be probed.
    if plan is None or plan.user_id != user.user_id:
        raise HTTPException(404, "Plan not found")
    logged = db.scalar(select(MealLog.log_id).where(MealLog.plan_id == plan_id).limit(1)) is not None
    return _plan_out(plan, logged)
