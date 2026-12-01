import anthropic
import openai
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.nrp import NrpLLM
from app.agent.planner import AnthropicLLM, LLMClient, run_planner
from app.agent.tools import PlannerTools, meals_served
from app.config import get_settings
from app.db import get_db
from app.deps import get_current_user
from app.models import MealLog, MealPlan, MealPlanItem, MenuItem, PlanAttempt, User
from app.schemas import AttemptOut, PlanItemOut, PlanListItem, PlanOut, PlanRequest

router = APIRouter(prefix="/api/plans", tags=["plans"])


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
        created_at=plan.created_at, items=items, logged=logged,
        attempts=[
            AttemptOut(attempt_no=a.attempt_no, passed=a.passed, violations=a.violations, plan=a.plan_json)
            for a in plan.attempts
        ],
    )


@router.post("", response_model=PlanOut, status_code=201)
def create_plan(
    body: PlanRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
):
    served = meals_served(db, body.date)
    if not served:
        raise HTTPException(404, f"No menu data for {body.date.isoformat()}.")
    if body.scope == "day":
        required = tuple(served)
    elif body.scope in served:
        required = (body.scope,)
    else:
        raise HTTPException(422, f"scope must be 'day' or one of: {', '.join(served)}")

    settings = get_settings()
    tools = PlannerTools(db, user, body.date, required)
    try:
        outcome = run_planner(
            llm, tools, body.request,
            max_submissions=settings.plan_max_submissions, max_turns=settings.plan_max_turns,
        )
    except (anthropic.RateLimitError, openai.RateLimitError) as exc:
        raise HTTPException(429, "The AI service is rate limited; try again in a minute.") from exc
    except (anthropic.APIConnectionError, openai.APIConnectionError) as exc:  # includes timeouts
        raise HTTPException(504, "Could not reach the AI service.") from exc
    except (anthropic.APIStatusError, openai.APIStatusError) as exc:
        raise HTTPException(502, f"AI service error ({exc.status_code}).") from exc

    best = outcome.best
    plan = MealPlan(
        user_id=user.user_id,
        plan_date=body.date,
        scope=body.scope,
        request_text=body.request,
        status=outcome.status,
        summary=(best.plan.get("summary") if best else None) or outcome.error,
        totals={**best.check.totals, "targets": best.check.targets} if best else None,
        violations=[v.as_dict() for v in best.check.violations] if best else None,
        trace=outcome.trace,
    )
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

    db.add(plan)
    db.commit()
    db.refresh(plan)
    return _plan_out(plan)


@router.get("", response_model=list[PlanListItem])
def list_plans(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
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
    plan = db.get(MealPlan, plan_id)
    # Same 404 for "doesn't exist" and "belongs to someone else" so ids can't be probed.
    if plan is None or plan.user_id != user.user_id:
        raise HTTPException(404, "Plan not found")
    logged = db.scalar(select(MealLog.log_id).where(MealLog.plan_id == plan_id).limit(1)) is not None
    return _plan_out(plan, logged)
