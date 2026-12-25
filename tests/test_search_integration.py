import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.retrieval.search import (
    full_text_search,
    hybrid_search,
    vector_search,
)

# =============================================================================
# Integration Gate
# =============================================================================

RUN_DB_TESTS = os.getenv("RUN_DB_TESTS") == "1"
DATABASE_URL = os.getenv("DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not (RUN_DB_TESTS and DATABASE_URL),
    reason="Requires RUN_DB_TESTS=1 and DATABASE_URL with pgvector tables",
)


# =============================================================================
# Live PostgreSQL Hybrid Search Tests
# =============================================================================


def test_hybrid_search_queries_and_policy_isolation():
    assert DATABASE_URL is not None
    engine = create_engine(DATABASE_URL)
    vec_match = [1.0] + [0.0] * 767
    vec_other = [0.0, 1.0] + [0.0] * 766
    vec_match_lit = "[" + ",".join(str(x) for x in vec_match) + "]"
    vec_other_lit = "[" + ",".join(str(x) for x in vec_other) + "]"

    with engine.connect() as conn:
        transaction = conn.begin()
        try:
            with Session(bind=conn) as db:
                db.execute(
                    text(
                        """
                        INSERT INTO claimants (id, name)
                        VALUES ('TEST-CLMNT', 'Test Claimant')
                        """
                    )
                )
                db.execute(
                    text(
                        """
                        INSERT INTO policies (
                            id, holder_id, vehicle_reg, start_date,
                            end_date, coverage_limit, deductible
                        ) VALUES
                        (
                            'TEST-POL-1', 'TEST-CLMNT', 'TS09AA1111',
                            '2026-01-01', '2026-12-31', 500000.00, 10000.00
                        ),
                        (
                            'TEST-POL-2', 'TEST-CLMNT', 'TS09BB2222',
                            '2026-01-01', '2026-12-31', 500000.00, 10000.00
                        )
                        """
                    )
                )
                db.execute(
                    text(
                        """
                        INSERT INTO claims (id, policy_id, claimant_id, status)
                        VALUES ('TEST-CLM-1', 'TEST-POL-1', 'TEST-CLMNT', 'received')
                        """
                    )
                )
                doc1 = db.execute(
                    text(
                        """
                        INSERT INTO documents (policy_id, filename, sha256)
                        VALUES ('TEST-POL-1', 'policy1.pdf', 'hash1')
                        RETURNING id
                        """
                    )
                ).scalar_one()
                doc2 = db.execute(
                    text(
                        """
                        INSERT INTO documents (policy_id, filename, sha256)
                        VALUES ('TEST-POL-2', 'policy2.pdf', 'hash2')
                        RETURNING id
                        """
                    )
                ).scalar_one()
                claim_doc = db.execute(
                    text(
                        """
                        INSERT INTO documents (policy_id, claim_id, filename, sha256)
                        VALUES ('TEST-POL-1', 'TEST-CLM-1', 'claim_note.pdf', 'hash3')
                        RETURNING id
                        """
                    )
                ).scalar_one()

                db.execute(
                    text(
                        """
                        INSERT INTO chunks (document_id, page, content, embedding)
                        VALUES
                        (
                            :doc1, 2,
                            'Driving under the influence of alcohol is excluded.',
                            CAST(:vec_match AS vector)
                        ),
                        (
                            :doc1, 3,
                            'Windshield damage is covered subject to deductible.',
                            CAST(:vec_other AS vector)
                        ),
                        (
                            :doc2, 1,
                            'Driving under the influence of alcohol is excluded.',
                            CAST(:vec_match AS vector)
                        ),
                        (
                            :claim_doc, 1,
                            'Claimant states alcohol should be covered.',
                            CAST(:vec_match AS vector)
                        )
                        """
                    ),
                    {
                        "doc1": doc1,
                        "doc2": doc2,
                        "claim_doc": claim_doc,
                        "vec_match": vec_match_lit,
                        "vec_other": vec_other_lit,
                    },
                )

                long_question = (
                    "Does this policy exclude alcohol accidents "
                    "on a rainy highway at midnight?"
                )
                fts_hits = full_text_search(db, long_question, "TEST-POL-1")
                vec_hits = vector_search(db, vec_match, "TEST-POL-1")
                hybrid_hits = hybrid_search(
                    db, long_question, vec_match, "TEST-POL-1", top_k=5
                )

                assert len(fts_hits) == 1
                assert fts_hits[0].filename == "policy1.pdf"
                assert fts_hits[0].page == 2

                assert all(h.filename == "policy1.pdf" for h in vec_hits)
                assert vec_hits[0].page == 2

                assert all(h.filename == "policy1.pdf" for h in hybrid_hits)
                assert hybrid_hits[0].page == 2
        finally:
            transaction.rollback()
    engine.dispose()
