from __future__ import annotations

from travel_planner_agent.schemas import Recommendation


def build_area_level_attractions(destination_city: str, preference_tags: list[str]) -> list[Recommendation]:
    tags = "、".join(preference_tags) if preference_tags else "首次到访"
    return [
        Recommendation(
            name=f"{destination_city}核心景区",
            reason=(
                f"未取得实时POI验证，按{tags}偏好提供区域级建议，"
                "出行前请用地图核对开放时间和位置。"
            ),
            location_note="核心城区或主要景区片区",
            realtime_verified=False,
        )
    ]
