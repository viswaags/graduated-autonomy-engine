from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.services.demo_seed import reset_demo_users

router = APIRouter(prefix="/demo", tags=["demo"])


class DemoResetResponse(BaseModel):
    message: str
    before: int
    after: int
    seed_data: list[dict]


@router.post("/reset", response_model=DemoResetResponse)
def reset_demo(db: Session = Depends(get_db)) -> DemoResetResponse:
    result = reset_demo_users(db)
    return DemoResetResponse(
        message="Demo data reset successfully",
        before=result["before"],
        after=result["after"],
        seed_data=result["seed_data"],
    )
