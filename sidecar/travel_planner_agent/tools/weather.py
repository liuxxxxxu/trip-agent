from __future__ import annotations

from datetime import date, timedelta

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
    if forecast_days and return_date <= forecast_limit:
        summaries = [f"{item.get('date', '')}: {item.get('text', '')}".strip() for item in forecast_days]
        return WeatherSection(
            mode="real_forecast",
            summary=f"{destination_city}实时天气预报：" + "；".join(summaries),
            packing_notes=["根据实时预报调整衣物", "出发前再次确认天气预警"],
        )

    if not forecast_days:
        return WeatherSection(
            mode="unavailable",
            summary=f"{destination_city}实时天气数据当前不可用；未将此情况误报为超出预报窗口。",
            packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新查询实时预报"],
        )

    return WeatherSection(
        mode="seasonal_guidance",
        summary=f"{destination_city}行程日期超出实时预报窗口，已使用季节性气候建议。",
        packing_notes=["准备轻便雨具", "携带舒适步行鞋", "出发前重新核对实时预报"],
    )
