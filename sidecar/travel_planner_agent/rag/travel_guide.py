from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import requests
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.tools import tool
from openpyxl import load_workbook
from pydantic import BaseModel, Field

from travel_planner_agent.config import ServiceConfig, load_service_config

COLLECTION_NAME = "travel_guide"
INDEX_SCHEMA_VERSION = "1"
METADATA_MARKER = "__travel_guide_index_metadata__"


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
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        base_url = self.config.embedding_base_url or self.config.llm_url
        if not base_url or not self.config.embedding_model:
            raise RuntimeError("Embedding provider configuration is unavailable.")
        headers = None
        api_key = self.config.embedding_api_key or self.config.llm_api_key
        if api_key:
            headers = {"Authorization": f"Bearer {api_key}"}
        response = requests.post(
            _embedding_url(base_url),
            json={"model": self.config.embedding_model, "input": text},
            headers=headers,
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
        embedding = _extract_embedding(payload)
        if self.config.embed_dimension and len(embedding) != self.config.embed_dimension:
            raise RuntimeError("Embedding dimension does not match configuration.")
        return embedding


def _embedding_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    return normalized if normalized.endswith("/embeddings") else f"{normalized}/embeddings"


def _extract_embedding(payload: object) -> list[float]:
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list) and data:
            first = data[0]
            if isinstance(first, dict) and isinstance(first.get("embedding"), list):
                return [float(value) for value in first["embedding"]]
        embedding = payload.get("embedding")
        if isinstance(embedding, list):
            return [float(value) for value in embedding]
    raise RuntimeError("Embedding response does not contain an embedding vector.")


def build_embedding_model(config: ServiceConfig) -> Embeddings:
    return RequestsEmbedding(config)


def build_milvus_vector_store(config: ServiceConfig, recreate: bool = False):
    from langchain_milvus import Milvus

    return Milvus(
        embedding_function=build_embedding_model(config),
        collection_name=COLLECTION_NAME,
        connection_args={"uri": config.milvus_uri},
        drop_old=recreate,
    )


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
        documents = build_milvus_vector_store(loaded_config).similarity_search(destination_city, k=limit)
    except Exception:
        return GuideRetrievalResult(
            status="unavailable",
            message="Travel-guide retrieval is unavailable; continue with downgraded guide context.",
        )
    snippets = [
        GuideSnippet(
            content=document.page_content,
            metadata={str(key): str(value) for key, value in document.metadata.items()},
        )
        for document in documents
        if getattr(document, "page_content", "")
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


@tool
def retrieve_travel_guide_context(destination_city: str, limit: int = 5) -> GuideRetrievalResult:
    """Retrieve prepared travel-guide snippets from Milvus for a destination."""
    return retrieve_guide_context(destination_city, limit=limit)


def guide_row_to_document(row: GuideRow, source_metadata: dict[str, str]) -> Document:
    return Document(page_content=row.content, metadata={**row.metadata, **source_metadata})
