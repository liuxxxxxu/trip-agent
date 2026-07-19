from __future__ import annotations

from datetime import date, timedelta

import requests
from langchain_core.tools import tool

from travel_planner_agent.config import ServiceConfig, load_service_config
from travel_planner_agent.schemas import WeatherSection


def build_weather_section(
    destination_city: str,
    departure_date: date,
    return_date: date,
    forecast_days: list[dict[str, str]],
    today: date | None = None,
) -> WeatherSection:
    current_day = today or date.today()
    forecast_limit = current_day + timedelta(days=15)
    forecast_dates = {
        date.fromisoformat(value)
        for item in forecast_days
        if (value := item.get("date"))
        and _is_iso_date(value)
    }
    trip_dates = {
        departure_date + timedelta(days=offset)
        for offset in range((return_date - departure_date).days + 1)
    }
    if forecast_days and return_date <= forecast_limit and trip_dates <= forecast_dates:
        summaries = [f"{item.get('date', '')}: {item.get('text', '')}".strip() for item in forecast_days]
        return WeatherSection(
            mode="real_forecast",
            summary=f"{destination_city}实时天气预报：" + "；".join(summaries),
            packing_notes=["根据实时预报调整衣物", "出发前再次确认天气预警"],
        )

    if not forecast_days:
        return WeatherSection(
            mode="unavailable",
            summary=f"{destination_city}实时天气数据当前不可用 unavailable；未将此情况误报为超出预报窗口。",
            packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新查询实时预报"],
        )

    return WeatherSection(
        mode="seasonal_guidance",
        summary=(
            f"{destination_city}行程日期超出实时预报窗口，已使用季节性气候建议；"
            "beyond the real-time forecast window."
        ),
        packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新核对实时预报"],
    )


def _is_iso_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def fetch_hefeng_forecast(destination_city: str, config: ServiceConfig) -> list[dict[str, str]]:
    if not config.hefeng_key or not config.hefeng_host:
        return []

    try:
        response = requests.get(
            f"{config.hefeng_host.rstrip('/')}/v7/weather/3d",
            params={"location": destination_city, "key": config.hefeng_key},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    daily_items: list[dict[str, object]] = []
    if isinstance(payload, dict):
        daily = payload.get("daily")
        if isinstance(daily, list):
            daily_items = [item for item in daily if isinstance(item, dict)]
        else:
            data = payload.get("data")
            if isinstance(data, dict):
                nested_daily = data.get("daily")
                if isinstance(nested_daily, list):
                    daily_items = [item for item in nested_daily if isinstance(item, dict)]

    forecasts: list[dict[str, str]] = []
    for item in daily_items:
        summary: dict[str, str] = {
            "date": str(item.get("fxDate") or item.get("date") or ""),
            "text": str(item.get("textDay") or item.get("text") or item.get("weather") or ""),
        }
        temp_max = item.get("tempMax") or item.get("maxTemp")
        temp_min = item.get("tempMin") or item.get("minTemp")
        if temp_max is not None:
            summary["temp_max"] = str(temp_max)
        if temp_min is not None:
            summary["temp_min"] = str(temp_min)
        forecasts.append(summary)

    return forecasts


@tool
def get_weather_context(
    destination_city: str,
    departure_date: date,
    return_date: date,
) -> WeatherSection:
    """Return normalized weather context for a destination and travel window."""
    forecast_days = fetch_hefeng_forecast(destination_city, load_service_config())
    return build_weather_section(
        destination_city=destination_city,
        departure_date=departure_date,
        return_date=return_date,
        forecast_days=forecast_days,
    )
