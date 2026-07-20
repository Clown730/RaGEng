import asyncio
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace


def import_real_api_module(module_name: str):
    sys.modules.pop(module_name, None)

    package_name, _, child_name = module_name.rpartition(".")
    package = sys.modules.get(package_name)
    if package is not None and hasattr(package, child_name):
        delattr(package, child_name)

    return importlib.import_module(module_name)


def load_document_routes(monkeypatch, tmp_path):
    monkeypatch.setenv("LIGHTRAG_AUTH_DB_PATH", str(tmp_path / "auth.sqlite"))
    config = import_real_api_module("lightrag.api.config")
    monkeypatch.setattr(
        config,
        "global_args",
        SimpleNamespace(
            token_secret="test-jwt-secret",
            jwt_algorithm="HS256",
            token_expire_hours=48,
            guest_token_expire_hours=24,
            auth_accounts="",
            working_dir=str(tmp_path),
            whitelist_paths="/health,/api/*",
            token_auto_renew=False,
            token_renew_threshold=0.5,
        ),
    )
    import_real_api_module("lightrag.api.auth")
    import_real_api_module("lightrag.api.utils_api")
    return import_real_api_module("lightrag.api.routers.document_routes")


class VariantRepo:
    def __init__(self):
        self.rows = []

    def upsert_variant(self, **kwargs):
        self.rows.append(kwargs)


def test_pipeline_index_file_variants_fans_out(monkeypatch, tmp_path):
    document_routes = load_document_routes(monkeypatch, tmp_path)
    calls = []

    async def fake_pipeline_index_file(
        rag, file_path: Path, track_id: str = None, parser_engine: str | None = None
    ):
        calls.append(
            {
                "workspace": getattr(rag, "workspace", ""),
                "file_path": file_path.name,
                "track_id": track_id,
                "parser_engine": parser_engine,
            }
        )

    monkeypatch.setattr(
        document_routes, "pipeline_index_file", fake_pipeline_index_file
    )

    repo = VariantRepo()
    variant = SimpleNamespace(workspace="default__parser_mineru")
    rag = SimpleNamespace(
        workspace="default",
        parser_variant_rags={"mineru": variant},
        parsed_variants=repo,
    )
    file_path = tmp_path / "sample.pdf"
    file_path.write_text("content", encoding="utf-8")

    asyncio.run(
        document_routes.pipeline_index_file_variants(rag, file_path, "track-upload")
    )

    assert calls == [
        {
            "workspace": "default",
            "file_path": "sample.pdf",
            "track_id": "track-upload",
            "parser_engine": None,
        },
        {
            "workspace": "default__parser_mineru",
            "file_path": "sample.pdf",
            "track_id": "track-upload:mineru",
            "parser_engine": "mineru",
        },
    ]
    assert [row["status"] for row in repo.rows] == ["pending", "enqueued"]
    assert all(row["parser_engine"] == "mineru" for row in repo.rows)


def test_pipeline_index_text_variants_fans_out(monkeypatch, tmp_path):
    document_routes = load_document_routes(monkeypatch, tmp_path)
    calls = []

    async def fake_pipeline_index_texts(
        rag,
        texts,
        file_sources=None,
        track_id: str = None,
        chunking=None,
    ):
        calls.append(
            {
                "workspace": getattr(rag, "workspace", ""),
                "texts": list(texts),
                "file_sources": list(file_sources),
                "track_id": track_id,
                "chunking": chunking,
            }
        )

    monkeypatch.setattr(
        document_routes, "pipeline_index_texts", fake_pipeline_index_texts
    )

    variant = SimpleNamespace(workspace="default__parser_docling")
    rag = SimpleNamespace(
        workspace="default",
        parser_variant_rags={"docling": variant},
    )

    asyncio.run(
        document_routes.pipeline_index_text_variants(
            rag,
            ["alpha"],
            file_sources=["notes.txt"],
            track_id="track-text",
            chunking=None,
        )
    )

    assert calls == [
        {
            "workspace": "default",
            "texts": ["alpha"],
            "file_sources": ["notes.txt"],
            "track_id": "track-text",
            "chunking": None,
        },
        {
            "workspace": "default__parser_docling",
            "texts": ["alpha"],
            "file_sources": ["notes.txt"],
            "track_id": "track-text:docling",
            "chunking": None,
        },
    ]
