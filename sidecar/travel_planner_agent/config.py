from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_MILVUS_URI = "http://localhost:19530"
DEFAULT_MCP_12306_URL = "http://127.0.0.1:8000/mcp"
DEFAULT_DOTENV_PATH = Path(__file__).resolve().parents[2] / ".env"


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
    embedding_api_key: str | None = None
    embedding_base_url: str | None = None
    embedding_model: str | None = None
    embed_dimension: int | None = None
    milvus_uri: str = DEFAULT_MILVUS_URI
    mcp_12306_url: str = DEFAULT_MCP_12306_URL
    mcp_hotel_url: str | None = None
    mcp_hotel_key: str | None = None

    def __post_init__(self) -> None:
        for field_name in (
            "hefeng_key",
            "baidu_ak",
            "llm_api_key",
            "embedding_api_key",
            "mcp_hotel_key",
        ):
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
            "embedding_api_key": "***" if self.embedding_api_key else None,
            "embedding_base_url": self.embedding_base_url,
            "embedding_model": self.embedding_model,
            "embed_dimension": self.embed_dimension,
            "milvus_uri": self.milvus_uri,
            "mcp_12306_url": self.mcp_12306_url,
            "mcp_hotel_url": self.mcp_hotel_url,
            "mcp_hotel_key": "***" if self.mcp_hotel_key else None,
        }


def load_app_config(path: Path | None = None) -> dict[str, str]:
    configured_path = path or (
        Path(value) if (value := os.getenv("TRAVEL_PLANNER_CONFIG_PATH")) else None
    )
    if configured_path is None or not configured_path.is_file():
        return {}
    try:
        raw = json.loads(configured_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value) for key, value in raw.items() if value is not None}


def _configured_dotenv_path(path: Path | None) -> Path:
    if path is not None:
        return path
    if configured_path := os.getenv("TRAVEL_PLANNER_DOTENV_PATH"):
        return Path(configured_path)
    return DEFAULT_DOTENV_PATH


def load_service_config(path: Path | None = None) -> ServiceConfig:
    app_config = load_app_config()
    dotenv_path = _configured_dotenv_path(path)
    dotenv_config = {
        str(key): str(value)
        for key, value in dotenv_values(dotenv_path).items()
        if value is not None
    }
    sources = (os.environ, app_config, dotenv_config)

    def config_value(*keys: str) -> str | None:
        for source in sources:
            for key in keys:
                if value := source.get(key):
                    return value
        return None

    embedding_model = config_value("EMBEND_MODEL", "EMBED_MODEL", "embedding_model_name")
    embed_dimension = _parse_optional_int(config_value("EMBED_DIMENSION", "embed_dimension"))
    llm_api_key = config_value("LLM_API_KEY", "llm_api_key")
    llm_model = config_value("LLM_MODEL", "llm_model_name")
    llm_provider = config_value("LLM_PROVIDER", "llm_provider") or _infer_llm_provider(llm_model)

    return ServiceConfig(
        hefeng_key=_secret(config_value("HEFENG_KEY", "heweather_api_key")),
        hefeng_host=config_value("HEFENG_HOST", "hefeng_host"),
        baidu_ak=_secret(config_value("BAIDU_AK", "baidu_maps_api_key")),
        llm_model=llm_model,
        llm_url=config_value("LLM_URL", "llm_base_url"),
        llm_api_key=_secret(llm_api_key),
        llm_provider=llm_provider,
        embedding_api_key=_secret(config_value("EMBEDDING_API_KEY", "embedding_api_key")),
        embedding_base_url=config_value("EMBEDDING_BASE_URL", "embedding_base_url"),
        embedding_model=embedding_model,
        embed_dimension=embed_dimension,
        milvus_uri=config_value("MILVUS_URI", "milvus_uri") or DEFAULT_MILVUS_URI,
        mcp_12306_url=config_value("MCP_12306_URL", "mcp_12306_url") or DEFAULT_MCP_12306_URL,
        mcp_hotel_url=config_value("MCP_HOTEL_URL", "mcp_hotel_url"),
        mcp_hotel_key=_secret(config_value("MCP_HOTEL_KEY", "mcp_hotel_key")),
    )


def _parse_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _infer_llm_provider(model: str | None) -> str | None:
    if not model:
        return None
    if model.startswith("openai:") or model.startswith(("gpt-", "chatgpt-", "o1", "o3", "o4")):
        return "openai"
    return None


def split_provider_model(model: str) -> tuple[str | None, str]:
    provider, separator, model_name = model.partition(":")
    if not separator or not provider or not model_name:
        return None, model
    return provider, model_name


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
