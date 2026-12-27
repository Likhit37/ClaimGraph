"""API routes for starting and reading claim assessment runs (Task 13)."""

import logging
import os
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import require_bearer_token
from app.db.models import Claim, Review, Run, RunStep
from app.db.session import SessionLocal, get_db
from app.graph.client import get_driver
from app.harness.llm import FREE_TIER, CountingGeminiClient
from app.harness.trace import Tracer
from app.retrieval.embeddings import GeminiEmbedder
from app.schemas.models import Recommendation
from app.workflow.adapters import (
    make_db_chunk_loader,
    make_db_policy_id_loader,
    make_hybrid_clause_retriever,
)
from app.workflow.checkpoints import postgres_checkpointer
from app.workflow.coverage import coverage_node
from app.workflow.extract import extract_node
from app.workflow.investigate import make_investigate_node
from app.workflow.pipeline import Step, build_pipeline, run_claim
from app.workflow.validate import validate_node

logger = logging.getLogger(__name__)

MAX_CLAIM_ID_LEN = 100


@dataclass(frozen=True)
class PipelineSteps:
    """Injected workflow steps passed to build_pipeline for one run."""

    extract: Step
    validate: Step
    coverage: Step
    investigate: Step
    tracer: Tracer | None = None


SessionFactory = Callable[[], Session]
CheckpointerFactory = Callable[[], AbstractContextManager[Any]]
StepFactory = Callable[[Session], PipelineSteps]

router = APIRouter(dependencies=[Depends(require_bearer_token)])


class RunAcceptedResponse(BaseModel):
    run_id: str
    claim_id: str
    status: str


class RunStatusResponse(BaseModel):
    run_id: str
    claim_id: str
    status: str
    recommendation: str | None = None
    payable: float | None = None
    coverage: str | None = None
    flags: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    review: dict[str, str | None] | None = None


def get_checkpointer_factory() -> CheckpointerFactory | None:
    """Opens the place paused runs are kept: the same database as everything else."""
    url = os.getenv("DATABASE_URL", "").strip()
    return partial(postgres_checkpointer, url) if url else None


def get_session_factory() -> SessionFactory:
    """Return a factory creating a fresh DB session for each background run."""
    return SessionLocal


MODEL_SETTINGS = ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_EMBEDDING_MODEL")


def build_steps(db: Session) -> PipelineSteps:
    """The real steps, reading through one session and writing one trace."""
    llm = CountingGeminiClient(pacer=FREE_TIER)
    embedder = GeminiEmbedder()
    tracer = Tracer(llm.used)
    return PipelineSteps(
        tracer=tracer,
        investigate=make_investigate_node(db, get_driver(), llm, tracer.add),
        extract=partial(extract_node, chunk_loader=make_db_chunk_loader(db), llm=llm),
        validate=validate_node,
        coverage=partial(
            coverage_node,
            policy_id_loader=make_db_policy_id_loader(db),
            retriever=make_hybrid_clause_retriever(db, embedder.embed_query),
            llm=llm,
        ),
    )


def get_step_factory() -> StepFactory | None:
    """The step builder, or None (so runs answer 503) without the model settings."""
    if not all(os.getenv(name, "").strip() for name in MODEL_SETTINGS):
        return None
    return build_steps


def _validate_claim_id(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Field 'claim_id' must not be empty.",
        )
    if len(cleaned) > MAX_CLAIM_ID_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field 'claim_id' exceeds {MAX_CLAIM_ID_LEN} characters.",
        )
    if "\x00" in cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Field 'claim_id' contains unsupported characters.",
        )
    try:
        cleaned.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Field 'claim_id' contains unsupported characters.",
        ) from exc
    return cleaned


def _parse_run_id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid run_id.",
        ) from exc


def _current_git_sha() -> str | None:
    raw = os.getenv("GIT_SHA", "").strip()
    return raw[:64] or None


def _save_trace(db: Session, run_id: uuid.UUID, tracer: Tracer | None) -> None:
    for step in tracer.steps if tracer else []:
        db.add(RunStep(run_id=run_id, **step))


def _execute_run(
    run_id: uuid.UUID,
    claim_id: str,
    session_factory: SessionFactory,
    step_factory: StepFactory,
    checkpoints: CheckpointerFactory | None = None,
) -> None:
    """Execute one claim run in its own DB session with tracing disabled."""
    db = session_factory()
    started = time.perf_counter()
    tracer = None
    try:
        steps = step_factory(db)
        tracer = steps.tracer
        with checkpoints() if checkpoints else nullcontext() as saver:
            pipeline = build_pipeline(
                extract=steps.extract,
                validate=steps.validate,
                coverage=steps.coverage,
                investigate=steps.investigate,
                checkpointer=saver,
                **({"record": tracer.add} if tracer else {}),
            )
            final_state = run_claim(pipeline, claim_id=claim_id, run_id=str(run_id))
        latency_ms = max(0, int((time.perf_counter() - started) * 1000))

        decision = final_state.get("decision")
        run = db.get(Run, run_id)
        if run is None:
            logger.error("Run %s disappeared before saving decision", run_id)
            return

        _save_trace(db, run_id, tracer)
        if decision is None:
            run.status = "failed"
            run.finished_at = datetime.now(UTC)
            db.add(
                RunStep(
                    run_id=run_id,
                    node="pipeline",
                    error="MissingDecision",
                    latency_ms=latency_ms,
                )
            )
        else:
            run.decision = decision.model_dump(mode="json")
            run.status = (
                "awaiting_review"
                if decision.recommendation is Recommendation.REVIEW
                else "completed"
            )
            run.finished_at = datetime.now(UTC)
            db.add(
                RunStep(
                    run_id=run_id,
                    node="pipeline",
                    output={"recommendation": decision.recommendation.value},
                    latency_ms=latency_ms,
                )
            )
        db.commit()
    except Exception as exc:  # noqa: BLE001
        latency_ms = max(0, int((time.perf_counter() - started) * 1000))
        # Log only the error type, never raw messages (may include claim text or keys).
        logger.error(
            "Workflow run %s failed for claim %r (error_type=%s)",
            run_id,
            claim_id,
            type(exc).__name__,
        )
        try:
            db.rollback()
            run = db.get(Run, run_id)
            if run is not None:
                run.status = "failed"
                run.finished_at = datetime.now(UTC)
                _save_trace(db, run_id, tracer)
                db.add(
                    RunStep(
                        run_id=run_id,
                        node="pipeline",
                        error=type(exc).__name__,
                        latency_ms=latency_ms,
                    )
                )
                db.commit()
        except Exception as cleanup_exc:  # noqa: BLE001
            logger.error(
                "Failed to record failure for run %s (error_type=%s)",
                run_id,
                type(cleanup_exc).__name__,
            )
            db.rollback()
    finally:
        db.close()


@router.post(
    "/claims/{claim_id}/runs",
    response_model=RunAcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_claim_run(
    claim_id: str,
    background_tasks: BackgroundTasks,
    db: Annotated[Session, Depends(get_db)],
    session_factory: Annotated[SessionFactory, Depends(get_session_factory)],
    step_factory: Annotated[StepFactory | None, Depends(get_step_factory)],
    checkpoints: Annotated[CheckpointerFactory | None, Depends(get_checkpointer_factory)],
) -> RunAcceptedResponse:
    clean_claim_id = _validate_claim_id(claim_id)
    if step_factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Assessment pipeline is not configured.",
        )

    claim = db.get(Claim, clean_claim_id)
    if claim is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Claim '{clean_claim_id}' not found.",
        )

    run = Run(
        id=uuid.uuid4(),
        claim_id=clean_claim_id,
        status="running",
        git_sha=_current_git_sha(),
    )
    db.add(run)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Could not start run for claim '{clean_claim_id}'.",
        ) from exc

    accepted = RunAcceptedResponse(
        run_id=str(run.id),
        claim_id=run.claim_id,
        status=run.status,
    )
    # Reading the run back opened a new transaction. Let go of it: the run starts
    # before this request is torn down, and making the saved-state tables waits
    # for every open transaction.
    db.close()
    background_tasks.add_task(
        _execute_run,
        run.id,
        clean_claim_id,
        session_factory,
        step_factory,
        checkpoints,
    )
    return accepted


@router.get(
    "/runs/{run_id}",
    response_model=RunStatusResponse,
)
def get_run(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
) -> RunStatusResponse:
    parsed_id = _parse_run_id(run_id)
    run = db.get(Run, parsed_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run '{parsed_id}' not found.",
        )

    decision = run.decision or {}
    review = None
    # Only a run that was sent to review and is finished can have an answer.
    if run.status == "completed" and decision.get("recommendation") == "review":
        row = db.scalars(select(Review).where(Review.run_id == run.id)).first()
        if row is not None:
            review = {"outcome": row.outcome, "reviewer": row.reviewer, "note": row.note}
    return RunStatusResponse(
        review=review,
        run_id=str(run.id),
        claim_id=run.claim_id,
        status=run.status,
        recommendation=decision.get("recommendation"),
        payable=decision.get("payable"),
        coverage=decision.get("coverage"),
        flags=list(decision.get("flags", [])),
        reasons=list(decision.get("reasons", [])),
        citations=list(decision.get("citations", [])),
        started_at=run.started_at,
        finished_at=run.finished_at,
    )
