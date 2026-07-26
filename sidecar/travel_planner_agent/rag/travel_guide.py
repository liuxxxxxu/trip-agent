from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Literal

import requests
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.tools import StructuredTool
from openpyxl import load_workbook
from pydantic import BaseModel, Field

from travel_planner_agent.config import ServiceConfig, load_service_config, split_provider_model

COLLECTION_NAME = "travel_guide"
INDEX_SCHEMA_VERSION = "1"
METADATA_MARKER = "__travel_guide_index_metadata__"
EMBEDDING_BATCH_SIZE = 16
EMBEDDING_REQUEST_ATTEMPTS = 3


@dataclass(frozen=True)
class GuideRow:
    content: str
    metadata: dict[str, str]


class GuideSnippet(BaseModel):
    content: str
    metadata: dict[str, str]


class GuideRetrievalResult(BaseModel):
    status: Literal["available", "no_context", "unavailable"]
    snippets: list[GuideSnippet] = Field(default_factory=list)
    message: str


def load_travel_guide_rows(path: Path) -> list[GuideRow]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    rows: list[GuideRow] = []

    try:
        for sheet in workbook.worksheets:
            iterator = sheet.iter_rows(values_only=True)
            headers = [str(cell).strip() if cell is not None else "" for cell in next(iterator, [])]
            for row_index, row in enumerate(iterator, start=2):
                pairs = []
                for header, value in zip(headers, row):
                    if header and value is not None:
                        pairs.append(f"{header}: {value}")
                content = "\n".join(pairs).strip()
                if content:
                    rows.append(GuideRow(content=content, metadata={"sheet": sheet.title, "row": str(row_index)}))
    finally:
        workbook.close()

    return rows


class RequestsEmbedding(Embeddings):
    def __init__(self, config: ServiceConfig):
        self.config = config

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        embeddings: list[list[float]] = []
        for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            embeddings.extend(self._embed_batch(texts[start : start + EMBEDDING_BATCH_SIZE]))
        return embeddings

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        return self._request_embeddings(text)[0]

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        return self._request_embeddings(texts)

    def _request_embeddings(self, input_value: str | list[str]) -> list[list[float]]:
        base_url = self.config.embedding_base_url or self.config.llm_url
        if not base_url or not self.config.embedding_model:
            raise RuntimeError("Embedding provider configuration is unavailable.")
        headers = None
        api_key = self.config.embedding_api_key or self.config.llm_api_key
        if api_key:
            headers = {"Authorization": f"Bearer {api_key}"}
        _, embedding_model = split_provider_model(self.config.embedding_model)
        for attempt in range(1, EMBEDDING_REQUEST_ATTEMPTS + 1):
            try:
                response = requests.post(
                    _embedding_url(base_url),
                    json={"model": embedding_model, "input": input_value},
                    headers=headers,
                    timeout=20,
                )
                break
            except (
                requests.exceptions.ChunkedEncodingError,
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
            ):
                if attempt == EMBEDDING_REQUEST_ATTEMPTS:
                    raise
                time.sleep(attempt)
        response.raise_for_status()
        payload = response.json()
        embeddings = _extract_embeddings(payload)
        for embedding in embeddings:
            if self.config.embed_dimension and len(embedding) != self.config.embed_dimension:
                raise RuntimeError("Embedding dimension does not match configuration.")
        return embeddings


def _embedding_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    return normalized if normalized.endswith("/embeddings") else f"{normalized}/embeddings"


def _extract_embeddings(payload: object) -> list[list[float]]:
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list) and data:
            embeddings = []
            for item in data:
                if isinstance(item, dict) and isinstance(item.get("embedding"), list):
                    embeddings.append([float(value) for value in item["embedding"]])
            if embeddings:
                return embeddings
        embedding = payload.get("embedding")
        if isinstance(embedding, list):
            return [[float(value) for value in embedding]]
    raise RuntimeError("Embedding response does not contain an embedding vector.")


def build_embedding_model(config: ServiceConfig) -> Embeddings:
    return RequestsEmbedding(config)


def source_fingerprint(path: Path) -> dict[str, str]:
    stat = path.stat()
    return {
        "source_path": str(path),
        "source_size": str(stat.st_size),
        "source_mtime_ns": str(stat.st_mtime_ns),
    }


def retrieve_guide_snippets(
    destination_city: str,
    limit: int = 5,
    config: ServiceConfig | None = None,
) -> list[GuideRow]:
    result = retrieve_guide_context(destination_city, limit=limit, config=config)
    return [GuideRow(content=snippet.content, metadata=snippet.metadata) for snippet in result.snippets]


def retrieve_guide_context(
    destination_city: str,
    limit: int = 5,
    config: ServiceConfig | None = None,
) -> GuideRetrievalResult:
    loaded_config = config or load_service_config()
    try:
        rows = search_guide_rows(destination_city, limit=limit, config=loaded_config)
    except Exception:
        return GuideRetrievalResult(
            status="unavailable",
            message="Travel-guide retrieval is unavailable; continue with downgraded guide context.",
        )
    snippets = [
        GuideSnippet(
            content=row.content,
            metadata={str(key): str(value) for key, value in row.metadata.items()},
        )
        for row in rows
        if row.content
    ]
    if not snippets:
        return GuideRetrievalResult(
            status="no_context",
            message="No matching travel-guide context was found.",
        )
    return GuideRetrievalResult(
        status="available",
        snippets=snippets,
        message="Travel-guide context retrieved from the prepared vector collection.",
    )


async def retrieve_guide_context_async(
    destination_city: str,
    limit: int = 5,
    config: ServiceConfig | None = None,
) -> GuideRetrievalResult:
    return await asyncio.to_thread(
        retrieve_guide_context,
        destination_city,
        limit,
        config,
    )


def retrieve_lodging_guide_context(
    destination_city: str,
    limit: int = 3,
    config: ServiceConfig | None = None,
) -> GuideRetrievalResult:
    query = f"{destination_city.strip()} \u4f4f\u5bbf \u9152\u5e97 \u5546\u5708 \u4ea4\u901a \u591c\u6e38".strip()
    return retrieve_guide_context(query, limit=limit, config=config)


def search_guide_rows(destination_city: str, limit: int, config: ServiceConfig) -> list[GuideRow]:
    from pymilvus import MilvusClient

    query_vector = build_embedding_model(config).embed_query(destination_city)
    client = MilvusClient(uri=config.milvus_uri)
    client.load_collection(collection_name=COLLECTION_NAME)
    results = client.search(
        collection_name=COLLECTION_NAME,
        data=[query_vector],
        anns_field="vector",
        limit=limit,
        output_fields=["text"],
        timeout=20,
    )
    rows: list[GuideRow] = []
    for hit in results[0] if results else []:
        entity = hit.get("entity", {}) if isinstance(hit, dict) else {}
        if not isinstance(entity, dict):
            continue
        content = entity.get("text")
        if not isinstance(content, str) or not content:
            continue
        metadata = {
            str(key): str(value)
            for key, value in entity.items()
            if key != "text" and value is not None
        }
        if isinstance(hit, dict) and hit.get("id") is not None:
            metadata["id"] = str(hit["id"])
        if isinstance(hit, dict) and hit.get("distance") is not None:
            metadata["distance"] = str(hit["distance"])
        rows.append(GuideRow(content=content, metadata=metadata))
    return rows


def _retrieve_travel_guide_context(
    destination_city: str, limit: int = 5
) -> GuideRetrievalResult:
    """Retrieve prepared travel-guide snippets from Milvus for a destination."""
    return retrieve_guide_context(destination_city, limit=limit)


async def _aretrieve_travel_guide_context(
    destination_city: str, limit: int = 5
) -> GuideRetrievalResult:
    """Retrieve prepared travel-guide snippets from Milvus for a destination."""
    return await retrieve_guide_context_async(destination_city, limit=limit)


retrieve_travel_guide_context = StructuredTool.from_function(
    func=_retrieve_travel_guide_context,
    coroutine=_aretrieve_travel_guide_context,
    name="retrieve_travel_guide_context",
    description="Retrieve prepared travel-guide snippets from Milvus for a destination.",
)


def guide_row_to_document(row: GuideRow, source_metadata: dict[str, str]) -> Document:
    return Document(page_content=row.content, metadata={**row.metadata, **source_metadata})
