import json
from dataclasses import asdict

from travel_planner_agent.config import (
    DEFAULT_MCP_12306_URL,
    ServiceConfig,
    has_real_api_configuration,
    load_app_config,
    load_service_config,
    split_provider_model,
)


def test_load_service_config_reads_hotel_mcp_url_from_env(monkeypatch):
    monkeypatch.setenv("MCP_HOTEL_URL", "http://127.0.0.1:9001/mcp")

    config = load_service_config()

    assert config.mcp_hotel_url == "http://127.0.0.1:9001/mcp"


def test_load_service_config_reads_and_masks_hotel_mcp_key(monkeypatch):
    monkeypatch.setenv("MCP_HOTEL_KEY", "hotel-secret")

    config = load_service_config()

    assert config.mcp_hotel_key == "hotel-secret"
    assert config.as_dict()["mcp_hotel_key"] == "***"
    assert "hotel-secret" not in repr(config)
    assert "hotel-secret" not in str(config.as_dict())


def test_load_service_config_leaves_hotel_mcp_url_empty_when_missing(monkeypatch):
    monkeypatch.delenv("MCP_HOTEL_URL", raising=False)

    config = load_service_config(path=None)

    assert config.mcp_hotel_url is None


def test_loads_12306_mcp_url_with_environment_override(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text("MCP_12306_URL=http://dotenv.example/mcp\n", encoding="utf-8")
    monkeypatch.setenv("MCP_12306_URL", "http://environment.example/mcp")

    assert load_service_config(env_path).mcp_12306_url == "http://environment.example/mcp"

    monkeypatch.delenv("MCP_12306_URL")
    assert load_service_config(env_path).mcp_12306_url == "http://dotenv.example/mcp"


def test_loads_default_12306_mcp_url_when_unconfigured(tmp_path, monkeypatch):
    monkeypatch.delenv("MCP_12306_URL", raising=False)

    assert load_service_config(tmp_path / "missing.env").mcp_12306_url == DEFAULT_MCP_12306_URL


def test_12306_mcp_url_uses_environment_then_app_config_then_dotenv(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"mcp_12306_url": "http://app-config.example/mcp"}),
        encoding="utf-8",
    )
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text("MCP_12306_URL=http://dotenv.example/mcp\n", encoding="utf-8")
    monkeypatch.setenv("TRAVEL_PLANNER_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("MCP_12306_URL", "http://environment.example/mcp")

    assert load_service_config(dotenv_path).mcp_12306_url == "http://environment.example/mcp"

    monkeypatch.delenv("MCP_12306_URL")
    assert load_service_config(dotenv_path).mcp_12306_url == "http://app-config.example/mcp"

    config_path.write_text("{}", encoding="utf-8")
    assert load_service_config(dotenv_path).mcp_12306_url == "http://dotenv.example/mcp"


def test_loads_app_owned_config_from_the_rust_supplied_path(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"llm_api_key": "local-secret"}), encoding="utf-8")
    monkeypatch.setenv("TRAVEL_PLANNER_CONFIG_PATH", str(config_path))

    assert load_app_config() == {"llm_api_key": "local-secret"}
    assert has_real_api_configuration() is True


def test_loads_app_owned_config_with_utf8_bom(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"llm_model_name": "openai:kimi-k2.6"}),
        encoding="utf-8-sig",
    )
    monkeypatch.setenv("TRAVEL_PLANNER_CONFIG_PATH", str(config_path))

    assert load_app_config() == {"llm_model_name": "openai:kimi-k2.6"}


def test_loads_desktop_model_and_embedding_config_aliases(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "llm_api_key": "llm-secret",
                "llm_base_url": "https://llm.example/v1",
                "llm_model_name": "gpt-4.1-mini",
                "embedding_api_key": "embedding-secret",
                "embedding_base_url": "https://embedding.example/v1",
                "embedding_model_name": "text-embedding-3-small",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TRAVEL_PLANNER_CONFIG_PATH", str(config_path))
    for key in (
        "LLM_MODEL",
        "LLM_URL",
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "EMBEND_MODEL",
        "EMBED_MODEL",
        "EMBEDDING_API_KEY",
        "EMBEDDING_BASE_URL",
        "llm_model_name",
        "llm_base_url",
        "llm_api_key",
        "llm_provider",
        "embedding_model_name",
        "embedding_api_key",
        "embedding_base_url",
    ):
        monkeypatch.delenv(key, raising=False)
    config = load_service_config()

    assert config.llm_model == "gpt-4.1-mini"
    assert config.llm_url == "https://llm.example/v1"
    assert config.llm_provider == "openai"
    assert config.embedding_api_key == "embedding-secret"
    assert config.embedding_base_url == "https://embedding.example/v1"
    assert config.embedding_model == "text-embedding-3-small"
    assert "embedding-secret" not in repr(config)
    assert "embedding-secret" not in str(config.as_dict())


def test_launcher_dotenv_preserves_embed_dimension_source_precedence(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"embed_dimension": "2048"}), encoding="utf-8")
    dotenv_path = tmp_path / "desktop.env"
    dotenv_path.write_text("EMBED_DIMENSION=4096\n", encoding="utf-8")
    monkeypatch.setenv("TRAVEL_PLANNER_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("TRAVEL_PLANNER_DOTENV_PATH", str(dotenv_path))
    monkeypatch.setenv("EMBED_DIMENSION", "3072")

    assert load_service_config().embed_dimension == 3072

    monkeypatch.delenv("EMBED_DIMENSION")
    assert load_service_config().embed_dimension == 2048

    config_path.write_text("{}", encoding="utf-8")
    assert load_service_config().embed_dimension == 4096


def test_loads_service_config_from_dotenv_with_preferred_embedding_alias(tmp_path, monkeypatch):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "\n".join(
            [
                "HEFENG_KEY=hefeng-secret",
                "HEFENG_HOST=https://weather.example",
                "BAIDU_AK=baidu-secret",
                "LLM_MODEL=qwen-plus",
                "LLM_URL=https://llm.example/v1",
                "EMBEND_MODEL=text-embedding-v3",
                "EMBED_MODEL=legacy-embedding",
                "EMBED_DIMENSION=1536",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("MILVUS_URI", raising=False)

    config = load_service_config(env_path)

    assert config.hefeng_key == "hefeng-secret"
    assert config.hefeng_host == "https://weather.example"
    assert config.baidu_ak == "baidu-secret"
    assert config.llm_model == "qwen-plus"
    assert config.llm_url == "https://llm.example/v1"
    assert config.embedding_model == "text-embedding-v3"
    assert config.embed_dimension == 1536
    assert config.milvus_uri == "http://localhost:19530"


def test_embed_model_alias_is_used_when_preferred_typo_name_is_absent(tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text("EMBED_MODEL=legacy-embedding\n", encoding="utf-8")

    assert load_service_config(env_path).embedding_model == "legacy-embedding"


def test_split_provider_model_handles_langchain_prefix():
    assert split_provider_model("openai:zai-org/GLM-5.2") == ("openai", "zai-org/GLM-5.2")
    assert split_provider_model("Qwen/Qwen3-VL-Embedding-8B") == (None, "Qwen/Qwen3-VL-Embedding-8B")


def test_service_config_repr_and_asdict_are_secret_safe(tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "HEFENG_KEY=hefeng-secret\nBAIDU_AK=baidu-secret\nLLM_MODEL=qwen-plus\n",
        encoding="utf-8",
    )

    config = load_service_config(env_path)

    assert "hefeng-secret" not in repr(config)
    assert "baidu-secret" not in repr(config)
    assert "hefeng-secret" not in str(asdict(config))
    assert "baidu-secret" not in str(asdict(config))
    assert "hefeng-secret" not in str(config.as_dict())
    assert "baidu-secret" not in str(config.as_dict())


def test_loads_llm_runtime_config_without_leaking_api_key(tmp_path):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "\n".join(
            [
                "LLM_PROVIDER=openai",
                "LLM_MODEL=gpt-4.1-mini",
                "LLM_URL=https://llm.example/v1",
                "LLM_API_KEY=llm-secret",
            ]
        ),
        encoding="utf-8",
    )

    config = load_service_config(env_path)

    assert config.llm_provider == "openai"
    assert config.llm_model == "gpt-4.1-mini"
    assert config.llm_url == "https://llm.example/v1"
    assert config.llm_api_key == "llm-secret"
    assert "llm-secret" not in repr(config)
    assert "llm-secret" not in str(config.as_dict())


def test_direct_service_config_construction_redacts_secrets():
    config = ServiceConfig(
        hefeng_key="hefeng-secret",
        baidu_ak="baidu-secret",
        llm_api_key="llm-secret",
        embedding_api_key="embedding-secret",
    )

    assert "hefeng-secret" not in repr(config)
    assert "baidu-secret" not in repr(config)
    assert "llm-secret" not in repr(config)
    assert "hefeng-secret" not in str(asdict(config))
    assert "baidu-secret" not in str(asdict(config))
    assert "llm-secret" not in str(asdict(config))
    assert "embedding-secret" not in repr(config)
    assert "embedding-secret" not in str(asdict(config))
