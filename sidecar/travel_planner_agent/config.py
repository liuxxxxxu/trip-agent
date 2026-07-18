from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_MILVUS_URI = "http://localhost:19530"


class _SecretValue(str):
    def __repr__(self) -> str:
        return "'***'"


def _secret(value: str | None) -> str | None:
    return _SecretValue(value) if value else None


@dataclass(frozen=True)
class ServiceConfig:
    hefeng_key: str | None = None
    hefeng_host: str | None = None
    baidu_ak: str | None = None
    llm_model: str | None = None
    llm_url: str | None = None
    llm_api_key: str | None = None
    llm_provider: str | None = None
    embedding_model: str | None = None
    embed_dimension: int | None = None
    milvus_uri: str = DEFAULT_MILVUS_URI

    def __post_init__(self) -> None:
        for field_name in ("hefeng_key", "baidu_ak", "llm_api_key"):
            object.__setattr__(self, field_name, _secret(getattr(self, field_name)))

    def as_dict(self) -> dict[str, str | int | None]:
        return {
            "hefeng_key": "***" if self.hefeng_key else None,
            "hefeng_host": self.hefeng_host,
            "baidu_ak": "***" if self.baidu_ak else None,
            "llm_model": self.llm_model,
            "llm_url": self.llm_url,
            "llm_api_key": "***" if self.llm_api_key else None,
            "llm_provider": self.llm_provider,
            "embedding_model": self.embedding_model,
            "embed_dimension": self.embed_dimension,
            "milvus_uri": self.milvus_uri,
        }


def load_app_config(path: Path | None = None) -> dict[str, str]:
    configured_path = path or (
        Path(value) if (value := os.getenv("TRAVEL_PLANNER_CONFIG_PATH")) else None
    )
    if configured_path is None or not configured_path.is_file():
        return {}
    try:
        raw = json.loads(configured_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value) for key, value in raw.items() if value is not None}


def load_service_config(path: Path | None = None) -> ServiceConfig:
    app_config = load_app_config()
    dotenv_config = {
        str(key): str(value)
        for key, value in dotenv_values(path).items()
        if value is not None
    }
    raw = {
        **app_config,
        **dotenv_config,
        **{key: value for key, value in os.environ.items()},
    }

    embedding_model = raw.get("EMBEND_MODEL") or raw.get("EMBED_MODEL")
    embed_dimension = _parse_optional_int(raw.get("EMBED_DIMENSION"))
    llm_api_key = raw.get("LLM_API_KEY") or raw.get("llm_api_key")
    llm_provider = raw.get("LLM_PROVIDER") or raw.get("llm_provider")

    return ServiceConfig(
        hefeng_key=_secret(raw.get("HEFENG_KEY") or raw.get("heweather_api_key")),
        hefeng_host=raw.get("HEFENG_HOST"),
        baidu_ak=_secret(raw.get("BAIDU_AK") or raw.get("baidu_maps_api_key")),
        llm_model=raw.get("LLM_MODEL"),
        llm_url=raw.get("LLM_URL"),
        llm_api_key=_secret(llm_api_key),
        llm_provider=llm_provider,
        embedding_model=embedding_model,
        embed_dimension=embed_dimension,
        milvus_uri=raw.get("MILVUS_URI") or DEFAULT_MILVUS_URI,
    )


def _parse_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def has_real_api_configuration() -> bool:
    """Return whether optional live-data configuration is available."""
    config = load_app_config()
    service_config = load_service_config()
    return bool(
        os.getenv("TRAVEL_PLANNER_API_KEY")
        or config.get("llm_api_key")
        or config.get("heweather_api_key")
        or config.get("baidu_maps_api_key")
        or service_config.hefeng_key
        or service_config.baidu_ak
    )
