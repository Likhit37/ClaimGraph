import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import require_bearer_token
from app.api.graph import router as graph_router
from app.api.review import router as review_router
from app.api.runs import router as runs_router
from app.db.models import Chunk, Claim, Claimant, Document, Policy
from app.db.session import get_db
from app.retrieval.embeddings import Embedder, GeminiEmbedder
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


def _normalized_embedding_model() -> str:
    return os.getenv("GEMINI_EMBEDDING_MODEL", "").strip().removeprefix("models/").strip()


def _warn_if_embeddings_unconfigured() -> None:
    missing: list[str] = []
    if not os.getenv("GEMINI_API_KEY", "").strip():
        missing.append("GEMINI_API_KEY")
    if not _normalized_embedding_model():
        missing.append("GEMINI_EMBEDDING_MODEL")
    if missing:
        logger.warning(
            "Embedding configuration missing (%s); uploads will be stored without embeddings.",
            ", ".join(missing),
        )


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _warn_if_embeddings_unconfigured()
    yield


app = FastAPI(title="ClaimGraph API", version="0.1.0", lifespan=lifespan)
app.include_router(runs_router)
app.include_router(graph_router)
app.include_router(review_router)

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_PDF_CHARS = 500_000
MAX_CLAIM_FILES = 20
PDF_PARSE_TIMEOUT_SECONDS = DEFAULT_PARSE_TIMEOUT_SECONDS
MAX_ID_LEN = 100
MAX_TEXT_LEN = 500
MAX_DESC_LEN = 5_000
MAX_FILENAME_LEN = 128
MAX_AMOUNT = Decimal("9999999999.99")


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


def get_embedder() -> Embedder | None:
    if not os.getenv("GEMINI_API_KEY", "").strip():
        return None
    if not _normalized_embedding_model():
        return None
    return GeminiEmbedder()


def _sanitize_text(text: str) -> str:
    cleaned = text.replace("\x00", " ")
    return cleaned.encode("utf-8", "replace").decode("utf-8")


def _reject_unsupported_chars(value: str, field: str) -> None:
    if "\x00" in value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' contains unsupported characters.",
        )
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' contains unsupported characters.",
        ) from exc


def _validate_text(value: str, field: str, *, max_len: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' must not be empty.",
        )
    if len(cleaned) > max_len:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' exceeds {max_len} characters.",
        )
    _reject_unsupported_chars(cleaned, field)
    return cleaned


def _validate_optional_text(
    value: str | None, field: str, *, max_len: int
) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' exceeds {max_len} characters.",
        )
    if not cleaned:
        return None
    _reject_unsupported_chars(cleaned, field)
    return cleaned


def _validate_amount(value: Decimal, field: str) -> Decimal:
    if not value.is_finite():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' must be a finite number.",
        )
    if value < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' must not be negative.",
        )
    if value > MAX_AMOUNT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' exceeds the maximum allowed amount.",
        )
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Field '{field}' must have at most two decimal places.",
        )
    if value == 0:
        return Decimal("0.00")
    return value


def _safe_filename(raw: str | None) -> str:
    base = PurePosixPath((raw or "").replace("\\", "/")).name
    base = "".join(ch for ch in base if ch >= " " and ch != "\x7f").strip()
    if not base or base in {".", ".."}:
        return "document.pdf"
    return base[:MAX_FILENAME_LEN]

def _parse_pdf_upload(
    upload: UploadFile,
    *,
    timeout_seconds: float | None = None,
    parse_elapsed_out: list[float] | None = None,
) -> tuple[str, int, ParsedDocument, list[str]]:
    pdf_bytes = upload.file.read()
    filename = _safe_filename(upload.filename)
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
            parse_elapsed_out=parse_elapsed_out,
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
    sanitized_contents = [_sanitize_text(chunk.content) for chunk in parsed.chunks]
    return filename, total_pages, parsed, sanitized_contents


def _embed_pdf_chunks(
    filename: str,
    sanitized_contents: list[str],
    embedder: Embedder | None,
) -> list[list[float] | None]:
    if embedder is None or not sanitized_contents:
        return [None] * len(sanitized_contents)
    try:
        embeddings = list(embedder.embed_texts(sanitized_contents))
    except Exception as exc:
        status_code = (
            exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError)
            else None
        )
        # Never log exc text: it may include URLs, model names, or a malformed API key.
        logger.error(
            "Embedding failed for PDF %r (error_type=%s, status_code=%s)",
            filename,
            type(exc).__name__,
            status_code,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not embed PDF '{filename}': embedding service failed.",
        ) from exc
    if len(embeddings) != len(sanitized_contents):
        logger.error(
            "Embedding count mismatch for PDF %r (expected=%d, got=%d)",
            filename,
            len(sanitized_contents),
            len(embeddings),
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not embed PDF '{filename}': embedding service failed.",
        )
    return embeddings


def _store_embedded_document(
    db: Session,
    filename: str,
    total_pages: int,
    parsed: Any,
    sanitized_contents: list[str],
    embeddings: list[list[float] | None],
    *,
    policy_id: str | None = None,
    claim_id: str | None = None,
) -> DocumentSummary:
    doc = Document(
        policy_id=policy_id,
        claim_id=claim_id,
        filename=filename,
        sha256=parsed.sha256,
    )
    db.add(doc)
    db.flush()

    for chunk, content, vector in zip(
        parsed.chunks, sanitized_contents, embeddings, strict=True
    ):
        db.add(
            Chunk(
                document_id=doc.id,
                page=chunk.page,
                content=content,
                embedding=vector,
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


@app.get("/health")
async def health() -> dict[str, str]:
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
    claimant_id = _validate_text(payload.id, "id", max_len=MAX_ID_LEN)
    name = _validate_text(payload.name, "name", max_len=MAX_TEXT_LEN)
    phone = _validate_optional_text(payload.phone, "phone", max_len=MAX_TEXT_LEN)
    bank_account = _validate_optional_text(
        payload.bank_account, "bank_account", max_len=MAX_TEXT_LEN
    )
    claimant = Claimant(
        id=claimant_id,
        name=name,
        phone=phone,
        bank_account=bank_account,
    )
    db.add(claimant)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Claimant '{claimant_id}' already exists.",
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
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
) -> PolicyResponse:
    policy_id = _validate_text(id, "id", max_len=MAX_ID_LEN)
    clean_holder = _validate_text(holder_id, "holder_id", max_len=MAX_ID_LEN)
    clean_reg = _validate_text(vehicle_reg, "vehicle_reg", max_len=MAX_TEXT_LEN)
    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Policy end_date must not be before start_date.",
        )
    clean_limit = _validate_amount(coverage_limit, "coverage_limit")
    clean_deductible = _validate_amount(deductible, "deductible")

    # Parse first, then check DB preconditions and release the read transaction before embedding.
    filename, total_pages, parsed, sanitized_contents = _parse_pdf_upload(file)
    if db.get(Policy, policy_id) is not None or db.get(Claimant, clean_holder) is None:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Could not create policy '{policy_id}' (duplicate id or missing holder '{clean_holder}').",
        )
    db.rollback()

    embeddings = _embed_pdf_chunks(filename, sanitized_contents, embedder)

    policy = Policy(
        id=policy_id,
        holder_id=clean_holder,
        vehicle_reg=clean_reg,
        start_date=start_date,
        end_date=end_date,
        coverage_limit=clean_limit,
        deductible=clean_deductible,
    )
    db.add(policy)
    try:
        db.flush()
        doc_summary = _store_embedded_document(
            db,
            filename,
            total_pages,
            parsed,
            sanitized_contents,
            embeddings,
            policy_id=policy.id,
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Could not create policy '{policy_id}' (duplicate id or missing holder '{clean_holder}').",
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
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
    garage_id: Annotated[str | None, Form()] = None,
    incident_date: Annotated[date | None, Form()] = None,
    claimed_amount: Annotated[Decimal | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
) -> ClaimResponse:
    claim_id = _validate_text(id, "id", max_len=MAX_ID_LEN)
    clean_policy = _validate_text(policy_id, "policy_id", max_len=MAX_ID_LEN)
    clean_claimant = _validate_text(claimant_id, "claimant_id", max_len=MAX_ID_LEN)
    clean_garage = _validate_optional_text(garage_id, "garage_id", max_len=MAX_ID_LEN)
    clean_desc = _validate_optional_text(
        description, "description", max_len=MAX_DESC_LEN
    )
    clean_amount = (
        _validate_amount(claimed_amount, "claimed_amount")
        if claimed_amount is not None
        else None
    )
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

    # Parse all files under one parse-only budget (excluding queue wait/spawn) before touching DB.
    remaining_parse_budget = PDF_PARSE_TIMEOUT_SECONDS
    parsed_uploads: list[tuple[str, int, ParsedDocument, list[str]]] = []
    for upload in files:
        elapsed_box: list[float] = []
        call_started = time.monotonic()
        filename, total_pages, parsed_doc, sanitized_contents = _parse_pdf_upload(
            upload,
            timeout_seconds=remaining_parse_budget,
            parse_elapsed_out=elapsed_box,
        )
        spent = elapsed_box[0] if elapsed_box else max(0.0, time.monotonic() - call_started)
        remaining_parse_budget = max(0.0, remaining_parse_budget - spent)
        parsed_uploads.append((filename, total_pages, parsed_doc, sanitized_contents))

    # Check DB preconditions and release the read transaction before calling the embedding service.
    if (
        db.get(Claim, claim_id) is not None
        or db.get(Policy, clean_policy) is None
        or db.get(Claimant, clean_claimant) is None
    ):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Could not create claim '{claim_id}' "
                f"(duplicate id or missing policy '{clean_policy}' / claimant '{clean_claimant}')."
            ),
        )
    db.rollback()

    # Embed all files before the first DB write so no DB connection is held while waiting.
    embedded_uploads = [
        (
            filename,
            total_pages,
            parsed,
            sanitized_contents,
            _embed_pdf_chunks(filename, sanitized_contents, embedder),
        )
        for filename, total_pages, parsed, sanitized_contents in parsed_uploads
    ]

    claim = Claim(
        id=claim_id,
        policy_id=clean_policy,
        claimant_id=clean_claimant,
        garage_id=clean_garage,
        incident_date=incident_date,
        claimed_amount=clean_amount,
        description=clean_desc,
        status="received",
    )
    db.add(claim)
    try:
        db.flush()
        doc_summaries = [
            _store_embedded_document(
                db,
                filename,
                total_pages,
                parsed,
                sanitized_contents,
                embeddings,
                claim_id=claim.id,
            )
            for filename, total_pages, parsed, sanitized_contents, embeddings in embedded_uploads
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
                f"Could not create claim '{claim_id}' "
                f"(duplicate id or missing policy '{clean_policy}' / claimant '{clean_claimant}')."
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
