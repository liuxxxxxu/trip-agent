from __future__ import annotations

import os


def has_real_api_configuration() -> bool:
    """Return whether optional live-data configuration is available."""
    return bool(os.getenv("TRAVEL_PLANNER_API_KEY"))
