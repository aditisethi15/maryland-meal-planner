from datetime import date, datetime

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
    created_at: datetime
    items: list[PlanItemOut]
    attempts: list[AttemptOut]


class PlanListItem(BaseModel):
    plan_id: int
    plan_date: date
    scope: str
    status: str
    request_text: str
    created_at: datetime
