from lightrag.api.db.parsed_variants_db import ParsedVariantsRepo


def test_parsed_variants_upsert_list_and_delete(tmp_path):
    repo = ParsedVariantsRepo(str(tmp_path / "variants.sqlite"))

    repo.upsert_variant(
        doc_id="doc-1",
        parser_engine="mineru",
        status="processed",
        storage_ref="workspace:mineru",
        parsed_at="2026-01-01T00:00:00+00:00",
    )
    repo.upsert_variant(
        doc_id="doc-1",
        parser_engine="docling",
        status="pending",
        storage_ref="workspace:docling",
    )

    variants = repo.list_variants("doc-1")

    assert [variant.parser_engine for variant in variants] == ["docling", "mineru"]
    assert variants[1].status == "processed"
    assert repo.delete_doc_variants("doc-1") == 2
    assert repo.list_variants("doc-1") == []
