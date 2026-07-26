from pathlib import Path

import pytest
from openpyxl import Workbook
from langchain_core.documents import Document

from travel_planner_agent.config import ServiceConfig
from travel_planner_agent.rag import travel_guide
from travel_planner_agent.rag.index_travel_guide import index_travel_guide
from travel_planner_agent.rag.travel_guide import GuideRow, load_travel_guide_rows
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


def test_retrieve_lodging_guide_context_queries_city_with_lodging_intent(monkeypatch):
    captured = {}

    def fake_retrieve(query, limit=5, config=None):
        captured["query"] = query
        captured["limit"] = limit
        return travel_guide.GuideRetrievalResult(
            status="available",
            snippets=[
                travel_guide.GuideSnippet(
                    content="\u957f\u6c99\u4f4f\u5bbf\u5efa\u8bae\uff1a\u4e94\u4e00\u5e7f\u573a\u65b9\u4fbf\u591c\u6e38\uff0c\u9ec4\u571f\u5cad\u9002\u5408\u9884\u7b97\u578b\u6362\u4e58\u3002",
                    metadata={"source": "fixture"},
                )
            ],
            message="ok",
        )

    monkeypatch.setattr(travel_guide, "retrieve_guide_context", fake_retrieve)

    result = travel_guide.retrieve_lodging_guide_context("\u957f\u6c99", limit=3)

    assert captured["query"] == "\u957f\u6c99 \u4f4f\u5bbf \u9152\u5e97 \u5546\u5708 \u4ea4\u901a \u591c\u6e38"
    assert captured["limit"] == 3
    assert result.status == "available"
    assert "\u9ec4\u571f\u5cad\u9002\u5408\u9884\u7b97\u578b\u6362\u4e58" in result.snippets[0].content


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


def test_requests_embedding_strips_langchain_provider_prefix(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"embedding": [0.1, 0.2]}]}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.requests.post", fake_post)

    embedding = travel_guide.RequestsEmbedding(
        ServiceConfig(
            embedding_base_url="https://embedding.example/v1",
            embedding_model="openai:Qwen/Qwen3-VL-Embedding-8B",
            embed_dimension=2,
        )
    )

    assert embedding.embed_query("lake transit") == [0.1, 0.2]
    assert captured["json"] == {"model": "Qwen/Qwen3-VL-Embedding-8B", "input": "lake transit"}


def test_requests_embedding_batches_documents(monkeypatch):
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"embedding": [0.1, 0.2]}, {"embedding": [0.3, 0.4]}]}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.requests.post", fake_post)

    embedding = travel_guide.RequestsEmbedding(
        ServiceConfig(
            embedding_base_url="https://embedding.example/v1",
            embedding_model="text-embedding-3-small",
            embed_dimension=2,
        )
    )

    assert embedding.embed_documents(["lake transit", "night market"]) == [[0.1, 0.2], [0.3, 0.4]]
    assert captured["json"] == {"model": "text-embedding-3-small", "input": ["lake transit", "night market"]}


def test_requests_embedding_retries_transient_stream_failures(monkeypatch):
    calls = {"count": 0}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"embedding": [0.1, 0.2]}]}

    def fake_post(url, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise travel_guide.requests.exceptions.ChunkedEncodingError("incomplete read")
        return FakeResponse()

    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.requests.post", fake_post)
    monkeypatch.setattr("travel_planner_agent.rag.travel_guide.time.sleep", lambda seconds: None)

    embedding = travel_guide.RequestsEmbedding(
        ServiceConfig(
            embedding_base_url="https://embedding.example/v1",
            embedding_model="text-embedding-3-small",
            embed_dimension=2,
        )
    )

    assert embedding.embed_query("lake transit") == [0.1, 0.2]
    assert calls["count"] == 2


def test_retrieve_travel_guide_context_labels_vector_store_failures_unavailable(monkeypatch):
    def failing_search(destination_city, limit, config):
        raise RuntimeError("Milvus unavailable")

    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.search_guide_rows",
        failing_search,
    )

    result = travel_guide.retrieve_travel_guide_context.invoke({"destination_city": "Hangzhou", "limit": 5})

    assert result.status == "unavailable"
    assert result.snippets == []
    assert "unavailable" in result.message.lower()


def test_index_travel_guide_loads_splits_embeds_upserts_and_flushes(tmp_path, monkeypatch):
    guide_path = tmp_path / "travel_guide.xlsx"
    guide_path.write_text("fake xlsx bytes", encoding="utf-8")
    calls = {}

    class FakeSplitter:
        def __init__(self, **kwargs):
            calls["splitter_kwargs"] = kwargs

        def split_documents(self, documents):
            calls["split_documents_input"] = documents
            return [
                Document(page_content="chunk 1", metadata=documents[0].metadata),
                Document(page_content="chunk 2", metadata=documents[1].metadata),
            ]

    class FakeEmbeddings:
        def embed_documents(self, texts):
            calls["embed_documents_input"] = texts
            return [[0.1, 0.2], [0.3, 0.4]]

    class FakeMilvusClient:
        def __init__(self, uri):
            calls["client_uri"] = uri

        def list_collections(self):
            return []

        def describe_collection(self, collection_name):
            return {
                "fields": [
                    {"name": "id", "is_primary": True},
                    {"name": "vector"},
                    {"name": "text"},
                ]
            }

        def create_collection(self, collection_name, dimension):
            calls["create_collection"] = {
                "collection_name": collection_name,
                "dimension": dimension,
            }

        def upsert(self, collection_name, data):
            calls["upsert"] = {"collection_name": collection_name, "data": data}

        def flush(self, collection_name):
            calls["flush"] = collection_name

        def load_collection(self, collection_name):
            calls["load_collection"] = collection_name

    def fake_init_embeddings(config):
        calls["init_embeddings_config"] = config
        return FakeEmbeddings()

    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.load_travel_guide_rows",
        lambda path: [
            GuideRow(content="raw row 1", metadata={"sheet": "Sheet", "row": "2"}),
            GuideRow(content="raw row 2", metadata={"sheet": "Sheet", "row": "3"}),
        ],
    )
    monkeypatch.setattr("travel_planner_agent.rag.index_travel_guide.RecursiveCharacterTextSplitter", FakeSplitter)
    monkeypatch.setattr("travel_planner_agent.rag.index_travel_guide.init_embeddings", fake_init_embeddings)
    monkeypatch.setattr("travel_planner_agent.rag.index_travel_guide.MilvusClient", FakeMilvusClient)

    result = index_travel_guide(
        guide_path,
        ServiceConfig(
            embedding_api_key="embedding-secret",
            embedding_base_url="https://embedding.example/v1",
            embedding_model="text-embedding-3-small",
            embed_dimension=2,
            milvus_uri="http://milvus.example:19530",
        ),
    )

    assert result.indexed is True
    assert result.document_count == 2
    assert calls["splitter_kwargs"] == {
        "chunk_size": 900,
        "chunk_overlap": 120,
        "separators": ["\n\n", "\n", "\u3002", ":"],
    }
    assert calls["split_documents_input"][0].page_content == "raw row 1"
    assert calls["split_documents_input"][0].metadata["sheet"] == "Sheet"
    assert calls["split_documents_input"][0].metadata["source_path"] == str(guide_path)
    assert calls["init_embeddings_config"].embedding_api_key == "embedding-secret"
    assert calls["init_embeddings_config"].embedding_base_url == "https://embedding.example/v1"
    assert calls["init_embeddings_config"].embedding_model == "text-embedding-3-small"
    assert calls["init_embeddings_config"].embed_dimension == 2
    assert calls["init_embeddings_config"].milvus_uri == "http://milvus.example:19530"
    assert calls["embed_documents_input"] == ["chunk 1", "chunk 2"]
    assert calls["create_collection"] == {
        "collection_name": "travel_guide",
        "dimension": 2,
    }
    assert calls["upsert"]["collection_name"] == "travel_guide"
    assert calls["upsert"]["data"][0]["id"] == 0
    assert calls["upsert"]["data"][0]["vector"] == [0.1, 0.2]
    assert calls["upsert"]["data"][0]["text"] == "chunk 1"
    assert calls["upsert"]["data"][1]["id"] == 1
    assert calls["upsert"]["data"][1]["vector"] == [0.3, 0.4]
    assert calls["upsert"]["data"][1]["text"] == "chunk 2"
    assert calls["flush"] == "travel_guide"
    assert calls["load_collection"] == "travel_guide"


def test_index_travel_guide_skips_rebuild_when_collection_already_exists(tmp_path, monkeypatch):
    guide_path = tmp_path / "travel_guide.xlsx"
    guide_path.write_text("fake xlsx bytes", encoding="utf-8")
    calls = []

    class FakeMilvusClient:
        def __init__(self, uri):
            calls.append(("client", uri))

        def has_collection(self, collection_name):
            calls.append(("has_collection", collection_name))
            return True

        def load_collection(self, collection_name):
            calls.append(("load_collection", collection_name))

    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.load_travel_guide_rows",
        lambda path: pytest.fail("existing index should not reload the spreadsheet"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.index_travel_guide.init_embeddings",
        lambda config: pytest.fail("existing index should not request embeddings"),
    )
    monkeypatch.setattr("travel_planner_agent.rag.index_travel_guide.MilvusClient", FakeMilvusClient)

    result = index_travel_guide(
        guide_path,
        ServiceConfig(embed_dimension=2, milvus_uri="http://milvus.example:19530"),
    )

    assert result.indexed is False
    assert result.reason == "existing"
    assert calls == [
        ("client", "http://milvus.example:19530"),
        ("has_collection", "travel_guide"),
        ("load_collection", "travel_guide"),
    ]


def test_runtime_retrieve_guide_snippets_only_runs_similarity_search(monkeypatch):
    calls = []

    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.load_travel_guide_rows",
        lambda path: pytest.fail("runtime retrieval must not read the spreadsheet"),
    )
    monkeypatch.setattr(
        "travel_planner_agent.rag.travel_guide.search_guide_rows",
        lambda destination_city, limit, config: (
            calls.append(("search_guide_rows", destination_city, limit)),
            [travel_guide.GuideRow("transit around the lake", {"source": "milvus"})],
        )[1],
    )

    snippets = travel_guide.retrieve_guide_snippets("Hangzhou", limit=3, config=ServiceConfig())

    assert calls == [("search_guide_rows", "Hangzhou", 3)]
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
