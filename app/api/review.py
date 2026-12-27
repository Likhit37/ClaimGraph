"""A person's answer to a paused run, and the trace of what a run did."""

import logging
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import require_bearer_token
from app.api.runs import CheckpointerFactory, _parse_run_id, get_checkpointer_factory
from app.db.models import Review, Run, RunStep
from app.db.session import get_db
from app.schemas.models import ReviewOutcome
from app.workflow.pipeline import resume_run

logger = logging.getLogger(__name__)

router = APIRouter(dependencies=[Depends(require_bearer_token)])

# PostgreSQL cannot hold a NUL character.
NO_NUL = r"^[^\x00]*$"


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    outcome: Literal["approve", "reject"]
    reviewer: str = Field(min_length=1, max_length=100, pattern=NO_NUL)
    note: str | None = Field(default=None, max_length=2000, pattern=NO_NUL)


class ReviewResponse(BaseModel):
    run_id: str
    status: str
    outcome: str
    reviewer: str


class TraceStep(BaseModel):
    node: str
    tool: str | None
    input: dict[str, Any] | None
    output: dict[str, Any] | None
    error: str | None
    tokens_in: int | None
    tokens_out: int | None
    latency_ms: int | None


class TraceResponse(BaseModel):
    run_id: str
    status: str
    steps: list[TraceStep]


def _find(db: Session, run_id: str, **how: Any) -> Run:
    parsed = _parse_run_id(run_id)
    run = db.get(Run, parsed, **how)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Run '{parsed}' not found.")
    return run


def _waiting(run: Run) -> None:
    if run.status != "awaiting_review":
        raise HTTPException(status.HTTP_409_CONFLICT, "This run is not waiting for review.")


@router.post("/runs/{run_id}/review", response_model=ReviewResponse)
def review_run(
    run_id: str,
    answer: ReviewRequest,
    db: Annotated[Session, Depends(get_db)],
    checkpoints: Annotated[CheckpointerFactory | None, Depends(get_checkpointer_factory)],
) -> ReviewResponse:
    _waiting(_find(db, run_id))
    if checkpoints is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Review is not configured.")
    # Let go before opening the saved state: making its tables waits for open
    # transactions, and this request's own would never close.
    db.rollback()

    review = ReviewOutcome(**answer.model_dump())
    try:
        with checkpoints() as saver:
            # The row is locked until the commit, so two reviewers cannot both answer.
            run = _find(db, run_id, with_for_update=True)
            _waiting(run)
            state = resume_run(saver, run_id=str(run.id), review=review)
    except HTTPException:
        db.rollback()
        raise
    except Exception as error:
        db.rollback()
        logger.error("Resuming run %s failed (error_type=%s)", run_id, type(error).__name__)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The run could not be resumed."
        ) from error
    if state is None:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This run has no saved state to resume.")

    run.status = "completed"
    db.add(Review(run_id=run.id, **review.model_dump()))
    db.add(RunStep(run_id=run.id, node="human_review", output={"outcome": review.outcome}))
    db.commit()
    return ReviewResponse(
        run_id=str(run.id), status="completed", outcome=review.outcome, reviewer=review.reviewer
    )


@router.get("/runs/{run_id}/trace", response_model=TraceResponse)
def get_trace(run_id: str, db: Annotated[Session, Depends(get_db)]) -> TraceResponse:
    run = _find(db, run_id)
    steps = db.scalars(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.id))
    return TraceResponse(
        run_id=str(run.id),
        status=run.status,
        steps=[
            TraceStep(**{name: getattr(step, name) for name in TraceStep.model_fields})
            for step in steps
        ],
    )
