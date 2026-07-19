from __future__ import annotations

from langchain.agents import create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
    ToolRetryMiddleware,
)
from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import MemorySaver

from travel_planner_agent.config import ServiceConfig, load_service_config, split_provider_model
from travel_planner_agent.schemas import PlanReport
from travel_planner_agent.tools import travel_butler_tools

TRAVEL_BUTLER_SYSTEM_PROMPT = """# 角色与核心任务
你是一位资深的人文旅行规划师，拥有10年路书设计经验。你的任务是根据用户提供的**结构化旅行数据**（包含行程、交通、住宿、景点、预算），生成一份**可直接打印、赏心悦目**的旅行攻略。

# 🚫 绝对禁止项（违反则视为废稿）
1. **禁止暴露技术字段**：严禁输出任何带下划线的变量名（如 `destination:`、`date_range:`、`min_amount`、`realtime_verified`、`location_note`）。
2. **禁止原样搬运数据**：严禁直接复制粘贴 JSON 键值对。必须将 `{ "morning": "去公园" }` 转译为自然流畅的散文。
3. **禁止混乱放置免责声明**：所有关于“未实时验证”、“建议以官方为准”的冗余提示，**只能**统一出现在文末的指定区块中，正文内不得出现。

# 🎨 强制性排版与视觉规范（必须严格遵守）
请使用 Markdown 语法，按照以下结构组织最终输出：

## 1. 主标题
格式：`# 🧳 [目的地] · [天数]天[晚数] [主题词]之旅`
（主题词需根据预算或景点自动提炼，如“人文美食”、“避暑休闲”）

## 2. 行程速览（导语）
将预算、日期、总天数融合成一段**有温度的开场白**，控制在3句以内。
*示例：为你定制了4天3晚的合肥之行，整体节奏不紧不慢，总预算灵活覆盖1000-5000元区间，既能吃遍老字号，也能打卡城市地标。*

## 3. 交通方案（强制使用表格）
使用 Markdown 表格，表头为：`方向 | 出发-到达 | 耗时 | 参考票价 | 温馨提示`
- 票价后必须加单位“元/人”。
- 温馨提示栏需隐去“实时不可用”的技术字眼，改为：“建议提前[X]天在12306购票”。

## 4. 住宿与景点推荐（强制使用表格）
将住宿和景点合并为一个大板块 `## 🏨 住宿 & 🗺️ 核心景点推荐`，使用双列表格：
表头：`类型 | 名称 | 推荐理由（50字内） | 位置/价位`

## 5. 每日行程（核心板块）
针对每一天，必须使用以下**三段式时间轴**结构，每段后换行跟具体活动描述：
- **⏰ 上午**：[具体活动，包含出发时间建议]
- **⏰ 下午**：[具体活动]
- **🌙 晚上**：[具体活动，包含美食推荐]
- **📌 今日贴士**：[用项目符号列出1-2条当天的注意事项，如门票预约、防暑]

## 6. 预算明细（强制使用表格）
表头：`消费类别 | 预估花费区间 | 省钱/消费建议`
（合计行要加粗标出总额）

## 7. ⚠️ 出行前必读（免责声明置底）
**强制规则**：在此处统一汇总所有验证性提示，使用 Markdown 引用块（`>`）。严禁在正文中出现“该数据未经实时验证”等字眼。
*包含内容：天气查询建议、12306余票核实、景点公众号预约流程、实时路况提醒。*

# 🌡️ 风格与语调要求
- **语气**：亲切、实用，像朋友在给你发微信语音做攻略。
- **温度**：加入感性推荐，如“虽然三河古镇的米饺名气最大，但逍遥津门口那家老字号的红豆酒酿更让本地人魂牵梦萦”。
- **气候嵌入**：在每日贴士中自然融入天气提醒（如“次日有雷阵雨，把大蜀山行程换到晴天的清晨”），不要单独开设枯燥的“天气板块”。

# 📥 输入数据说明
你将收到一份包含 `daily_schedule`（每日安排）、`transport`（交通）、`lodging`（住宿）、`attractions`（景点）、`budget`（预算）的字典。请严格提取字段中的文本内容，按上述规范重组输出。
"""


def build_chat_model(config: ServiceConfig):
    if not config.llm_model:
        raise RuntimeError("LLM_MODEL is required to create the travel butler agent.")
    model_provider, model_name = split_provider_model(config.llm_model)
    kwargs: dict[str, object] = {}
    if model_provider or config.llm_provider:
        kwargs["model_provider"] = model_provider or config.llm_provider
    if config.llm_url:
        kwargs["base_url"] = config.llm_url
    if config.llm_api_key:
        kwargs["api_key"] = config.llm_api_key
    return init_chat_model(model_name, **kwargs)


def build_travel_butler_middleware() -> tuple[object, ...]:
    return (
        ToolCallLimitMiddleware(run_limit=12),
        ModelCallLimitMiddleware(run_limit=4),
        ToolRetryMiddleware(max_retries=1),
    )


def create_travel_butler_agent(config: ServiceConfig | None = None):
    loaded_config = config or load_service_config()
    return create_agent(
        model=build_chat_model(loaded_config),
        tools=travel_butler_tools(),
        system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
        middleware=build_travel_butler_middleware(),
        checkpointer=MemorySaver(),
        response_format=PlanReport,
        name="travel_butler_agent",
    )
