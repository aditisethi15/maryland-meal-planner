from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import menus, plans, profile

app = FastAPI(title="Maryland Meal Planner API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(menus.router)
app.include_router(profile.router)
app.include_router(plans.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
