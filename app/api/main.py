import os
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel
from pypdf import PdfReader
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import require_bearer_token
from app.db.models import Chunk, Claim, Claimant, Document, Policy
from app.db.session import get_db
from app.retrieval.embeddings import Embedder, GeminiEmbedder
from app.retrieval.pdf import parse_pdf_bytes

app = FastAPI(title="ClaimGraph API", version="0.1.0")

MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_PDF_CHARS = 500_000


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


def get_embedder() -> Embedder | None:
    if not os.getenv("GEMINI_API_KEY", "").strip():
        return None
    if not os.getenv("GEMINI_EMBEDDING_MODEL", "").strip():
        return None
    return GeminiEmbedder()


def _sanitize_text(text: str) -> str:
    cleaned = text.replace("\x00", " ")
    return cleaned.encode("utf-8", "replace").decode("utf-8")


def _parse_and_store_pdf(
    db: Session,
    upload: UploadFile,
    *,
    policy_id: str | None = None,
    claim_id: str | None = None,
    embedder: Embedder | None = None,
) -> DocumentSummary:
    pdf_bytes = upload.file.read()
    filename = upload.filename or "document.pdf"
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"PDF '{filename}' exceeds the 10 MB limit.",
        )
    try:
        total_pages = len(PdfReader(BytesIO(pdf_bytes)).pages)
        if total_pages > MAX_PDF_PAGES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"PDF '{filename}' exceeds {MAX_PDF_PAGES} pages.",
            )
        parsed = parse_pdf_bytes(pdf_bytes, filename=filename)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not parse PDF '{filename}': {exc}",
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
    embeddings: list[list[float] | None]
    if embedder is not None and sanitized_contents:
        try:
            embeddings = list(embedder.embed_texts(sanitized_contents))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Could not embed PDF '{filename}': {exc}",
            ) from exc
        if len(embeddings) != len(sanitized_contents):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    f"Could not embed PDF '{filename}': "
                    f"expected {len(sanitized_contents)} embeddings, "
                    f"got {len(embeddings)}."
                ),
            )
    else:
        embeddings = [None] * len(sanitized_contents)

    doc = Document(
        policy_id=policy_id,
        claim_id=claim_id,
        filename=parsed.filename,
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
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
) -> PolicyResponse:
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
        doc_summary = _parse_and_store_pdf(
            db, file, policy_id=policy.id, embedder=embedder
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
    embedder: Annotated[Embedder | None, Depends(get_embedder)],
    garage_id: Annotated[str | None, Form()] = None,
    incident_date: Annotated[date | None, Form()] = None,
    claimed_amount: Annotated[Decimal | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
) -> ClaimResponse:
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
        doc_summaries: list[DocumentSummary] = []
        for upload in files:
            doc_summaries.append(
                _parse_and_store_pdf(
                    db, upload, claim_id=claim.id, embedder=embedder
                )
            )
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
