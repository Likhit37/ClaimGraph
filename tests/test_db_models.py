from app.db.models import Base

# =============================================================================
# Schema Metadata Tests
# =============================================================================


def test_all_spec_tables_registered():
    expected = {
        "claimants",
        "policies",
        "claims",
        "documents",
        "chunks",
        "runs",
        "run_steps",
        "reviews",
    }
    assert expected.issubset(set(Base.metadata.tables.keys()))


def test_chunks_has_gin_index_and_vector_column():
    chunks_table = Base.metadata.tables["chunks"]
    index_names = {idx.name for idx in chunks_table.indexes}
    assert "ix_chunks_tsv" in index_names
    assert "embedding" in chunks_table.c
    assert "tsv" in chunks_table.c
