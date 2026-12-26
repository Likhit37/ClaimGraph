import logging
import time
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import require_bearer_token
from app.db.models import Chunk, Claim, Claimant, Document, Policy
from app.db.session import get_db
from app.retrieval.pdf import (
    DEFAULT_PARSE_TIMEOUT_SECONDS,
    ParsedDocument,
    PDFCharLimitError,
    PDFContentError,
    PDFPageLimitError,
    PDFParserUnavailableError,
    PDFParseTimeoutError,
    PDFPasswordProtectedError,
    parse_pdf_bytes_with_timeout,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="ClaimGraph API", version="0.1.0")

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_PDF_CHARS = 500_000
MAX_CLAIM_FILES = 20
PDF_PARSE_TIMEOUT_SECONDS = DEFAULT_PARSE_TIMEOUT_SECONDS


# =============================================================================
# Schemas
# =============================================================================


class ClaimantCreate(BaseModel):
    id: str
    name: str
    phone: str | None = None
    bank_account: str | None = None


class ClaimantResponse(BaseModel):
    id: str
    name: str
    phone: str | None = None
    bank_account: str | None = None


class DocumentSummary(BaseModel):
    id: int
    filename: str
    sha256: str
    pages: int
    total_pages: int
    missing_pages: int
    chunks: int


class PolicyResponse(BaseModel):
    id: str
    holder_id: str
    vehicle_reg: str
    start_date: date
    end_date: date
    coverage_limit: Decimal
    deductible: Decimal
    document: DocumentSummary


class ClaimResponse(BaseModel):
    id: str
    policy_id: str
    claimant_id: str
    garage_id: str | None = None
    incident_date: date | None = None
    claimed_amount: Decimal | None = None
    description: str | None = None
    status: str
    documents: list[DocumentSummary]


# =============================================================================
# Helpers
# =============================================================================


def _sanitize_text(text: str) -> str:
    cleaned = text.replace("\x00", " ")
    return cleaned.encode("utf-8", "replace").decode("utf-8")


def _parse_pdf_upload(
    upload: UploadFile,
    *,
    timeout_seconds: float | None = None,
) -> tuple[int, ParsedDocument]:
    pdf_bytes = upload.file.read()
    filename = upload.filename or "document.pdf"
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"PDF '{filename}' exceeds the 10 MB limit.",
        )
    limit = PDF_PARSE_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
    if limit <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF '{filename}' exceeded the {PDF_PARSE_TIMEOUT_SECONDS:g}s parse time limit.",
        )
    try:
        total_pages, parsed = parse_pdf_bytes_with_timeout(
            pdf_bytes,
            filename=filename,
            timeout_seconds=limit,
            max_pages=MAX_PDF_PAGES,
            max_chars=MAX_PDF_CHARS,
        )
    except PDFParseTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except (PDFPageLimitError, PDFCharLimitError, PDFPasswordProtectedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except PDFParserUnavailableError as exc:
        logger.error("PDF parser unavailable for %r: %s", filename, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF parsing is temporarily unavailable. Please try again.",
        ) from exc
    except PDFContentError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error parsing PDF %r", filename)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="PDF parsing is temporarily unavailable. Please try again.",
        ) from exc

    if not parsed.pages:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF '{filename}' contains no extractable text.",
        )
    if sum(len(p.text) for p in parsed.pages) > MAX_PDF_CHARS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF '{filename}' exceeds {MAX_PDF_CHARS} characters.",
        )
    return total_pages, parsed


def _store_parsed_document(
    db: Session,
    total_pages: int,
    parsed: ParsedDocument,
    *,
    policy_id: str | None = None,
    claim_id: str | None = None,
) -> DocumentSummary:
    doc = Document(
        policy_id=policy_id,
        claim_id=claim_id,
        filename=parsed.filename,
        sha256=parsed.sha256,
    )
    db.add(doc)
    db.flush()

    for chunk in parsed.chunks:
        db.add(
            Chunk(
                document_id=doc.id,
                page=chunk.page,
                content=_sanitize_text(chunk.content),
            )
        )

    return DocumentSummary(
        id=doc.id,
        filename=doc.filename,
        sha256=doc.sha256,
        pages=len(parsed.pages),
        total_pages=total_pages,
        missing_pages=max(0, total_pages - len(parsed.pages)),
        chunks=len(parsed.chunks),
    )


# =============================================================================
# Routes
# =============================================================================


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/claimants",
    response_model=ClaimantResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_bearer_token)],
)
def create_claimant(
    payload: ClaimantCreate,
    db: Annotated[Session, Depends(get_db)],
) -> ClaimantResponse:
    claimant = Claimant(
        id=payload.id,
        name=payload.name,
        phone=payload.phone,
        bank_account=payload.bank_account,
    )
    db.add(claimant)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Claimant '{payload.id}' already exists.",
        ) from exc
    return ClaimantResponse(
        id=claimant.id,
        name=claimant.name,
        phone=claimant.phone,
        bank_account=claimant.bank_account,
    )


@app.post(
    "/policies",
    response_model=PolicyResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_bearer_token)],
)
def create_policy(
    id: Annotated[str, Form()],
    holder_id: Annotated[str, Form()],
    vehicle_reg: Annotated[str, Form()],
    start_date: Annotated[date, Form()],
    end_date: Annotated[date, Form()],
    coverage_limit: Annotated[Decimal, Form()],
    deductible: Annotated[Decimal, Form()],
    file: Annotated[UploadFile, File()],
    db: Annotated[Session, Depends(get_db)],
) -> PolicyResponse:
    # Parse before touching the DB so no connection is held while waiting or parsing.
    total_pages, parsed_doc = _parse_pdf_upload(file)

    policy = Policy(
        id=id,
        holder_id=holder_id,
        vehicle_reg=vehicle_reg,
        start_date=start_date,
        end_date=end_date,
        coverage_limit=coverage_limit,
        deductible=deductible,
    )
    db.add(policy)
    try:
        db.flush()
        doc_summary = _store_parsed_document(
            db, total_pages, parsed_doc, policy_id=policy.id
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Could not create policy '{id}' (duplicate id or missing holder '{holder_id}').",
        ) from exc

    return PolicyResponse(
        id=policy.id,
        holder_id=policy.holder_id,
        vehicle_reg=policy.vehicle_reg,
        start_date=policy.start_date,
        end_date=policy.end_date,
        coverage_limit=policy.coverage_limit,
        deductible=policy.deductible,
        document=doc_summary,
    )


@app.post(
    "/claims",
    response_model=ClaimResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_bearer_token)],
)
def create_claim(
    id: Annotated[str, Form()],
    policy_id: Annotated[str, Form()],
    claimant_id: Annotated[str, Form()],
    files: Annotated[list[UploadFile], File()],
    db: Annotated[Session, Depends(get_db)],
    garage_id: Annotated[str | None, Form()] = None,
    incident_date: Annotated[date | None, Form()] = None,
    claimed_amount: Annotated[Decimal | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
) -> ClaimResponse:
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one PDF file is required.",
        )
    if len(files) > MAX_CLAIM_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A claim may include at most {MAX_CLAIM_FILES} PDF files.",
        )

    # Parse all files under one wall-clock budget before touching the DB.
    deadline = time.monotonic() + PDF_PARSE_TIMEOUT_SECONDS
    parsed_docs: list[tuple[int, ParsedDocument]] = []
    for upload in files:
        remaining = deadline - time.monotonic()
        parsed_docs.append(_parse_pdf_upload(upload, timeout_seconds=remaining))

    claim = Claim(
        id=id,
        policy_id=policy_id,
        claimant_id=claimant_id,
        garage_id=garage_id,
        incident_date=incident_date,
        claimed_amount=claimed_amount,
        description=description,
        status="received",
    )
    db.add(claim)
    try:
        db.flush()
        doc_summaries = [
            _store_parsed_document(db, total_pages, parsed_doc, claim_id=claim.id)
            for total_pages, parsed_doc in parsed_docs
        ]
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Could not create claim '{id}' "
                f"(duplicate id or missing policy '{policy_id}' / claimant '{claimant_id}')."
            ),
        ) from exc

    return ClaimResponse(
        id=claim.id,
        policy_id=claim.policy_id,
        claimant_id=claim.claimant_id,
        garage_id=claim.garage_id,
        incident_date=claim.incident_date,
        claimed_amount=claim.claimed_amount,
        description=claim.description,
        status=claim.status,
        documents=doc_summaries,
    )
