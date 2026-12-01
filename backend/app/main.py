from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import DEV_SECRET_KEY, get_settings
from app.routers import auth, favorites, logs, menus, plans, profile

settings = get_settings()
if settings.environment == "production" and settings.secret_key == DEV_SECRET_KEY:
    raise RuntimeError("Set SECRET_KEY before running with ENVIRONMENT=production.")

app = FastAPI(title="Maryland Meal Planner API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,  # the session is a cookie
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(menus.router)
app.include_router(profile.router)
app.include_router(plans.router)
app.include_router(logs.router)
app.include_router(favorites.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
