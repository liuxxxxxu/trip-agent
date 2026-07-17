from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

from travel_planner_agent.schemas import BudgetItem, DayPlan, Overview, PlanReport, PlanRequest
from travel_planner_agent.tools.accommodation import rank_accommodations
from travel_planner_agent.tools.maps import build_area_level_attractions
from travel_planner_agent.tools.trains import build_unavailable_transport
from travel_planner_agent.tools.weather import build_weather_section


def generate_plan(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    progress("maps", "正在解析城市与目的地片区")
    accommodation_candidates = [
        {"name": f"{request.destination_city}湖滨片区", "area": "湖滨", "price_level": 2},
        {"name": f"{request.destination_city}市中心片区", "area": "市中心", "price_level": 3},
        {"name": f"{request.destination_city}地铁沿线片区", "area": "地铁沿线", "price_level": 2},
    ]
    attractions = build_area_level_attractions(request.destination_city, request.preference_tags)

    progress("transport", "正在查询往返铁路交通")
    transport = build_unavailable_transport(request.departure_city, request.destination_city)

    progress("weather", "正在查询天气与季节性气候")
    weather = build_weather_section(
        request.destination_city,
        request.departure_date,
        request.return_date,
        forecast_days=[],
    )

    progress("accommodation", "正在生成可解释住宿建议")
    accommodations = rank_accommodations(
        accommodation_candidates,
        request.budget_min,
        request.budget_max,
        request.preference_tags,
    )

    progress("report", "正在生成结构化行程报告")
    days = (request.return_date - request.departure_date).days + 1
    itinerary = [
        DayPlan(
            day=index + 1,
            date=str(request.departure_date + timedelta(days=index)),
            morning=(
                "抵达、酒店寄存行李并适应城市节奏。"
                if index == 0
                else "安排核心景区或历史文化片区游览。"
            ),
            afternoon=(
                "游览核心景区，结合美食与步行路线。"
                if "美食" in request.preference_tags
                else "游览主要景点并预留休息时间。"
            ),
            evening=(
                "选择交通方便的商圈用餐，提前确认返程安排。"
                if index == days - 1
                else "轻松晚餐并整理第二天路线。"
            ),
            notes=["实时门票、开放时间和交通耗时需出发前核对。"],
        )
        for index in range(days)
    ]

    per_day_lodging_min = max(200, request.budget_min // max(days, 1) // 3)
    per_day_lodging_max = max(per_day_lodging_min, request.budget_max // max(days, 1) // 2)
    freeform_requirement = request.freeform_requirements.strip()[:240]
    weather_reminder = (
        "实时天气数据当前不可用，请在出发前通过天气服务重新查询。"
        if weather.mode == "unavailable"
        else "天气超出实时预报窗口时，请在临近出发时重新查询最新天气。"
    )

    return PlanReport(
        overview=Overview(
            destination=request.destination_city,
            date_range=f"{request.departure_date} 至 {request.return_date}",
            trip_days=days,
            budget_range=f"{request.budget_min}-{request.budget_max} 元",
            preference_fit=(
                f"围绕{('、'.join(request.preference_tags) or '常规旅行')}偏好组织，"
                "节奏以可执行和少折返为主。"
            ),
        ),
        transport=transport,
        weather=weather,
        accommodations=accommodations,
        attractions=attractions,
        daily_itinerary=itinerary,
        budget_estimate=[
            BudgetItem(
                category="往返交通",
                min_amount=300,
                max_amount=900,
                note="实时票价不可用时按高铁常见区间预估。",
            ),
            BudgetItem(
                category="住宿",
                min_amount=per_day_lodging_min * max(days - 1, 1),
                max_amount=per_day_lodging_max * max(days - 1, 1),
                note="按交通便利型住宿预估。",
            ),
            BudgetItem(
                category="餐饮",
                min_amount=120 * days,
                max_amount=260 * days,
                note="含当地特色餐饮弹性。",
            ),
            BudgetItem(
                category="门票与市内交通",
                min_amount=150,
                max_amount=500,
                note="按核心景区和公共交通预估。",
            ),
            BudgetItem(
                category="机动",
                min_amount=200,
                max_amount=500,
                note="用于天气、改签和临时活动。",
            ),
        ],
        practical_reminders=[
            *(
                [f"Traveler requirement (not real-time verified): {freeform_requirement}"]
                if freeform_requirement
                else []
            ),
            "铁路车次、余票和票价请以12306官方渠道为准。",
            "住宿和景点信息若未经实时验证，出发前请用地图核对位置、营业时间和评价。",
            weather_reminder,
            "不要把真实API Key提交到仓库或聊天记录。",
        ],
    )
