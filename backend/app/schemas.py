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


# ── Group meals ───────────────────────────────────────────────────────────────

MAX_GROUP_MEMBERS = 8


class GroupMemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    restrictions: list[str] = Field(default_factory=list, max_length=20)
    preferences: str = Field("", max_length=500)


class GroupCreate(BaseModel):
    date: date
    meal: str
    request: str = Field("", max_length=500)
    members: list[GroupMemberIn] = Field(min_length=2, max_length=MAX_GROUP_MEMBERS)


class GroupMemberOut(BaseModel):
    member_id: int
    name: str
    restrictions: list[str]
    preferences: str


class GroupPlateItemOut(BaseModel):
    rec_num: str
    name: str
    servings: int
    calories: float | None
    protein_g: float | None
    tags: list[str] = []


class GroupPlateOut(BaseModel):
    member_id: int
    items: list[GroupPlateItemOut]
    totals: dict[str, float]


class GroupPhotoOut(BaseModel):
    photo_id: int
    caption: str
    created_at: datetime
    url: str


class GroupRatingIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=300)


class GroupRatingOut(BaseModel):
    member_id: int
    stars: int
    comment: str


class GroupPhotoIn(BaseModel):
    # A data: URL from the browser (it resizes the photo first). ~4 MB of base64 at most.
    data_url: str = Field(max_length=4_000_000)
    caption: str = Field("", max_length=200)


class GroupOut(BaseModel):
    group_id: int
    meal_date: date
    meal: str
    request_text: str
    status: str
    hall_id: int | None
    hall_name: str | None
    summary: str | None
    plates: list[GroupPlateOut]
    violations: list[dict] | None
    attempts: list[dict] | None
    trace: list[dict] | None
    progress: dict | None
    created_at: datetime
    members: list[GroupMemberOut]
    photos: list[GroupPhotoOut]
    ratings: list[GroupRatingOut]
    average_rating: float | None


class GroupListItem(BaseModel):
    group_id: int
    meal_date: date
    meal: str
    status: str
    hall_name: str | None
    member_names: list[str]
    average_rating: float | None
    created_at: datetime
