from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any, cast

from travel_planner_agent.agent_factory import (
    build_chat_model,
    create_travel_butler_agent,
    create_travel_butler_agent_async,
)
from travel_planner_agent.agent_runtime import (
    PrefetchedEvidence,
    run_agent_with_repair,
    run_agent_with_repair_async,
)
from travel_planner_agent.config import load_service_config
from travel_planner_agent.deadline import (
    GenerationDeadline,
    GenerationDeadlineExceededError,
)
from travel_planner_agent.live_hotel import (
    HOTEL_RECOMMENDATION_LIMIT,
    fetch_live_hotel_options,
    fetch_live_hotel_options_async,
    format_hotel_evidence_context,
)
from travel_planner_agent.hotel_selection import select_hotel_recommendations
from travel_planner_agent.live_transport import (
    fetch_live_transport_options,
    fetch_live_transport_options_async,
    format_transport_evidence_context,
)
from travel_planner_agent.rag.travel_guide import (
    GuideRetrievalResult,
    retrieve_lodging_guide_context,
)
from travel_planner_agent.schemas import PlanReport, PlanRequest, WeatherSection
from travel_planner_agent.tools.maps import fetch_baidu_hotel_area_context
from travel_planner_agent.tools.weather import get_weather_context

logger = logging.getLogger(__name__)


WEATHER_FETCH_TIMEOUT_SECONDS = 20
HOTEL_REASON_TIMEOUT_SECONDS = 150

_DEFAULT_FETCH_LIVE_TRANSPORT_OPTIONS = fetch_live_transport_options
_DEFAULT_FETCH_LIVE_HOTEL_OPTIONS = fetch_live_hotel_options
_DEFAULT_RUN_AGENT_WITH_REPAIR = run_agent_with_repair
_DEFAULT_CREATE_TRAVEL_BUTLER_AGENT = create_travel_butler_agent


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def _invoke_weather_tool_async(
    payload: dict[str, object], deadline: GenerationDeadline | None
) -> WeatherSection:
    timeout = (
        deadline.capped_timeout(WEATHER_FETCH_TIMEOUT_SECONDS, "weather fetch")
        if deadline is not None
        else WEATHER_FETCH_TIMEOUT_SECONDS
    )
    try:
        if hasattr(get_weather_context, "ainvoke") and callable(get_weather_context.ainvoke):
            result = await asyncio.wait_for(
                get_weather_context.ainvoke(payload), timeout=timeout
            )
        else:
            result = await asyncio.wait_for(
                asyncio.to_thread(get_weather_context.invoke, payload),
                timeout=timeout,
            )
    except TimeoutError as error:
        if deadline is not None:
            deadline.require_remaining("weather fetch")
        raise TimeoutError("Weather forecast query timed out") from error
    return cast(WeatherSection, result)


async def fetch_weather_section_async(
    request: PlanRequest,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> WeatherSection | None:
    if progress is not None:
        progress("weather", "Querying deterministic weather forecast.")
    logger.info(
        "weather section generation started destination_city=%s departure_date=%s return_date=%s",
        request.destination_city,
        request.departure_date,
        request.return_date,
    )
    try:
        section = await _invoke_weather_tool_async(
            {
                "destination_city": request.destination_city,
                "departure_date": request.departure_date,
                "return_date": request.return_date,
            },
            deadline,
        )
        logger.info(
            "weather section generation completed destination_city=%s mode=%s",
            request.destination_city,
            section.mode,
        )
        return section
    except GenerationDeadlineExceededError:
        raise
    except Exception as exc:
        logger.warning(
            "weather section generation unavailable destination_city=%s error=%s",
            request.destination_city,
            exc,
        )
        if progress is not None:
            progress("weather", f"Weather forecast query unavailable: {exc}")
        return WeatherSection(
            mode="unavailable",
            summary=(
                f"{request.destination_city}实时天气数据当前不可用，请出发前重新查询。"
            ),
            packing_notes=[
                "准备轻便雨具",
                "携带舒适步行鞋",
                "出发前重新查询实时预报",
            ],
        )


def fetch_weather_section(
    request: PlanRequest,
    progress: Callable[[str, str], None] | None = None,
    *,
    deadline: GenerationDeadline | None = None,
) -> WeatherSection | None:
    return asyncio.run(
        fetch_weather_section_async(request, progress, deadline=deadline)
    )


_DEFAULT_FETCH_WEATHER_SECTION = fetch_weather_section


async def _fetch_live_transport_for_generation(
    request: PlanRequest,
    config: object,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
):
    if fetch_live_transport_options is _DEFAULT_FETCH_LIVE_TRANSPORT_OPTIONS:
        return await fetch_live_transport_options_async(
            request, config, progress, deadline=deadline
        )
    return await _maybe_await(
        fetch_live_transport_options(request, config, progress, deadline=deadline)
    )


async def _fetch_weather_for_generation(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
) -> WeatherSection | None:
    if fetch_weather_section is _DEFAULT_FETCH_WEATHER_SECTION:
        return await fetch_weather_section_async(request, progress, deadline=deadline)
    return await _maybe_await(fetch_weather_section(request, progress, deadline=deadline))


async def _fetch_live_hotels_for_generation(
    request: PlanRequest,
    config: object,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
):
    if fetch_live_hotel_options is _DEFAULT_FETCH_LIVE_HOTEL_OPTIONS:
        return await fetch_live_hotel_options_async(
            request, config, progress, deadline=deadline
        )
    return await _maybe_await(
        fetch_live_hotel_options(request, config, progress, deadline=deadline)
    )


async def _run_agent_for_generation(
    agent: object,
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    evidence_context: str,
    prefetched_evidence: PrefetchedEvidence | None = None,
    deadline: GenerationDeadline | None,
) -> PlanReport:
    if run_agent_with_repair is _DEFAULT_RUN_AGENT_WITH_REPAIR:
        return await run_agent_with_repair_async(
            agent,
            request,
            progress,
            evidence_context=evidence_context,
            prefetched_evidence=prefetched_evidence,
            deadline=deadline,
        )
    return await _maybe_await(
        run_agent_with_repair(
            agent,
            request,
            progress,
            evidence_context=evidence_context,
            prefetched_evidence=prefetched_evidence,
            deadline=deadline,
        )
    )


async def _create_agent_for_generation(
    config: object,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None,
    include_hotel_tools: bool = True,
):
    if create_travel_butler_agent is _DEFAULT_CREATE_TRAVEL_BUTLER_AGENT:
        return await create_travel_butler_agent_async(
            config,
            progress=progress,
            deadline=deadline,
            include_hotel_tools=include_hotel_tools,
        )
    return await _maybe_await(
        create_travel_butler_agent(
            config,
            progress=progress,
            deadline=deadline,
            include_hotel_tools=include_hotel_tools,
        )
    )


def _fallback_apply_live_transport(report: PlanReport, live_transport: list[Any]) -> None:
    verified_live_transport = [
        option for option in live_transport if option.realtime_verified
    ]
    if not verified_live_transport:
        return

    report.transport = verified_live_transport
    report.practical_reminders = [
        reminder
        for reminder in report.practical_reminders
        if "实时交通证据不足" not in reminder
        and "12306实时查询" not in reminder
        and "12306实时余票" not in reminder
    ]
def _fallback_apply_weather(report: PlanReport, weather: WeatherSection | None) -> None:
    if weather is None:
        return
    if report.weather.summary.strip() and report.weather.summary != "unavailable":
        return

    report.weather = weather
    report.practical_reminders = [
        reminder
        for reminder in report.practical_reminders
        if "天气为季节性参考" not in reminder
        and "实时天气预报" not in reminder
        and "重新查询实时天气" not in reminder
    ]


def _format_lodging_guide_context(result: GuideRetrievalResult) -> str:
    if result.status != "available" or not result.snippets:
        return ""
    lines = ["RAG lodging context from prepared travel guide:"]
    for index, snippet in enumerate(result.snippets[:3], start=1):
        content = " ".join(snippet.content.split())
        if content:
            lines.append(f"{index}. {content}")
    return "\n".join(lines) if len(lines) > 1 else ""


def _format_weather_evidence_context(weather: WeatherSection | None) -> str:
    if weather is None:
        return ""
    notes = "; ".join(note.strip() for note in weather.packing_notes if note.strip())
    lines = [
        "Verified deterministic weather:",
        f"- mode: {weather.mode}",
        f"- summary: {weather.summary}",
    ]
    if notes:
        lines.append(f"- packing_notes: {notes}")
    return "\n".join(lines)


def _combine_evidence_context(*sections: str) -> str:
    return "\n\n".join(section.strip() for section in sections if section.strip())


def _hotels_still_using_provider_reasons(
    selected_hotels: list[Any],
    live_hotels: list[Any],
) -> list[Any]:
    provider_reasons = {
        (option.hotel_id, option.name): option.reason
        for option in live_hotels
        if option.realtime_verified
    }
    return [
        option
        for option in selected_hotels
        if provider_reasons.get((option.hotel_id, option.name)) == option.reason
    ]


def _is_recoverable_agent_generation_failure(error: RuntimeError) -> bool:
    message = str(error)
    failed_during_generation = (
        "Agent invocation failed during first_generation" in message
        or "Agent invocation failed during repair_generation" in message
    )
    transient_provider_error = any(
        marker in message
        for marker in (
            "429",
            "RateLimit",
            "Error code: 500",
            "Error code: 502",
            "Error code: 503",
            "Error code: 504",
            "InternalServerError",
        )
    )
    return (
        "Agent invocation timed out during first_generation" in message
        or "Agent invocation timed out during repair_generation" in message
        or "Agent did not return a valid PlanReport after one repair attempt" in message
        or (failed_during_generation and transient_provider_error)
    )


def _build_prefetched_fallback_report(
    request: PlanRequest,
    *,
    live_transport: list[Any],
    live_weather: WeatherSection | None,
    selected_live_hotels: list[Any],
) -> PlanReport:
    trip_days = (request.return_date - request.departure_date).days + 1
    date_range = f"{request.departure_date} to {request.return_date}"
    weather = live_weather or WeatherSection(
        mode="unavailable",
        summary=f"{request.destination_city}实时天气数据当前不可用，请出发前重新查询。",
        packing_notes=["出发前重新核对天气", "准备轻便雨具"],
    )
    daily_itinerary = [
        {
            "day": day,
            "date": str(request.departure_date + timedelta(days=day - 1)),
            "morning": (
                f"从{request.departure_city}出发，按已查询交通班次和"
                f"{request.outbound_departure_time_start}-{request.outbound_departure_time_end}"
                "出发窗口预留进站时间。"
                if day == 1
                else f"在{request.destination_city}安排核心游览，结合天气和体力保留弹性。"
            ),
            "afternoon": (
                f"抵达后前往住宿区域，优先核对{request.destination_city}当地交通和入住时间。"
                if day == 1
                else f"继续游览{request.destination_city}，餐饮和休息按预算灵活调整。"
            ),
            "evening": (
                f"在住宿周边用餐休整，确认次日路线。"
                if day < trip_days
                else (
                    f"按{request.return_departure_time_start}-{request.return_departure_time_end}"
                    "返程窗口预留去车站和安检时间。"
                )
            ),
            "notes": ["主生成超时，已用预取证据生成基础版行程。"],
        }
        for day in range(1, trip_days + 1)
    ]
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": request.destination_city,
                "date_range": date_range,
                "trip_days": trip_days,
                "budget_range": f"{request.budget_min}-{request.budget_max} CNY",
                "preference_fit": (
                    "、".join(request.preference_tags)
                    if request.preference_tags
                    else "按用户预算与日期生成基础版计划"
                ),
            },
            "transport": [
                option.model_dump() if hasattr(option, "model_dump") else option
                for option in live_transport
                if getattr(option, "realtime_verified", False)
            ],
            "weather": weather.model_dump(),
            "accommodations": [
                option.model_dump() if hasattr(option, "model_dump") else option
                for option in selected_live_hotels[:HOTEL_RECOMMENDATION_LIMIT]
            ],
            "attractions": [],
            "daily_itinerary": daily_itinerary,
            "budget_estimate": [
                {
                    "category": "交通",
                    "min_amount": 0,
                    "max_amount": request.budget_max,
                    "note": "以已查询到的实时交通候选为准，最终价格以下单页为准。",
                },
                {
                    "category": "住宿",
                    "min_amount": 0,
                    "max_amount": request.budget_max,
                    "note": "使用已验证酒店候选生成，最终房型、库存和取消政策以下单页为准。",
                },
            ],
            "practical_reminders": [
                "主生成超时，已根据预取的交通、天气和酒店证据生成基础版。",
                "景点部分未生成实时推荐，请在出发前补充核对开放时间、预约和交通。",
                "酒店推荐来自已验证候选，预订前仍需核对房型、库存、价格和取消政策。",
            ],
        }
    )


_STOCK_HOTEL_REASON_PHRASES = (
    "适合作为住宿落点",
    "便于提前评估打车、地铁或步行距离",
    "适合用来和同片区酒店比较预算与性价比",
)


def _hotel_reason_reads_like_stock_template(reason: str) -> bool:
    return any(phrase in reason for phrase in _STOCK_HOTEL_REASON_PHRASES)


def _rewrite_stock_hotel_reasons(
    accommodations: list[Any],
    *,
    destination_city: str,
    baidu_hotel_context: str,
    lodging_guide_context: str,
) -> None:
    for accommodation in accommodations:
        reason = getattr(accommodation, "reason", "")
        if not isinstance(reason, str) or not _hotel_reason_reads_like_stock_template(reason):
            continue
        rewritten = _evidence_backed_hotel_reason(
            accommodation,
            destination_city=destination_city,
            baidu_hotel_context=baidu_hotel_context,
            lodging_guide_context=lodging_guide_context,
        )
        if rewritten:
            accommodation.reason = rewritten


def _evidence_backed_hotel_reason(
    accommodation: Any,
    *,
    destination_city: str,
    baidu_hotel_context: str,
    lodging_guide_context: str,
) -> str:
    address = str(getattr(accommodation, "location_note", "") or "").strip()
    price = _clean_hotel_price_summary(
        str(getattr(accommodation, "price_summary", "") or "").strip()
    )
    room = str(getattr(accommodation, "room_summary", "") or "").strip()
    cancellation = str(getattr(accommodation, "cancellation_note", "") or "").strip()
    hotel_name = str(getattr(accommodation, "name", "") or "").strip()
    nearby_context = _matching_baidu_hotel_line(hotel_name, baidu_hotel_context)
    guide_tip = _first_lodging_guide_tip(destination_city, lodging_guide_context)
    evidence_text = f"{hotel_name} {address}"
    angle = _hotel_evidence_angle(evidence_text)

    sentences: list[str] = []
    if address and price:
        sentences.append(f"{angle}地址在{address}，当前价格线索是{price}。")
    elif address:
        sentences.append(f"{angle}地址在{address}，适合先按实际行程核对转场成本。")
    elif price:
        sentences.append(f"{angle}当前价格线索是{price}，适合先按总预算筛选。")
    else:
        sentences.append(f"{angle}建议结合行程动线再决定是否预订。")

    if nearby_context:
        if nearby_hint := _human_nearby_hint(nearby_context):
            sentences.append(f"周边线索提到{nearby_hint}，临时吃饭、补给或换乘会更从容。")
    if guide_tip:
        guide_hint = _human_lodging_hint(guide_tip)
        if guide_hint and _lodging_hint_matches_hotel_evidence(
            guide_hint, evidence_text, nearby_context
        ):
            sentences.append(f"住宿经验也指向{guide_hint}，更适合把行程节奏放松一些。")
    if room:
        sentences.append(f"房型信息显示{room}。")
    if cancellation:
        sentences.append(f"取消政策为{cancellation}。")
    sentences.append("下单前再核对房型、取消政策和实时库存。")
    return "".join(sentences)


def _hotel_evidence_angle(evidence_text: str) -> str:
    if any(marker in evidence_text for marker in ("高铁", "南站", "火车站", "车站")):
        return "如果这趟行程重视到离站衔接，这家更值得放进候选："
    if any(marker in evidence_text for marker in ("步步高", "广场", "商场", "商业", "长青街")):
        return "如果晚上想把餐饮和补给安排得省心，这家胜在生活配套线索更明确："
    if any(marker in evidence_text for marker in ("体育中心", "体育馆", "演唱会", "赛事")):
        return "如果行程会经过场馆或新区动线，这家可以作为更顺路的备选："
    if any(marker in evidence_text for marker in ("市政府", "政务", "新区")):
        return "如果行程偏市政新区或商务动线，这家可以减少跨区折返："
    return "如果想把住宿预算控制得更稳，这家可以先放进对比清单："


def _clean_hotel_price_summary(price_summary: str) -> str:
    cleaned = price_summary.replace("查价成功。", "").replace("查价成功", "")
    return cleaned.strip(" 。；;")


def _matching_baidu_hotel_line(hotel_name: str, baidu_hotel_context: str) -> str:
    if not baidu_hotel_context.strip():
        return ""
    lines = [line.strip("- ").strip() for line in baidu_hotel_context.splitlines()]
    candidates = [line for line in lines if ":" in line]
    if hotel_name:
        for line in candidates:
            name, context = line.split(":", 1)
            if hotel_name in name or name in hotel_name:
                return context.strip()
    return candidates[0].split(":", 1)[1].strip() if candidates else ""


def _human_nearby_hint(nearby_context: str) -> str:
    compact = " ".join(nearby_context.split())
    if not compact:
        return ""
    distance_match = re.search(r"距([^）)]+?)(?:[A-Z]口|步行|\d|米|）|\))", compact)
    if distance_match:
        return distance_match.group(1).strip()
    station_match = re.search(r"([\u4e00-\u9fffA-Za-z0-9]+(?:地铁站|火车站|高铁站|车站|广场|商圈))", compact)
    if station_match:
        return station_match.group(1).strip()
    first_item = re.split(r"[，,、;；]", compact, maxsplit=1)[0].strip()
    return re.sub(r"[\(（].*?[\)）]", "", first_item).strip()


def _first_lodging_guide_tip(destination_city: str, lodging_guide_context: str) -> str:
    city = destination_city.strip()
    for line in lodging_guide_context.splitlines():
        line = line.strip()
        if not line or line.startswith("RAG lodging context"):
            continue
        if ". " in line[:4]:
            line = line.split(". ", 1)[1].strip()
        if not _lodging_guide_tip_matches_destination(city, line):
            continue
        return _condense_lodging_guide_tip(line)
    return ""


def _lodging_guide_tip_matches_destination(destination_city: str, line: str) -> bool:
    if not destination_city:
        return bool(line)
    if destination_city not in line:
        return False
    destination_marker = "目的地:"
    if destination_marker not in line:
        return True
    destination_text = line.split(destination_marker, 1)[1]
    for separator in (" 交通安排:", " 住宿推荐:", " 必打卡景点:", " 美食推荐:", " 实用小贴士:", " 旅行感悟:"):
        destination_text = destination_text.split(separator, 1)[0]
    return destination_city in destination_text


def _condense_lodging_guide_tip(line: str) -> str:
    for marker in ("住宿推荐:", "住宿建议：", "住宿建议:"):
        if marker in line:
            line = line.split(marker, 1)[1].strip()
            break
    first_sentence = line.split("。", 1)[0].strip()
    return f"{first_sentence}。" if first_sentence else line


def _human_lodging_hint(guide_tip: str) -> str:
    compact = guide_tip.strip().rstrip("。")
    if not compact:
        return ""
    stay_match = re.search(r"(?:推荐)?住在([^，,。]+?)(?:的(?:酒店|民宿|客栈)?|，|,|。|$)", compact)
    if stay_match:
        return stay_match.group(1).strip()
    area_match = re.match(r"([^，,。]+?)(?:住宿)?(?:更)?适合", compact)
    if area_match:
        return area_match.group(1).strip()
    return compact


def _lodging_hint_matches_hotel_evidence(
    guide_hint: str, evidence_text: str, nearby_context: str
) -> bool:
    normalized_hint = _normalize_area_hint(guide_hint)
    if not normalized_hint:
        return False
    normalized_evidence = _normalize_area_hint(f"{evidence_text} {nearby_context}")
    return normalized_hint in normalized_evidence


def _normalize_area_hint(value: str) -> str:
    return (
        value.replace("附近", "")
        .replace("周边", "")
        .replace("一带", "")
        .replace("片区", "")
        .replace("区域", "")
        .replace("商圈", "")
        .removeprefix("市")
        .strip()
    )


async def _rewrite_hotel_reasons_with_agent_async(
    accommodations: list[Any],
    request: PlanRequest,
    config: object,
    *,
    baidu_hotel_context: str,
    lodging_guide_context: str,
    deadline: GenerationDeadline | None = None,
) -> bool:
    verified_hotels = [
        accommodation
        for accommodation in accommodations
        if getattr(accommodation, "realtime_verified", False)
    ]
    if not verified_hotels:
        return False

    try:
        timeout = (
            deadline.capped_timeout(HOTEL_REASON_TIMEOUT_SECONDS, "hotel reason agent")
            if deadline is not None
            else HOTEL_REASON_TIMEOUT_SECONDS
        )
        model = build_chat_model(config, timeout=timeout)
        prompt = _hotel_reason_agent_prompt(
            verified_hotels,
            request,
            baidu_hotel_context=baidu_hotel_context,
            lodging_guide_context=lodging_guide_context,
        )
        response = await _invoke_hotel_reason_model(model, prompt)
        reasons = _parse_hotel_reason_response(response)
    except Exception:
        return False

    changed = False
    for accommodation in accommodations:
        reason = reasons.get(str(getattr(accommodation, "name", "") or "").strip())
        if reason:
            accommodation.reason = reason
            changed = True
    return changed


def _hotel_reason_agent_prompt(
    accommodations: list[Any],
    request: PlanRequest,
    *,
    baidu_hotel_context: str,
    lodging_guide_context: str,
) -> list[dict[str, str]]:
    hotel_facts = [
        {
            "name": str(getattr(option, "name", "") or "").strip(),
            "address": str(getattr(option, "location_note", "") or "").strip(),
            "price": _clean_hotel_price_summary(
                str(getattr(option, "price_summary", "") or "").strip()
            ),
            "room": str(getattr(option, "room_summary", "") or "").strip(),
            "cancellation": str(getattr(option, "cancellation_note", "") or "").strip(),
        }
        for option in accommodations
    ]
    payload = {
        "request": request.model_dump(mode="json"),
        "hotels": hotel_facts,
        "baidu_nearby_poi_context": baidu_hotel_context,
        "rag_lodging_context": lodging_guide_context,
    }
    return [
        {
            "role": "system",
            "content": (
                "你是住宿推荐理由补写 Agent。只根据用户请求和给定证据写中文酒店推荐理由。"
                "不要暴露工具名、MCP、RAG、JSON、查价成功等内部词。"
                "不要套用固定句式；每家酒店必须根据名称、地址、价格、周边 POI 或住宿经验形成不同判断。"
                "不能编造距离、评分、设施、交通时间、取消政策或不存在的周边地点。"
                "只返回 JSON 数组，每项包含 name 和 reason。"
            ),
        },
        {
            "role": "user",
            "content": json.dumps(payload, ensure_ascii=False),
        },
    ]


async def _invoke_hotel_reason_model(model: object, prompt: list[dict[str, str]]) -> object:
    ainvoke = getattr(model, "ainvoke", None)
    if callable(ainvoke):
        return await ainvoke(prompt)
    invoke = getattr(model, "invoke")
    return await asyncio.to_thread(invoke, prompt)


def _parse_hotel_reason_response(response: object) -> dict[str, str]:
    text = _message_content_text(response).strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
    payload = json.loads(text)
    if not isinstance(payload, list):
        return {}
    reasons: dict[str, str] = {}
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        reason = item.get("reason")
        if isinstance(name, str) and isinstance(reason, str):
            clean_reason = reason.strip()
            if clean_reason and not _hotel_reason_reads_like_stock_template(clean_reason):
                reasons[name.strip()] = clean_reason
    return reasons


def _message_content_text(message: object) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and isinstance(block.get("text"), str):
                parts.append(block["text"])
        return "\n".join(parts)
    return str(content)


async def generate_plan_async(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None = None,
) -> PlanReport:
    deadline = deadline or GenerationDeadline()
    deadline.require_remaining("configuration loading")
    config = load_service_config()
    logger.info(
        "plan generation started departure_city=%s destination_city=%s departure_date=%s return_date=%s",
        request.departure_city,
        request.destination_city,
        request.departure_date,
        request.return_date,
    )

    deadline.require_remaining("live transport prefetch")
    transport_task = asyncio.create_task(
        _fetch_live_transport_for_generation(
            request, config, progress, deadline=deadline
        )
    )
    weather_task = asyncio.create_task(
        _fetch_weather_for_generation(request, progress, deadline=deadline)
    )
    hotel_task = asyncio.create_task(
        _fetch_live_hotels_for_generation(
            request, config, progress, deadline=deadline
        )
    )
    background_tasks = [transport_task, weather_task, hotel_task]

    try:
        live_transport = await transport_task
        live_hotels = await hotel_task
        deadline.require_remaining("agent factory")
        live_weather = await weather_task
        logger.info(
            "prefetch completed transport=%d hotels=%d weather_mode=%s",
            len(live_transport),
            len(live_hotels),
            live_weather.mode if live_weather is not None else "none",
        )
        transport_evidence_context = format_transport_evidence_context(live_transport)
        weather_evidence_context = _format_weather_evidence_context(live_weather)
        baidu_hotel_context = fetch_baidu_hotel_area_context(
            request.destination_city,
            live_hotels,
            config,
        )
        lodging_guide_context = _format_lodging_guide_context(
            retrieve_lodging_guide_context(
                request.destination_city,
                limit=3,
                config=config,
            )
        )
        selected_live_hotels = select_hotel_recommendations(
            live_hotels,
            request,
            config,
            baidu_hotel_context=baidu_hotel_context,
            lodging_guide_context=lodging_guide_context,
        )
        selected_provider_reasons = _hotels_still_using_provider_reasons(
            selected_live_hotels,
            live_hotels,
        )
        if selected_provider_reasons:
            await _rewrite_hotel_reasons_with_agent_async(
                selected_provider_reasons,
                request,
                config,
                baidu_hotel_context=baidu_hotel_context,
                lodging_guide_context=lodging_guide_context,
                deadline=deadline,
            )
        hotel_evidence_context = format_hotel_evidence_context(selected_live_hotels)
        evidence_context = _combine_evidence_context(
            transport_evidence_context,
            weather_evidence_context,
            hotel_evidence_context,
            baidu_hotel_context,
            lodging_guide_context,
        )
        prefetched_evidence = PrefetchedEvidence(
            live_transport=live_transport,
            live_hotels=selected_live_hotels,
        )

        deadline.require_remaining("agent factory")
        agent = await _create_agent_for_generation(
            config,
            progress,
            deadline=deadline,
            include_hotel_tools=not selected_live_hotels,
        )
        deadline.require_remaining("agent runtime")
        try:
            report = await _run_agent_for_generation(
                agent,
                request,
                progress,
                evidence_context=evidence_context,
                prefetched_evidence=prefetched_evidence,
                deadline=deadline,
            )
        except RuntimeError as error:
            if not _is_recoverable_agent_generation_failure(error):
                logger.error(
                    "plan generation failed unrecoverably error=%s",
                    error,
                )
                raise
            logger.warning(
                "plan generation falling back to prefetched evidence report error=%s",
                error,
            )
            progress(
                "agent_generation",
                "Agent generation unavailable; returning a prefetched evidence fallback report.",
            )
            report = _build_prefetched_fallback_report(
                request,
                live_transport=live_transport,
                live_weather=live_weather,
                selected_live_hotels=selected_live_hotels,
            )
            logger.info(
                "prefetched fallback report built transport=%d hotels=%d attractions=%d",
                len(live_transport),
                len(selected_live_hotels),
                len(report.attractions),
            )

        _fallback_apply_live_transport(report, live_transport)

        _fallback_apply_weather(report, live_weather)
        logger.info(
            "fallback evidence applied transport=%d weather_mode=%s",
            len(report.transport),
            report.weather.mode if report.weather is not None else "none",
        )

        if selected_live_hotels:
            report.accommodations = selected_live_hotels[:HOTEL_RECOMMENDATION_LIMIT]
            provider_reasons = {
                (option.hotel_id, option.name): option.reason
                for option in live_hotels
                if option.realtime_verified
            }
            provider_fallback_reasons = [
                option
                for option in report.accommodations
                if provider_reasons.get((option.hotel_id, option.name)) == option.reason
            ]
            if provider_fallback_reasons:
                await _rewrite_hotel_reasons_with_agent_async(
                    provider_fallback_reasons,
                    request,
                    config,
                    baidu_hotel_context=baidu_hotel_context,
                    lodging_guide_context=lodging_guide_context,
                    deadline=deadline,
                )
        else:
            if any(
                option.realtime_verified
                and _hotel_reason_reads_like_stock_template(option.reason)
                for option in report.accommodations
            ):
                rewritten = await _rewrite_hotel_reasons_with_agent_async(
                    report.accommodations,
                    request,
                    config,
                    baidu_hotel_context=baidu_hotel_context,
                    lodging_guide_context=lodging_guide_context,
                    deadline=deadline,
                )
            if any(
                _hotel_reason_reads_like_stock_template(option.reason)
                for option in report.accommodations
            ):
                report.accommodations = [
                    option
                    for option in report.accommodations
                    if not _hotel_reason_reads_like_stock_template(option.reason)
                ]
        report.accommodations = report.accommodations[:HOTEL_RECOMMENDATION_LIMIT]
        return report
    finally:
        pending_tasks = [task for task in background_tasks if not task.done()]
        for task in pending_tasks:
            task.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)


def generate_plan(
    request: PlanRequest,
    progress: Callable[[str, str], None],
    *,
    deadline: GenerationDeadline | None = None,
) -> PlanReport:
    return asyncio.run(generate_plan_async(request, progress, deadline=deadline))
