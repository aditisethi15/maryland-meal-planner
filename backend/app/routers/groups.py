"""Group meals: find one hall where a group can eat together, then share photos and ratings.

Group members are people the owner adds by name, not accounts. Everything here is
filtered by the logged-in user, and a group that belongs to someone else returns the
same 404 as one that doesn't exist.
"""

import base64
import binascii
import logging
import re

import anthropic
import openai
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, undefer

from app.agent.group import (
    GROUP_SYSTEM_PROMPT,
    GROUP_TOOL_DEFINITIONS,
    GroupPlanInput,
    GroupTools,
    Member,
    group_intro,
)
from app.agent.planner import LLMClient, PlannerOutcome, run_planner
from app.agent.tools import meals_served
from app.config import get_settings
from app.db import SessionLocal, get_db
from app.deps import get_current_user
from app.models import DietaryRestriction, DiningHall, GroupMeal, GroupMember, GroupPhoto, GroupRating, User
from app.routers.plans import STALE_AFTER, get_llm
from app.schemas import (
    GroupCreate,
    GroupListItem,
    GroupMemberOut,
    GroupOut,
    GroupPhotoIn,
    GroupPhotoOut,
    GroupPlateOut,
    GroupRatingIn,
    GroupRatingOut,
)

router = APIRouter(prefix="/api/groups", tags=["groups"])
log = logging.getLogger(__name__)

MAX_PHOTOS = 12
MAX_PHOTO_BYTES = 2_500_000
_DATA_URL = re.compile(r"^data:image/[a-z+.-]+;base64,(?P<data>[A-Za-z0-9+/=\s]+)$")


def _sniff_image(data: bytes) -> str | None:
    """The image type from its first bytes. The client's claimed type is never trusted."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _average(ratings: list[GroupRating]) -> float | None:
    return round(sum(r.stars for r in ratings) / len(ratings), 1) if ratings else None


def _group_out(group: GroupMeal, hall_name: str | None) -> GroupOut:
    return GroupOut(
        group_id=group.group_id, meal_date=group.meal_date, meal=group.meal,
        request_text=group.request_text, status=group.status, hall_id=group.hall_id, hall_name=hall_name,
        summary=group.summary, plates=[GroupPlateOut(**p) for p in group.plates or []],
        violations=group.violations, attempts=group.attempts, trace=group.trace, progress=group.progress,
        created_at=group.created_at,
        members=[
            GroupMemberOut(member_id=m.member_id, name=m.name, restrictions=sorted(m.restrictions or []),
                           preferences=m.preferences)
            for m in group.members
        ],
        photos=[
            GroupPhotoOut(photo_id=p.photo_id, caption=p.caption, created_at=p.created_at,
                          url=f"/api/groups/{group.group_id}/photos/{p.photo_id}")
            for p in group.photos
        ],
        ratings=sorted(
            (GroupRatingOut(member_id=r.member_id, stars=r.stars, comment=r.comment) for r in group.ratings),
            key=lambda r: r.member_id,
        ),
        average_rating=_average(group.ratings),
    )


def _hall_name(db: Session, hall_id: int | None) -> str | None:
    return db.scalar(select(DiningHall.name).where(DiningHall.hall_id == hall_id)) if hall_id else None


def _own_group(db: Session, user: User, group_id: int) -> GroupMeal:
    group = db.get(GroupMeal, group_id)
    if group is None or group.user_id != user.user_id:
        raise HTTPException(404, "Group meal not found")
    return group


def _expire_stale(db: Session, user: User) -> None:
    result = db.execute(
        update(GroupMeal)
        .where(GroupMeal.user_id == user.user_id, GroupMeal.status == "running",
               GroupMeal.created_at < func.now() - STALE_AFTER)
        .values(status="error", progress=None, summary="Planning was interrupted before it finished. Try again.")
    )
    if result.rowcount:
        db.commit()


@router.post("", response_model=GroupOut, status_code=202)
def create_group(
    body: GroupCreate,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm),
):
    """Start planning a group meal. Returns at once with status "running"; poll GET /api/groups/{id}."""
    served = meals_served(db, body.date)
    if not served:
        raise HTTPException(404, f"No menu data for {body.date.isoformat()}.")
    if body.meal not in served:
        raise HTTPException(422, f"meal must be one of: {', '.join(served)}")

    known = set(db.scalars(select(DietaryRestriction.code)))
    unknown = {code for m in body.members for code in m.restrictions} - known
    if unknown:
        raise HTTPException(422, f"Unknown restrictions: {', '.join(sorted(unknown))}")

    group = GroupMeal(
        user_id=user.user_id, meal_date=body.date, meal=body.meal, request_text=body.request,
        status="running", progress={"stage": "queued", "message": "Starting the planner", "turn": 0},
        members=[
            GroupMember(name=m.name.strip(), restrictions=sorted(set(m.restrictions)), preferences=m.preferences)
            for m in body.members
        ],
    )
    db.add(group)
    db.commit()
    db.refresh(group)
    background.add_task(build_group, group.group_id, llm)
    return _group_out(group, None)


def _ai_error(exc: Exception) -> str:
    if isinstance(exc, (anthropic.RateLimitError, openai.RateLimitError)):
        return "The AI service is rate limited. Try again in a minute."
    if isinstance(exc, (anthropic.APIConnectionError, openai.APIConnectionError)):
        return "Could not reach the AI service, or it took too long to answer. Try again."
    if isinstance(exc, (anthropic.APIStatusError, openai.APIStatusError)):
        return f"The AI service returned an error ({exc.status_code}). Try again."
    log.exception("group planning failed", exc_info=exc)
    return "Something went wrong while planning the group meal. Try again."


def build_group(group_id: int, llm: LLMClient) -> None:
    """Run the agent for a saved "running" group meal and store the outcome (or the error) on it."""
    settings = get_settings()
    with SessionLocal() as db:
        group = db.get(GroupMeal, group_id)
        members = [Member(m.member_id, m.name, frozenset(m.restrictions or []), m.preferences)
                   for m in group.members]

        def on_progress(progress: dict) -> None:
            with SessionLocal() as s:
                s.execute(update(GroupMeal)
                          .where(GroupMeal.group_id == group_id, GroupMeal.status == "running")
                          .values(progress=progress))
                s.commit()

        error = None
        try:
            tools = GroupTools(db, group.meal_date, group.meal, members)
            outcome = run_planner(
                llm, tools, group.request_text,
                max_submissions=settings.plan_max_submissions, max_turns=settings.plan_max_turns,
                tool_definitions=GROUP_TOOL_DEFINITIONS, system_prompt=GROUP_SYSTEM_PROMPT,
                intro=group_intro(tools, group.request_text), plan_model=GroupPlanInput,
                on_progress=on_progress,
            )
        except Exception as exc:  # noqa: BLE001 - every failure is stored on the row for the UI
            error = _ai_error(exc)

        db.refresh(group)
        if error:
            group.status = "error"
            group.summary = error
        else:
            _store_outcome(group, outcome, tools)
        group.progress = None
        db.commit()


def _store_outcome(group: GroupMeal, outcome: PlannerOutcome, tools: GroupTools) -> None:
    best = outcome.best
    group.status = outcome.status
    group.trace = outcome.trace
    group.attempts = [
        {"attempt_no": i, "passed": a.check.passed, "violations": [v.as_dict() for v in a.check.violations]}
        for i, a in enumerate(outcome.attempts, start=1)
    ]
    if not best:
        group.summary = outcome.error
        return

    group.summary = best.plan.get("summary") or outcome.error
    group.violations = [v.as_dict() for v in best.check.violations]
    hall_id = best.plan["hall_id"]
    group.hall_id = hall_id if hall_id in tools.hall_names else None
    plates = []
    for plate in best.plan["plates"]:
        items = []
        for it in plate["items"]:
            facts = tools.facts.get(it["rec_num"])
            items.append({
                "rec_num": it["rec_num"], "name": facts.name if facts else it["rec_num"],
                "servings": it["servings"],
                "calories": facts.calories if facts else None, "protein_g": facts.protein_g if facts else None,
                "tags": sorted(facts.tags) if facts else [],
            })
        plates.append({
            "member_id": plate["member_id"], "items": items,
            "totals": best.check.totals.get(str(plate["member_id"]), {}),
        })
    group.plates = plates


@router.get("", response_model=list[GroupListItem])
def list_groups(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _expire_stale(db, user)
    groups = db.scalars(
        select(GroupMeal).where(GroupMeal.user_id == user.user_id).order_by(GroupMeal.created_at.desc()).limit(30)
    ).all()
    halls = dict(db.execute(select(DiningHall.hall_id, DiningHall.name)).all())
    return [
        GroupListItem(
            group_id=g.group_id, meal_date=g.meal_date, meal=g.meal, status=g.status,
            hall_name=halls.get(g.hall_id), member_names=[m.name for m in g.members],
            average_rating=_average(g.ratings), created_at=g.created_at,
        )
        for g in groups
    ]


@router.get("/{group_id}", response_model=GroupOut)
def get_group(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _expire_stale(db, user)
    group = _own_group(db, user, group_id)
    return _group_out(group, _hall_name(db, group.hall_id))


@router.delete("/{group_id}", status_code=204)
def delete_group(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _own_group(db, user, group_id)
    # One statement; Postgres cascades to members, photos and ratings (ratings hang off both).
    db.execute(delete(GroupMeal).where(GroupMeal.group_id == group_id))
    db.commit()


# ── Photos ────────────────────────────────────────────────────────────────────

@router.post("/{group_id}/photos", response_model=GroupPhotoOut, status_code=201)
def add_photo(
    group_id: int, body: GroupPhotoIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    group = _own_group(db, user, group_id)
    if len(group.photos) >= MAX_PHOTOS:
        raise HTTPException(422, f"A group meal can have at most {MAX_PHOTOS} photos.")
    match = _DATA_URL.match(body.data_url)
    if not match:
        raise HTTPException(422, "Upload a JPEG, PNG or WebP image.")
    try:
        data = base64.b64decode(match["data"], validate=False)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "The image data is corrupted.") from None
    content_type = _sniff_image(data)
    if content_type is None:
        raise HTTPException(422, "Upload a JPEG, PNG or WebP image.")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "That photo is too large (2.5 MB at most).")

    photo = GroupPhoto(group_id=group.group_id, content_type=content_type, data=data, caption=body.caption.strip())
    db.add(photo)
    db.commit()
    db.refresh(photo)
    return GroupPhotoOut(photo_id=photo.photo_id, caption=photo.caption, created_at=photo.created_at,
                         url=f"/api/groups/{group.group_id}/photos/{photo.photo_id}")


def _own_photo(db: Session, user: User, group_id: int, photo_id: int, with_data: bool = False) -> GroupPhoto:
    _own_group(db, user, group_id)
    stmt = select(GroupPhoto).where(GroupPhoto.photo_id == photo_id, GroupPhoto.group_id == group_id)
    if with_data:
        stmt = stmt.options(undefer(GroupPhoto.data))
    photo = db.scalar(stmt)
    if photo is None:
        raise HTTPException(404, "Photo not found")
    return photo


@router.get("/{group_id}/photos/{photo_id}")
def get_photo(
    group_id: int, photo_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    photo = _own_photo(db, user, group_id, photo_id, with_data=True)
    return Response(
        content=photo.data,
        media_type=photo.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
            "Cache-Control": "private, max-age=86400",
        },
    )


@router.delete("/{group_id}/photos/{photo_id}", status_code=204)
def delete_photo(
    group_id: int, photo_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    db.delete(_own_photo(db, user, group_id, photo_id))
    db.commit()


# ── Ratings ───────────────────────────────────────────────────────────────────

@router.put("/{group_id}/ratings/{member_id}", response_model=GroupRatingOut)
def rate(
    group_id: int, member_id: int, body: GroupRatingIn,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """Set one member's rating of the meal (replaces their earlier one)."""
    group = _own_group(db, user, group_id)
    if member_id not in {m.member_id for m in group.members}:
        raise HTTPException(404, "Member not found")
    rating = db.get(GroupRating, (group_id, member_id))
    if rating is None:
        rating = GroupRating(group_id=group_id, member_id=member_id)
        db.add(rating)
    rating.stars = body.stars
    rating.comment = body.comment.strip()
    db.commit()
    return GroupRatingOut(member_id=member_id, stars=rating.stars, comment=rating.comment)
