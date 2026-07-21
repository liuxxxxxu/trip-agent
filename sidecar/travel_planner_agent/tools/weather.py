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


def fetch_hefeng_forecast(
    destination_city: str,
    config: ServiceConfig,
    *,
    departure_date: date | None = None,
    return_date: date | None = None,
    today: date | None = None,
) -> list[dict[str, str]]:
    if not config.hefeng_key or not config.hefeng_host:
        return []

    host = config.hefeng_host.rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = f"https://{host}"
    forecast_days = _forecast_days_for_trip(departure_date, return_date, today or date.today())
    if forecast_days is None:
        return []

    payload = _fetch_hefeng_payload(host, destination_city, config.hefeng_key, forecast_days)
    if not _daily_items(payload) and config.baidu_ak:
        if coordinates := _fetch_baidu_coordinates(destination_city, config.baidu_ak):
            payload = _fetch_hefeng_payload(host, coordinates, config.hefeng_key, forecast_days)

    daily_items = _daily_items(payload)
    return _parse_daily_forecasts(daily_items)


def _forecast_days_for_trip(
    departure_date: date | None,
    return_date: date | None,
    today: date,
) -> int | None:
    if departure_date is None or return_date is None:
        return 3
    days_until_return = (return_date - today).days + 1
    if days_until_return <= 3:
        return 3
    if days_until_return <= 7:
        return 7
    if days_until_return <= 15:
        return 15
    return None


def _fetch_hefeng_payload(host: str, location: str, key: str, forecast_days: int) -> dict[str, object] | None:
    try:
        response = requests.get(
            f"{host}/v7/weather/{forecast_days}d",
            params={"location": location, "key": key},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _fetch_baidu_coordinates(destination_city: str, ak: str) -> str | None:
    try:
        response = requests.get(
            "https://api.map.baidu.com/geocoding/v3/",
            params={"address": destination_city, "output": "json", "ak": ak},
            timeout=20,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return None
    if not isinstance(payload, dict) or payload.get("status") != 0:
        return None
    result = payload.get("result")
    location = result.get("location") if isinstance(result, dict) else None
    if not isinstance(location, dict):
        return None
    lng = location.get("lng")
    lat = location.get("lat")
    if lng is None or lat is None:
        return None
    return f"{lng},{lat}"


def _daily_items(payload: dict[str, object] | None) -> list[dict[str, object]]:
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
    return daily_items


def _parse_daily_forecasts(daily_items: list[dict[str, object]]) -> list[dict[str, str]]:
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
    forecast_days = fetch_hefeng_forecast(
        destination_city,
        load_service_config(),
        departure_date=departure_date,
        return_date=return_date,
    )
    return build_weather_section(
        destination_city=destination_city,
        departure_date=departure_date,
        return_date=return_date,
        forecast_days=forecast_days,
    )
