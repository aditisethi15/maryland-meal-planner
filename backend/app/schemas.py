from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    hall_id: int
    name: str


class RestrictionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    type: str


class ProfileOut(BaseModel):
    user_id: int
    name: str
    email: str
    calorie_target: int | None
    protein_target: int | None
    carb_target: int | None
    fat_target: int | None
    restrictions: list[str]


class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    calorie_target: int | None = Field(None, ge=800, le=6000)
    protein_target: int | None = Field(None, ge=0, le=400)
    carb_target: int | None = Field(None, ge=0, le=800)
    fat_target: int | None = Field(None, ge=0, le=300)
    restrictions: list[str] = []


class MenuItemOut(BaseModel):
    rec_num: str
    name: str
    station: str
    tags: list[str]
    serving_size: str | None
    calories: float | None
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None
    allergens: list[str] | None


class MenuOut(BaseModel):
    date: date
    hall_id: int
    meal: str
    items: list[MenuItemOut]


class MenuDaysOut(BaseModel):
    dates: list[date]
    meals: dict[str, list[str]]


class PlanRequest(BaseModel):
    date: date
    # "day" or a single meal name
    scope: str = "day"
    request: str = Field("", max_length=1000)


class PlanItemOut(BaseModel):
    rec_num: str
    name: str
    hall_id: int
    meal: str
    servings: int
    calories: float | None
    protein_g: float | None


class AttemptOut(BaseModel):
    attempt_no: int
    passed: bool
    violations: list[dict]
    plan: dict


class PlanOut(BaseModel):
    plan_id: int
    plan_date: date
    scope: str
    request_text: str
    status: str
    summary: str | None
    totals: dict | None
    violations: list | None
    trace: list | None
    progress: dict | None = None
    created_at: datetime
    items: list[PlanItemOut]
    attempts: list[AttemptOut]
    # True once the plan has been logged as eaten.
    logged: bool = False


class PlanListItem(BaseModel):
    plan_id: int
    plan_date: date
    scope: str
    status: str
    request_text: str
    created_at: datetime


# ── Auth ──────────────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=72)  # bcrypt only uses the first 72 bytes


class LoginRequest(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=72)


# ── Meal logs and progress ────────────────────────────────────────────────────

MealName = Literal["Breakfast", "Brunch", "Lunch", "Dinner", "Snack"]


class LogItemIn(BaseModel):
    rec_num: str = Field(max_length=40)
    servings: float = Field(1, gt=0, le=10)


class LogCreate(BaseModel):
    date: date
    meal: MealName
    items: list[LogItemIn] = Field(min_length=1, max_length=20)


class LogItemOut(BaseModel):
    rec_num: str
    name: str
    servings: float
    calories: float | None
    protein_g: float | None
    carbs_g: float | None
    fat_g: float | None


class LogOut(BaseModel):
    log_id: int
    date: date
    meal: str
    plan_id: int | None
    created_at: datetime
    items: list[LogItemOut]


class MacroTotals(BaseModel):
    calories: float
    protein_g: float
    carbs_g: float
    fat_g: float


class MacroTargets(BaseModel):
    calories: int | None
    protein_g: int | None
    carbs_g: int | None
    fat_g: int | None


class DayProgress(BaseModel):
    date: date
    totals: MacroTotals
    targets: MacroTargets
    logged_meals: list[str]
    # Logged items with missing nutrition; the totals leave them out.
    unknown_items: list[str]


class WeekProgress(BaseModel):
    start: date
    end: date
    targets: MacroTargets
    days: list[DayProgress]
    days_logged: int
    average: MacroTotals  # over days with at least one log


# ── Favorites ─────────────────────────────────────────────────────────────────

class FavoriteOut(BaseModel):
    rec_num: str
    name: str
    tags: list[str]
    calories: float | None
    protein_g: float | None
    allergens: list[str] | None
