import json

from travel_planner_agent.config import has_real_api_configuration, load_app_config


def test_loads_app_owned_config_from_the_rust_supplied_path(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"llm_api_key": "local-secret"}), encoding="utf-8")
    monkeypatch.setenv("TRAVEL_PLANNER_CONFIG_PATH", str(config_path))

    assert load_app_config() == {"llm_api_key": "local-secret"}
    assert has_real_api_configuration() is True
