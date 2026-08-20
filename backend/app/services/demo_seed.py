from sqlalchemy import delete, func
from sqlalchemy.orm import Session

from app.models.demo_users import DemoUser

SEED_DATA: list[dict] = [
    {"user_id": 101, "name": "Viswa", "email": "viswa@example.com", "department": "CSE", "active": True},
    {"user_id": 102, "name": "Arun", "email": "arun@example.com", "department": "AI", "active": True},
    {"user_id": 103, "name": "Priya", "email": "priya@example.com", "department": "CSE", "active": False},
    {"user_id": 104, "name": "Kumar", "email": "kumar@example.com", "department": "IT", "active": False},
    {"user_id": 105, "name": "Ravi", "email": "ravi@example.com", "department": "ECE", "active": False},
]


def seed_demo_users(db: Session) -> list[DemoUser]:
    db.execute(delete(DemoUser))
    db.flush()
    users = []
    for row in SEED_DATA:
        user = DemoUser(**row)
        db.add(user)
        users.append(user)
    db.flush()
    return users


def reset_demo_users(db: Session) -> dict:
    before = db.execute(func.count(DemoUser.user_id)).scalar() or 0
    seed_demo_users(db)
    after = db.execute(func.count(DemoUser.user_id)).scalar() or 0
    db.commit()
    return {"before": before, "after": after, "seed_data": SEED_DATA}
