from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pymilvus import MilvusClient

from travel_planner_agent.config import ServiceConfig, load_service_config
from travel_planner_agent.rag.travel_guide import (
    COLLECTION_NAME,
    build_embedding_model,
    guide_row_to_document,
    load_travel_guide_rows,
    source_fingerprint,
)

CHUNK_SIZE = 900
CHUNK_OVERLAP = 120
CHUNK_SEPARATORS = ["\n\n", "\n", "\u3002", ":"]


@dataclass(frozen=True)
class IndexResult:
    indexed: bool
    document_count: int = 0
    reason: str = ""


def init_embeddings(config: ServiceConfig):
    return build_embedding_model(config)


def _collection_exists(client: MilvusClient) -> bool:
    return (
        client.has_collection(collection_name=COLLECTION_NAME)
        if hasattr(client, "has_collection")
        else COLLECTION_NAME in client.list_collections()
    )


def index_travel_guide(
    path: Path,
    config: ServiceConfig,
    force_rebuild: bool = False,
) -> IndexResult:
    sql_client = MilvusClient(uri=config.milvus_uri)
    collection_exists = _collection_exists(sql_client)
    if collection_exists and not force_rebuild:
        sql_client.load_collection(collection_name=COLLECTION_NAME)
        return IndexResult(indexed=False, reason="existing")

    source_metadata = source_fingerprint(path)
    loader_data = [
        guide_row_to_document(row, source_metadata)
        for row in load_travel_guide_rows(path)
    ]
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=CHUNK_SEPARATORS,
    )
    split_docs = splitter.split_documents(loader_data)
    embed_data = [split_doc.page_content for split_doc in split_docs if split_doc.page_content]

    if not embed_data:
        return IndexResult(indexed=False, reason="no_content")

    if config.embed_dimension is None:
        raise RuntimeError("EMBED_DIMENSION is required to create the Milvus collection.")

    EmbedModel = init_embeddings(config)
    vector_data = EmbedModel.embed_documents(embed_data)
    data = []
    for i in range(len(vector_data)):
        data.append(
            {
                "id": i,
                "vector": vector_data[i],
                "text": split_docs[i].page_content,
            }
        )

    if collection_exists:
        sql_client.drop_collection(collection_name=COLLECTION_NAME)
        collection_exists = False
    if not collection_exists:
        sql_client.create_collection(collection_name=COLLECTION_NAME, dimension=config.embed_dimension)
    sql_client.upsert(collection_name=COLLECTION_NAME, data=data)
    sql_client.flush(collection_name=COLLECTION_NAME)
    sql_client.load_collection(collection_name=COLLECTION_NAME)

    return IndexResult(indexed=True, document_count=len(data), reason="rebuilt")


def main() -> int:
    parser = argparse.ArgumentParser(description="Index travel guide rows into Milvus.")
    parser.add_argument("path", nargs="?", default="ref_info/travel_guide.xlsx")
    parser.add_argument("--force-rebuild", action="store_true")
    args = parser.parse_args()

    result = index_travel_guide(
        Path(args.path),
        load_service_config(),
        force_rebuild=args.force_rebuild,
    )
    print(f"indexed={result.indexed} document_count={result.document_count} reason={result.reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
