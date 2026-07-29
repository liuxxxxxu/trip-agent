from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta

import requests
from langchain_core.tools import StructuredTool

from travel_planner_agent.config import ServiceConfig, load_service_config
from travel_planner_agent.schemas import WeatherSection

logger = logging.getLogger(__name__)


def build_weather_section(
    destination_city: str,
    departure_date: date,
    return_date: date,
    forecast_days: list[dict[str, str]],
    today: date | None = None,
    forecast_window_exceeded: bool = False,
) -> WeatherSection:
    current_day = today or date.today()
    forecast_window_exceeded = forecast_window_exceeded or (
        _forecast_days_for_trip(departure_date, return_date, current_day) is None
    )
    trip_dates = _trip_dates(departure_date, return_date)
    forecast_by_date = {
        forecast_date: item
        for item in forecast_days
        if (forecast_date := _forecast_date(item)) is not None
    }
    covered_trip_dates = [trip_date for trip_date in trip_dates if trip_date in forecast_by_date]
    missing_trip_dates = [trip_date for trip_date in trip_dates if trip_date not in forecast_by_date]
    covered_summaries = [
        _format_forecast_item(forecast_by_date[trip_date])
        for trip_date in covered_trip_dates
    ]

    if forecast_window_exceeded:
        return WeatherSection(
            mode="seasonal_guidance",
            summary=f"{destination_city}\u884c\u7a0b\u65e5\u671f\u8d85\u51fa\u5b9e\u65f6\u9884\u62a5\u7a97\u53e3\uff0c\u5f53\u524d\u53ea\u80fd\u63d0\u4f9b\u5b63\u8282\u6027\u5929\u6c14\u5efa\u8bae\u3002",
            packing_notes=["\u51c6\u5907\u8f7b\u4fbf\u96e8\u5177", "\u643a\u5e26\u8212\u9002\u6b65\u884c\u978b", "\u51fa\u53d1\u524d\u91cd\u65b0\u6838\u5bf9\u5b9e\u65f6\u9884\u62a5"],
        )

    if forecast_days and not missing_trip_dates:
        return WeatherSection(
            mode="real_forecast",
            summary=f"{destination_city}\u65c5\u884c\u65e5\u671f\u5929\u6c14\uff1a" + "\uff1b".join(covered_summaries),
            packing_notes=["\u6839\u636e\u65c5\u884c\u65e5\u671f\u5929\u6c14\u8c03\u6574\u8863\u7269", "\u51fa\u53d1\u524d\u518d\u6b21\u786e\u8ba4\u5b9e\u65f6\u5929\u6c14\u9884\u8b66"],
        )

    if forecast_days and covered_trip_dates:
        missing = "\u3001".join(day.isoformat() for day in missing_trip_dates)
        return WeatherSection(
            mode="seasonal_guidance",
            summary=(
                f"{destination_city}\u5df2\u53d6\u5f97\u65c5\u884c\u65e5\u671f\u5185\u90e8\u5206\u5929\u6c14\uff1a"
                + "\uff1b".join(covered_summaries)
                + f"\uff1b\u7f3a\u5c11 {missing}\uff0c\u8bf7\u51fa\u53d1\u524d\u590d\u6838\u5b9e\u65f6\u9884\u62a5\u3002"
            ),
            packing_notes=["\u51c6\u5907\u8f7b\u4fbf\u96e8\u5177", "\u6309\u5df2\u8986\u76d6\u65e5\u671f\u5929\u6c14\u8c03\u6574\u8863\u7269", "\u7f3a\u5931\u65e5\u671f\u51fa\u53d1\u524d\u91cd\u65b0\u67e5\u8be2"],
        )

    if forecast_days:
        missing = "\u3001".join(day.isoformat() for day in missing_trip_dates)
        return WeatherSection(
            mode="seasonal_guidance",
            summary=(
                f"{destination_city}\u672a\u53d6\u5f97\u65c5\u884c\u65e5\u671f\u5185\u7684\u5929\u6c14\uff1b"
                f"\u7f3a\u5c11 {missing}\uff0c\u8bf7\u51fa\u53d1\u524d\u590d\u6838\u5b9e\u65f6\u9884\u62a5\u3002"
            ),
            packing_notes=["\u51c6\u5907\u8f7b\u4fbf\u96e8\u5177", "\u643a\u5e26\u8212\u9002\u6b65\u884c\u978b", "\u7f3a\u5931\u65e5\u671f\u51fa\u53d1\u524d\u91cd\u65b0\u67e5\u8be2"],
        )

    if not forecast_days:
        return WeatherSection(
            mode="unavailable",
            summary=f"{destination_city}\u5b9e\u65f6\u5929\u6c14\u6570\u636e\u5f53\u524d\u4e0d\u53ef\u7528\uff0c\u8bf7\u51fa\u53d1\u524d\u91cd\u65b0\u67e5\u8be2\u3002",
            packing_notes=["\u51c6\u5907\u8f7b\u4fbf\u96e8\u5177", "\u643a\u5e26\u8212\u9002\u6b65\u884c\u978b", "\u51fa\u53d1\u524d\u91cd\u65b0\u67e5\u8be2\u5b9e\u65f6\u9884\u62a5"],
        )

def _trip_dates(departure_date: date, return_date: date) -> list[date]:
    return [
        departure_date + timedelta(days=offset)
        for offset in range((return_date - departure_date).days + 1)
    ]


def _forecast_date(item: dict[str, str]) -> date | None:
    value = item.get("date")
    if not value or not _is_iso_date(value):
        return None
    return date.fromisoformat(value)


def _format_forecast_item(item: dict[str, str]) -> str:
    date_text = item.get("date", "")
    weather_text = item.get("text", "")
    temp_min = item.get("temp_min")
    temp_max = item.get("temp_max")
    temperature = f" {temp_min}-{temp_max}°C" if temp_min and temp_max else ""
    return f"{date_text}: {weather_text}{temperature}".strip()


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
        logger.warning(
            "weather forecast unavailable: missing hefeng config for destination_city=%s",
            destination_city,
        )
        return []

    host = config.hefeng_host.rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = f"https://{host}"
    forecast_days = _forecast_days_for_trip(departure_date, return_date, today or date.today())
    if forecast_days is None:
        logger.warning(
            "weather forecast unavailable: trip outside real forecast window for destination_city=%s departure_date=%s return_date=%s",
            destination_city,
            departure_date,
            return_date,
        )
        return []

    payload = _fetch_hefeng_payload(host, destination_city, config.hefeng_key, forecast_days)
    if not _daily_items(payload) and config.baidu_ak:
        logger.info(
            "weather forecast fallback: retrying with baidu geocoding for destination_city=%s",
            destination_city,
        )
        if coordinates := _fetch_baidu_coordinates(destination_city, config.baidu_ak):
            payload = _fetch_hefeng_payload(host, coordinates, config.hefeng_key, forecast_days)
        else:
            logger.warning(
                "weather forecast unavailable: baidu geocoding failed for destination_city=%s",
                destination_city,
            )

    daily_items = _daily_items(payload)
    if not daily_items:
        logger.warning(
            "weather forecast unavailable: no daily forecast payload for destination_city=%s",
            destination_city,
        )
    else:
        logger.info(
            "weather forecast retrieved: destination_city=%s forecast_days=%d",
            destination_city,
            len(daily_items),
        )
    return _parse_daily_forecasts(daily_items)


async def fetch_hefeng_forecast_async(
    destination_city: str,
    config: ServiceConfig,
    *,
    departure_date: date | None = None,
    return_date: date | None = None,
    today: date | None = None,
) -> list[dict[str, str]]:
    return await asyncio.to_thread(
        fetch_hefeng_forecast,
        destination_city,
        config,
        departure_date=departure_date,
        return_date=return_date,
        today=today,
    )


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
    except Exception as exc:
        logger.warning(
            "weather provider request failed for location=%s forecast_days=%s: %s",
            location,
            forecast_days,
            exc,
        )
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
    except Exception as exc:
        logger.warning(
            "weather geocoding request failed for destination_city=%s: %s",
            destination_city,
            exc,
        )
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


def _get_weather_context(
    destination_city: str,
    departure_date: date,
    return_date: date,
) -> WeatherSection:
    """Return normalized weather context for a destination and travel window."""
    current_day = date.today()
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
        today=current_day,
        forecast_window_exceeded=(
            _forecast_days_for_trip(departure_date, return_date, current_day) is None
        ),
    )


async def _aget_weather_context(
    destination_city: str,
    departure_date: date,
    return_date: date,
) -> WeatherSection:
    """Return normalized weather context for a destination and travel window."""
    current_day = date.today()
    forecast_days = await fetch_hefeng_forecast_async(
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
        today=current_day,
        forecast_window_exceeded=(
            _forecast_days_for_trip(departure_date, return_date, current_day) is None
        ),
    )


get_weather_context = StructuredTool.from_function(
    func=_get_weather_context,
    coroutine=_aget_weather_context,
    name="get_weather_context",
    description="Return normalized weather context for a destination and travel window.",
)
