from pathlib import Path

import pytest
from openpyxl import Workbook

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.rag import travel_guide
from travel_planner_agent.rag.index_travel_guide import index_travel_guide
from travel_planner_agent.rag.travel_guide import load_travel_guide_rows


def test_load_travel_guide_rows_from_spreadsheet(tmp_path):
    guide_path = tmp_path / "travel_guide.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["destination", "tip"])
    sheet.append(["杭州", "Use public transit around the lake"])
    workbook.save(guide_path)
    workbook.close()

    rows = load_travel_guide_rows(guide_path)

    assert len(rows) > 0
    assert all(row.content for row in rows[:5])


def test_load_travel_guide_rows_closes_workbook_when_row_iteration_fails(monkeypatch):
    class BrokenSheet:
        title = "broken"

        def iter_rows(self, values_only):
            raise RuntimeError("row parsing failed")

    class Workbook:
        worksheets = [BrokenSheet()]
        closed = False

        def close(self):
            self.closed = True

    workbook = Workbook()
    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.load_workbook", lambda *args, **kwargs: workbook)

    with pytest.raises(RuntimeError, match="row parsing failed"):
        load_travel_guide_rows(Path("broken.xlsx"))

    assert workbook.closed is True


def test_retrieve_travel_guide_context_returns_typed_snippets(monkeypatch):
    from travel_planner_agent.rag import travel_guide

    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.retrieve_guide_context",
        lambda destination_city, limit=5, config=None: travel_guide.GuideRetrievalResult(
            status="available",
            snippets=[
                travel_guide.GuideSnippet(content="night market tip", metadata={"source": "milvus"})
            ],
            message="available",
        ),
    )

    result = travel_guide.retrieve_travel_guide_context.invoke(
        {"destination_city": "Hangzhou", "limit": 5}
    )

    assert result.status == "available"
    assert result.snippets == [travel_guide.GuideSnippet(content="night market tip", metadata={"source": "milvus"})]


def test_requests_embedding_uses_embedding_configuration_and_bearer_auth(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"embedding": [0.1, 0.2]}]}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.requests.post", fake_post)

    embedding = travel_guide.RequestsEmbedding(
        ServiceConfig(
            embedding_api_key="embedding-secret",
            embedding_base_url="https://embedding.example/v1",
            embedding_model="text-embedding-3-small",
            embed_dimension=2,
        )
    )

    assert embedding.embed_query("lake transit") == [0.1, 0.2]
    assert captured["url"] == "https://embedding.example/v1/embeddings"
    assert captured["headers"] == {"Authorization": "Bearer embedding-secret"}
    assert captured["json"] == {"model": "text-embedding-3-small", "input": "lake transit"}


def test_retrieve_travel_guide_context_labels_vector_store_failures_unavailable(monkeypatch):
    def failing_vector_store(config, recreate=False):
        raise RuntimeError("Milvus unavailable")

    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.build_milvus_vector_store",
        failing_vector_store,
    )

    result = travel_guide.retrieve_travel_guide_context.invoke({"destination_city": "Hangzhou", "limit": 5})

    assert result.status == "unavailable"
    assert result.snippets == []
    assert "unavailable" in result.message.lower()


def test_index_travel_guide_upserts_rows_when_metadata_is_missing(tmp_path, monkeypatch):
    guide_path = tmp_path / "travel_guide.xlsx"
    guide_path.write_text("fake xlsx bytes", encoding="utf-8")
    added_documents = []
    written_metadata = []

    class FakeVectorStore:
        def add_documents(self, documents):
            added_documents.extend(documents)

    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.load_travel_guide_rows",
        lambda path: [
            travel_guide.GuideRow("destination: Hangzhou\ntip: transit", {"sheet": "Sheet", "row": "2"})
        ],
    )
    monkeypatch.setattr("travel_planner_agent.rag.index_travel_guide.read_index_metadata", lambda config: None)
    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.build_milvus_vector_store",
        lambda config, recreate: FakeVectorStore(),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.write_index_metadata",
        lambda config, metadata: written_metadata.append(metadata),
    )

    result = index_travel_guide(
        guide_path,
        ServiceConfig(embedding_model="embed-v1", embed_dimension=1536),
    )

    assert result.indexed is True
    assert result.document_count == 1
    assert added_documents[0].page_content == "destination: Hangzhou\ntip: transit"
    assert added_documents[0].metadata["source_path"] == str(guide_path)
    assert written_metadata[0]["embedding_model"] == "embed-v1"
    assert written_metadata[0]["embedding_dimension"] == "1536"


def test_index_travel_guide_skips_when_fingerprint_matches(tmp_path, monkeypatch):
    guide_path = tmp_path / "travel_guide.xlsx"
    guide_path.write_text("fake xlsx bytes", encoding="utf-8")
    config = ServiceConfig(embedding_model="embed-v1", embed_dimension=1536)
    expected_metadata = {
        **travel_guide.source_fingerprint(guide_path),
        "embedding_model": "embed-v1",
        "embedding_dimension": "1536",
        "schema_version": "1",
    }

    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.read_index_metadata",
        lambda loaded_config: expected_metadata,
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.load_travel_guide_rows",
        lambda path: pytest.fail("runtime should skip spreadsheet loading when metadata matches"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.build_milvus_vector_store",
        lambda config, recreate: pytest.fail("runtime should skip vector store writes when metadata matches"),
    )

    result = index_travel_guide(guide_path, config)

    assert result.indexed is False
    assert result.reason == "up_to_date"


def test_runtime_retrieve_guide_snippets_only_runs_similarity_search(monkeypatch):
    calls = []

    class FakeDocument:
        page_content = "transit around the lake"
        metadata = {"source": "milvus"}

    class FakeVectorStore:
        def similarity_search(self, query, k):
            calls.append(("similarity_search", query, k))
            return [FakeDocument()]

        def add_documents(self, documents):
            pytest.fail("runtime retrieval must not upsert documents")

    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.load_travel_guide_rows",
        lambda path: pytest.fail("runtime retrieval must not read the spreadsheet"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.build_milvus_vector_store",
        lambda config, recreate=False: FakeVectorStore(),
    )

    snippets = travel_guide.retrieve_guide_snippets("Hangzhou", limit=3, config=ServiceConfig())

    assert calls == [("similarity_search", "Hangzhou", 3)]
    assert snippets == [travel_guide.GuideRow("transit around the lake", {"source": "milvus"})]


def test_runtime_tool_does_not_call_offline_indexer_or_spreadsheet_loader(monkeypatch):
    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.retrieve_guide_context",
        lambda destination_city, limit=5, config=None: travel_guide.GuideRetrievalResult(
            status="available",
            snippets=[
                travel_guide.GuideSnippet(content="night market tip", metadata={"source": "milvus"})
            ],
            message="available",
        ),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.index_travel_guide",
        lambda *args, **kwargs: pytest.fail("runtime tool must not call offline indexing"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.load_travel_guide_rows",
        lambda path: pytest.fail("runtime tool must not read the spreadsheet"),
    )

    result = travel_guide.retrieve_travel_guide_context.invoke({"destination_city": "Hangzhou", "limit": 5})

    assert result.status == "available"
    assert result.snippets == [travel_guide.GuideSnippet(content="night market tip", metadata={"source": "milvus"})]
    assert isinstance(result.snippets[0], travel_guide.GuideSnippet)
