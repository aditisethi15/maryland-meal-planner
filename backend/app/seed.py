"""Seed reference data, the demo user, and every saved menu snapshot.

    python -m app.seed

Safe to run repeatedly; the backend container runs it on every start.
"""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.config import get_settings
from app.db import SessionLocal
from app.models import DietaryRestriction, User
from app.scraper.ingest import load_snapshot_file
from app.security import hash_password, verify_password

SNAPSHOT_DIR = Path(__file__).resolve().parent.parent / "data" / "snapshots"

RESTRICTIONS = [
    ("dairy", "Dairy", "allergen"),
    ("egg", "Egg", "allergen"),
    ("fish", "Fish", "allergen"),
    ("shellfish", "Shellfish", "allergen"),
    ("gluten", "Gluten / wheat", "allergen"),
    ("tree_nuts", "Tree nuts", "allergen"),
    ("peanuts", "Peanuts", "allergen"),
    ("soy", "Soy", "allergen"),
    ("sesame", "Sesame", "allergen"),
    ("pea_protein", "Pea protein", "allergen"),
    ("coconut", "Coconut", "allergen"),
    ("pork", "No pork", "diet"),
    ("alcohol", "No alcohol", "diet"),
    ("vegan", "Vegan", "diet"),
    ("vegetarian", "Vegetarian", "diet"),
    ("halal", "Halal", "diet"),
]

DEMO_EMAIL = "demo@terpmail.umd.edu"


def seed(load_snapshots: bool = True) -> None:
    with SessionLocal() as session:
        for code, name, kind in RESTRICTIONS:
            session.execute(
                insert(DietaryRestriction).values(code=code, name=name, type=kind)
                .on_conflict_do_update(index_elements=[DietaryRestriction.code],
                                       set_={"name": name, "type": kind})
            )
        demo = session.scalar(select(User).where(User.email == DEMO_EMAIL))
        if demo is None:
            demo = User(name="Demo Terp", email=DEMO_EMAIL, calorie_target=2400, protein_target=140)
            session.add(demo)
        # Keep the demo login in sync with DEMO_PASSWORD so graders always have a working account.
        if not verify_password(get_settings().demo_password, demo.password_hash):
            demo.password_hash = hash_password(get_settings().demo_password)
        session.commit()

        if not load_snapshots:
            return
        for path in sorted(SNAPSHOT_DIR.glob("*.json")):
            counts = load_snapshot_file(session, path)
            print(f"loaded {path.name}: {counts['items']} items, {counts['entries']} entries")


if __name__ == "__main__":
    seed()
