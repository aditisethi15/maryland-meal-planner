from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.db import Base


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    # bcrypt hash; never returned by the API.
    password_hash: Mapped[str | None] = mapped_column(String(100))
    calorie_target: Mapped[int | None] = mapped_column(Integer)
    protein_target: Mapped[int | None] = mapped_column(Integer)
    carb_target: Mapped[int | None] = mapped_column(Integer)
    fat_target: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    restrictions: Mapped[list["DietaryRestriction"]] = relationship(
        secondary="user_restrictions", lazy="selectin"
    )


class DietaryRestriction(Base):
    __tablename__ = "dietary_restrictions"

    restriction_id: Mapped[int] = mapped_column(primary_key=True)
    # Machine name used by the checker, e.g. "dairy", "vegan", "halal".
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # "allergen" or "diet"
    type: Mapped[str] = mapped_column(String(20))


class UserRestriction(Base):
    __tablename__ = "user_restrictions"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    restriction_id: Mapped[int] = mapped_column(
        ForeignKey("dietary_restrictions.restriction_id", ondelete="CASCADE"), primary_key=True
    )


class DiningHall(Base):
    __tablename__ = "dining_halls"

    # UMD's own locationNum (19, 16, 51) so scraped data maps directly.
    hall_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(80))


class MenuItem(Base):
    __tablename__ = "menu_items"

    item_id: Mapped[int] = mapped_column(primary_key=True)
    # UMD's RecNumAndPort, e.g. "060064*2"; stable across days.
    rec_num: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    dietary_tags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)

    nutrition: Mapped["Nutrition | None"] = relationship(lazy="joined", uselist=False)


class Nutrition(Base):
    __tablename__ = "nutrition"

    item_id: Mapped[int] = mapped_column(
        ForeignKey("menu_items.item_id", ondelete="CASCADE"), primary_key=True
    )
    serving_size: Mapped[str | None] = mapped_column(String(60))
    calories: Mapped[float | None] = mapped_column(Numeric(7, 1))
    protein_g: Mapped[float | None] = mapped_column(Numeric(6, 1))
    carbs_g: Mapped[float | None] = mapped_column(Numeric(6, 1))
    fat_g: Mapped[float | None] = mapped_column(Numeric(6, 1))
    # NULL = the label had no allergen line, so allergen status is unknown.
    allergens: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    allergens_raw: Mapped[str | None] = mapped_column(Text)
    ingredients: Mapped[str | None] = mapped_column(Text)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MenuEntry(Base):
    __tablename__ = "menu_entries"
    __table_args__ = (
        UniqueConstraint("item_id", "hall_id", "date", "meal", "station"),
        Index("ix_menu_entries_lookup", "date", "hall_id", "meal"),
    )

    menu_entry_id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.item_id", ondelete="CASCADE"))
    hall_id: Mapped[int] = mapped_column(ForeignKey("dining_halls.hall_id"))
    date: Mapped[date] = mapped_column(Date)
    meal: Mapped[str] = mapped_column(String(20))
    station: Mapped[str] = mapped_column(String(80))

    item: Mapped[MenuItem] = relationship(lazy="joined")


class MealPlan(Base):
    __tablename__ = "meal_plans"
    __table_args__ = (Index("ix_meal_plans_user_created", "user_id", "created_at"),)

    plan_id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    plan_date: Mapped[date] = mapped_column(Date)
    # "day" or a single meal name ("Lunch").
    scope: Mapped[str] = mapped_column(String(20))
    request_text: Mapped[str] = mapped_column(Text)
    # "running" while the agent works, then "verified" | "best_effort" | "failed" | "error"
    status: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str | None] = mapped_column(Text)
    totals: Mapped[dict | None] = mapped_column(JSONB)
    violations: Mapped[list | None] = mapped_column(JSONB)
    # Tool calls the agent made, for the "how was this plan built" view.
    trace: Mapped[list | None] = mapped_column(JSONB)
    # While status == "running": what the agent is doing now (stage, message, turn, ...).
    progress: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list["MealPlanItem"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="MealPlanItem.plan_item_id"
    )
    attempts: Mapped[list["PlanAttempt"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="PlanAttempt.attempt_no"
    )


class MealPlanItem(Base):
    __tablename__ = "meal_plan_items"

    plan_item_id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("meal_plans.plan_id", ondelete="CASCADE"))
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.item_id"))
    hall_id: Mapped[int] = mapped_column(ForeignKey("dining_halls.hall_id"))
    meal: Mapped[str] = mapped_column(String(20))
    servings: Mapped[int] = mapped_column(Integer)

    item: Mapped[MenuItem] = relationship(lazy="joined")


class PlanAttempt(Base):
    """Every plan the agent submitted, including the ones the verifier rejected."""

    __tablename__ = "plan_attempts"

    attempt_id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("meal_plans.plan_id", ondelete="CASCADE"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    plan_json: Mapped[dict] = mapped_column(JSONB)
    violations: Mapped[list] = mapped_column(JSONB)
    passed: Mapped[bool] = mapped_column(Boolean)


class MealLog(Base):
    __tablename__ = "meal_logs"
    __table_args__ = (Index("ix_meal_logs_user_date", "user_id", "date"),)

    log_id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)
    meal: Mapped[str] = mapped_column(String(20))
    # Set when the log was created from a saved plan.
    plan_id: Mapped[int | None] = mapped_column(
        ForeignKey("meal_plans.plan_id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list["MealLogItem"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class MealLogItem(Base):
    __tablename__ = "meal_log_items"

    log_id: Mapped[int] = mapped_column(
        ForeignKey("meal_logs.log_id", ondelete="CASCADE"), primary_key=True
    )
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.item_id"), primary_key=True)
    servings: Mapped[float] = mapped_column(Numeric(4, 2), default=1)

    item: Mapped[MenuItem] = relationship(lazy="joined")


class Favorite(Base):
    __tablename__ = "favorites"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    item_id: Mapped[int] = mapped_column(
        ForeignKey("menu_items.item_id", ondelete="CASCADE"), primary_key=True
    )


class GroupMeal(Base):
    """A meal a group of friends eats together: one hall, one plate per member.

    Members are people the owner adds by name, not app accounts, so everything about
    a group meal (plan, photos, ratings) belongs to the owner and only they can see it.
    """

    __tablename__ = "group_meals"
    __table_args__ = (Index("ix_group_meals_user_created", "user_id", "created_at"),)

    group_id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"))
    meal_date: Mapped[date] = mapped_column(Date)
    meal: Mapped[str] = mapped_column(String(20))
    # A note for the whole group, e.g. "somewhere quick, we have a 1pm class".
    request_text: Mapped[str] = mapped_column(Text, default="")
    # "running" while the agent works, then "verified" | "best_effort" | "failed" | "error"
    status: Mapped[str] = mapped_column(String(20))
    hall_id: Mapped[int | None] = mapped_column(ForeignKey("dining_halls.hall_id"))
    summary: Mapped[str | None] = mapped_column(Text)
    # Snapshot of each member's plate: [{member_id, items: [...], totals: {...}}]
    plates: Mapped[list | None] = mapped_column(JSONB)
    violations: Mapped[list | None] = mapped_column(JSONB)
    # Every submission, including rejected ones: [{attempt_no, passed, violations}]
    attempts: Mapped[list | None] = mapped_column(JSONB)
    trace: Mapped[list | None] = mapped_column(JSONB)
    progress: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    members: Mapped[list["GroupMember"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="GroupMember.member_id"
    )
    photos: Mapped[list["GroupPhoto"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="GroupPhoto.photo_id"
    )
    ratings: Mapped[list["GroupRating"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class GroupMember(Base):
    __tablename__ = "group_members"

    member_id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("group_meals.group_id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    # Restriction codes (same as dietary_restrictions.code). These are enforced by the verifier;
    # the free-text preferences are only suggestions to the agent.
    restrictions: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    preferences: Mapped[str] = mapped_column(Text, default="")


class GroupPhoto(Base):
    __tablename__ = "group_photos"

    photo_id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("group_meals.group_id", ondelete="CASCADE"), index=True)
    # Sniffed from the bytes, never taken from the client.
    content_type: Mapped[str] = mapped_column(String(30))
    # Stored in Postgres: the host's disk is wiped on every redeploy. Deferred so listing a
    # group doesn't load every image.
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    caption: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GroupRating(Base):
    """One member's rating of the group meal."""

    __tablename__ = "group_ratings"
    __table_args__ = (CheckConstraint("stars BETWEEN 1 AND 5", name="ck_group_ratings_stars"),)

    group_id: Mapped[int] = mapped_column(
        ForeignKey("group_meals.group_id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[int] = mapped_column(
        ForeignKey("group_members.member_id", ondelete="CASCADE"), primary_key=True
    )
    stars: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(String(300), default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
