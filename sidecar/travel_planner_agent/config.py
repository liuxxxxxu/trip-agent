from __future__ import annotations

import json
import os
from pathlib import Path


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


def has_real_api_configuration() -> bool:
    """Return whether optional live-data configuration is available."""
    config = load_app_config()
    return bool(
        os.getenv("TRAVEL_PLANNER_API_KEY")
        or config.get("llm_api_key")
        or config.get("heweather_api_key")
        or config.get("baidu_maps_api_key")
    )
