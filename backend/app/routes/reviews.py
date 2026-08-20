import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.workflow import ReviewItem, WorkflowResponse
from app.services.workflow import approve_review, list_reviews, reject_review


router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("", response_model=list[ReviewItem])
def get_reviews(db: Session = Depends(get_db)) -> list[ReviewItem]:
    return list_reviews(db)


@router.post("/{review_id}/approve", response_model=WorkflowResponse)
def approve_review_item(
    review_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    return approve_review(review_id, db)


@router.post("/{review_id}/reject", response_model=WorkflowResponse)
def reject_review_item(
    review_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    return reject_review(review_id, db)
