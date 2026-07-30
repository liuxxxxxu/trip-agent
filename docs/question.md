# Agent 设计面试问题清单

> 视角：技术面试官
> 重点：Agent 设计、工具调用、中间件、runtime、降级、失败处理、校验
> 用法：先按问题自答，再用“追问点”检查自己是否讲清了工程取舍，而不只是背文件名。
## 后端智能体请求链路与数据流转

```mermaid
flowchart TD
    A["Rust sidecar_manager 写入 JSONL 请求<br/>ProtocolRequest: id, type=generate_plan, payload=PlanRequest"] --> B["Python stdio_server.process_line"]
    B --> C{"协议与请求校验"}
    C -- "INVALID_JSON / INVALID_REQUEST" --> E1["stdout: ErrorEvent<br/>stderr: traceback"]
    C -- "通过" --> D["default_generate<br/>加载 app config 后调用 agent_orchestrator.generate_plan"]

    D --> DL["GenerationDeadline<br/>共享 420s 端到端预算"]
    DL --> F["load_service_config<br/>读取 LLM / MCP / API / RAG 配置"]

    F --> G1["并发预取实时交通<br/>fetch_live_transport_options_async"]
    F --> G2["并发预取天气<br/>fetch_weather_section_async"]
    F --> G3["并发预取实时酒店<br/>fetch_live_hotel_options_async"]

    G1 --> H1["format_transport_evidence_context<br/>只保留 verified 交通候选"]
    G2 --> W["WeatherSection<br/>real_forecast / unavailable"]

    G3 --> G3A["Hotel MCP verified candidate pool<br/>最多 30 条去重酒店候选"]
    G3A --> G3B["deterministic dedupe / rank"]
    G3B --> G3C["LLM 选择恰好 6 家酒店<br/>只写 reason，不写事实"]
    G3C --> G3D["deterministic assembly<br/>代码拼装权威 AccommodationOption 事实"]
    G3D --> H2["format_hotel_evidence_context"]
    G3D --> H3["fetch_baidu_hotel_area_context"]
    F --> H4["retrieve_lodging_guide_context<br/>只查询已准备好的 Milvus RAG"]

    H1 --> I["combine evidence_context"]
    H2 --> I
    H3 --> I
    H4 --> I

    I --> J["create_travel_butler_agent_async"]
    J --> J1["加载 12306 MCP 工具<br/>可用时不注入本地 fallback"]
    J --> J2["加载 Hotel MCP 工具<br/>可用时不注入本地 fallback"]
    J1 --> J3["MCP timeout proxy<br/>工具名 sanitize / alias"]
    J2 --> J3
    J3 --> J4{"是否需要实时证据"}
    J4 -- "12306 可用" --> J5["不注入本地交通 fallback"]
    J4 -- "12306 不可用" --> J6["注入本地非实时交通 fallback"]
    J5 --> J7["filter_mountable_tools<br/>只挂载兼容工具"]
    J6 --> J7
    J7 --> J8["create_agent<br/>model + tools + system_prompt + middleware + MemorySaver + response_format=PlanReport"]

    J8 --> K["run_agent_with_repair_async"]
    K --> K1["build_agent_user_message<br/>PlanRequest 字段 + verified evidence context"]
    K1 --> K2["agent.ainvoke / invoke<br/>first_generation"]
    K2 --> K3["生成期工具调用<br/>12306 / weather / Baidu Places / RAG"]
    K3 --> K4["百度景点归一化<br/>过滤酒店/餐饮 POI；补充 Wikimedia 图片"]
    K4 --> L{"提取并校验 PlanReport"}

    L -- "结构或证据失败" --> M["repair 一次<br/>只允许返回合法 PlanReport JSON"]
    M --> N["repair_generation"]
    N --> O{"再次校验"}

    L -- "通过" --> P["证据清理与降级"]
    O -- "schema 仍失败" --> E2["抛 RuntimeError<br/>stdio_server 输出 ErrorEvent"]
    O -- "证据不足但可降级" --> P
    O -- "通过" --> P

    P --> P1["validate_live_transport_evidence<br/>校验 12306 去/返程与票价证据"]
    P --> P2["validate_live_hotel_evidence<br/>校验酒店搜索/详情证据"]
    P --> P3["_remove_unsupported_verified_attractions<br/>过滤酒店、餐饮和无证据 POI"]
    P --> P4["_downgrade_accommodations_to_non_realtime_guidance<br/>清理无证据酒店细节"]

    P1 --> Q["agent_orchestrator 后处理"]
    P2 --> Q
    P3 --> Q
    P4 --> Q
    Q --> Q1["_fallback_apply_live_transport<br/>verified 预取交通覆盖 report.transport"]
    Q --> Q2["_fallback_apply_weather<br/>确定性天气覆盖 report.weather"]
    Q --> Q3["酒店 fallback / 理由重写<br/>最终保留 6 条酒店推荐"]

    Q1 --> R["PlanReport"]
    Q2 --> R
    Q3 --> R
    R --> S["stdout: ResultEvent<br/>payload=PlanReport"]
    E2 --> T["stdout: ErrorEvent<br/>code=GENERATION_FAILED / AUTHENTICATION_FAILED"]
```

核心数据流可概括为：
```text
PlanRequest
  -> verified evidence context
  -> Agent first_generation / repair_generation
  -> PlanReport schema 校验
  -> 交通 / 酒店 / 景点证据校验
  -> 真实候选覆盖、诚实降级与最终输出
  -> ResultEvent(payload=PlanReport) 或 ErrorEvent
```


## 一、Agent 总体设计

### Q1. 你如何用一句话说明这个项目里的 Agent 不是普通聊天机器人？

面试官想考：你是否能区分“聊天式 LLM 调用”和“可交付的 Agent 产品”。

追问点：
- Agent 的输入契约是什么？为什么是 `PlanRequest`？
- Agent 的输出为什么必须是 `PlanReport`，而不是自由文本？
- Vue、Rust、Python sidecar 三层分别管什么？
- 哪些能力交给 Agent，哪些必须由确定性代码兜底？

### Q2. 为什么这个项目采用 Agent-first，而不是纯 orchestrator 固定流程？

面试官想考：你是否理解 Agent-first 的价值和风险。

追问点：
- Agent-first 带来的灵活性是什么？
- 固定流程更可控，为什么还值得引入 Agent？
- 项目如何避免 Agent 随意跳过工具或编造实时事实？
- 当前 `agent_orchestrator` 还保留了哪些确定性职责？

### Q3. `create_travel_butler_agent` 在创建 Agent 时注入了哪些东西？分别解决什么问题？

面试官想考：你是否知道 Agent 是模型、工具、提示词、中间件、checkpointer、结构化输出的组合体。

追问点：
- `build_chat_model` 如何从本地配置创建模型？
- 本地工具和 MCP 工具如何合并？
- system prompt 主要约束哪些高风险行为？
- `response_format=PlanReport` 的价值是什么？
- `MemorySaver().with_allowlist([PlanReport])` 为什么只做单次请求内状态？

### Q4. 为什么 Agent 的 user message 要用字段清单，而不是自然语言段落？

面试官想考：你是否把 prompt 当成接口设计，而不是随意拼一句话。

追问点：
- 时间窗口、预算、偏好这些字段如何降低歧义？
- 字段清单对测试有什么帮助？
- 如果用户自由需求和结构化字段冲突，应优先相信谁？

## 二、工具调用与工具装配

### Q5. 当前 Agent 可以使用哪些工具？哪些是本地工具，哪些是 MCP 工具？

面试官想考：你是否理解工具菜单的来源和边界。

追问点：
- 本地工具包括天气、地图、RAG、住宿、交通 fallback 等能力。
- 12306 和酒店 MCP 工具如何被加载？
- 为什么 MCP 工具调用外面要包一层超时代理？
- 工具名为什么需要 sanitize 和 alias 映射？

### Q6. 为什么工具模块要拆成“确定性能力函数”和 LangChain `@tool` 包装？

面试官想考：你是否理解工具不是给模型玩的函数，而是系统能力边界。

追问点：
- 哪些逻辑适合放在工具内部，而不是 prompt 内？
- 如何让工具不依赖真实 LLM 也能单测？
- 同一能力为什么既可以被 Agent 调用，也可以被 orchestrator 后处理调用？

### Q7. MCP 可用时，为什么要移除本地交通 fallback 工具？

面试官想考：你是否理解“工具菜单裁剪”比“提示词提醒”更可靠。

追问点：
- 如果同时暴露 12306 MCP 和 `get_transport_context`，Agent 可能犯什么错？
- 为什么不能只在 system prompt 里写“优先用 12306”？
- `requires_live_transport_evidence` 标记如何影响后续校验？

### Q8. `filter_mountable_tools` 为什么要用探针 Agent 验证工具是否可挂载？

面试官想考：你是否关注工具 schema 和模型兼容性问题。

追问点：
- 什么情况下一个工具“存在”但不能被 Agent 挂载？
- 挂载失败时为什么要过滤，而不是让整个 Agent 创建失败？
- 过滤结果如何通过 progress 暴露给桌面端？

### Q9. 酒店 MCP 工具为什么需要 payload 归一化？

面试官想考：你是否理解外部工具协议和模型输出之间经常存在格式缝隙。

追问点：
- `placeType` 中文别名为什么要映射成英文枚举？
- “杭州东站”等地点别名为什么要规范化？
- 这种归一化应该放在 prompt、前端，还是工具代理层？

## 三、中间件机制

### Q10. 这个项目用了哪些 Agent middleware？它们分别防什么风险？

面试官想考：你是否理解中间件是 Agent runtime 的护栏。

追问点：
- `ToolCallLimitMiddleware(run_limit=22)` 防止什么？
- `ModelCallLimitMiddleware(run_limit=8)` 防止什么？
- `ToolRetryMiddleware(max_retries=1)` 为什么只重试一次？
- 如果没有这些限制，桌面应用会出现哪些体验和成本问题？

### Q11. 工具重试和 `run_agent_with_repair` 的 repair 有什么区别？

面试官想考：你是否能区分“工具调用失败重试”和“最终结构化输出修复”。

追问点：
- Tool retry 发生在工具调用阶段。
- Repair 发生在 Agent 输出无法通过 schema 或证据校验之后。
- 为什么两者都不能无限循环？

### Q12. 中间件能否完全解决 Agent 可控性问题？

面试官想考：你是否知道中间件只是多层防线之一。

追问点：
- Prompt、工具菜单、schema、证据校验、后处理分别承担什么？
- 哪些问题必须靠确定性代码解决？
- 举例说明“不能把实时事实可靠性交给 prompt”。

## 四、Runtime 与跨进程协议

### Q13. 一次生成请求从前端到 Python Agent 的完整链路是什么？

面试官想考：你是否能讲清控制流和数据流。

追问点：
- Vue 如何触发 Tauri command？
- Rust 如何启动 Python sidecar？
- Python sidecar 如何读取 JSONL request？
- progress/result/error 事件如何返回？
- 成功后谁负责历史保存和 Markdown 导出？

### Q14. 为什么 Rust 和 Python 之间选择 JSONL over stdin/stdout，而不是 HTTP 服务？

面试官想考：你是否理解桌面 sidecar 的进程边界。

追问点：
- 不开放端口有什么安全和分发优势？
- stdout 为什么只能写协议 JSON？
- 日志、traceback 为什么必须写 stderr？
- 如果 stdout 混入普通日志，Rust 侧会发生什么？

### Q15. `GenerationDeadline` 解决了什么 runtime 问题？

面试官想考：你是否关注端到端超时，而不只是单个 HTTP 请求超时。

追问点：
- 总预算为什么是跨阶段共享的？
- MCP 加载、MCP 调用、天气查询、Agent invoke 如何使用 capped timeout？
- deadline 到期后应返回错误，还是继续后台跑？
- finally 里取消未完成 background task 的意义是什么？

### Q16. 为什么 `agent_orchestrator.generate_plan_async` 要并发预取交通、天气和酒店？

面试官想考：你是否理解 latency hiding 和证据上下文注入。

追问点：
- 预取结果如何被格式化成 `Verified evidence context`？
- Agent 生成前已经拿到证据，会带来什么稳定性提升？
- 后处理为什么仍然会 `_apply_live_transport` 和 `_apply_weather`？
- 并发任务失败时如何避免拖垮整次生成？

### Q17. 同步 Agent invoke 为什么还要放到线程里并加 timeout？

面试官想考：你是否知道阻塞调用在桌面 runtime 中的风险。

追问点：
- `ainvoke` 和 `invoke` 两条路径如何兼容？
- 阻塞 invoke 如果没有线程隔离，会影响什么？
- timeout 后如何把错误转换成用户可理解的失败？

## 五、降级策略

### Q18. 什么叫这个项目里的“诚实降级”？

面试官想考：你是否理解失败后仍然可信，比假装成功更重要。

追问点：
- 12306 不可用时，交通字段应该如何表达？
- 天气不可用时，`WeatherSection.mode` 应是什么？
- RAG 未准备好时，能不能临时读 Excel 并重建索引？
- 地图或酒店工具失败时，能不能编造具体酒店、评分或距离？

### Q19. 为什么实时交通和实时天气要由确定性后处理覆盖 Agent 输出？

面试官想考：你是否理解 LLM 适合综合叙事，代码适合硬事实兜底。

追问点：
- `_apply_live_transport` 覆盖了哪些字段？
- `_apply_weather` 为什么会清理过时提醒？
- 这种“双查一次”的成本和收益是什么？
- 如何优化重复查询而不牺牲可信度？

### Q20. 酒店推荐为什么既有 MCP 实时候选，又有理由重写逻辑？

面试官想考：你是否理解“真实候选”和“可读理由”是两个问题。

追问点：
- 没有 verified hotel 时为什么不能保留伪具体酒店？
- stock template reason 为什么要识别并重写？
- 酒店理由可以引用哪些证据？
- 为什么补写理由时仍然禁止编造距离、评分、设施？

### Q21. 当所有外部工具都不可用时，系统是否应该直接失败？

面试官想考：你是否能区分可降级失败和致命失败。

追问点：
- LLM 和 schema 正常时，是否还能生成非实时规划？
- 哪些字段必须显式标注未实时验证？
- 哪些错误才应该变成终止性的 `GENERATION_FAILED`？
- API key 认证失败为什么应分类为 `AUTHENTICATION_FAILED`？

## 六、失败处理

### Q22.`run_agent_with_repair` 的失败处理流程是什么？

面试官想考：你是否能讲清 first generation、validation、repair、final handling。

追问点：
- 第一次输出如何提取 `PlanReport`？
- 哪些错误会触发一次 repair？
- repair message 为什么明确要求只返回 JSON object？
- repair 后如果仍然 schema 无效，应如何抛错？
- repair 后如果只是实时证据不足，为什么可以降级清理后返回？

### Q23. 为什么 repair 只做一次？

面试官想考：你是否能说明成本、体验和可靠性的取舍。

追问点：
- 多次 repair 会带来哪些坏处？
- 一次 repair 主要覆盖哪类偶发错误？
- 如果一次 repair 后仍失败，应该让用户看到什么？

### Q24. `stdio_server` 如何把 Python 异常转换成协议错误？

面试官想考：你是否理解内部异常和跨进程协议错误的边界。

追问点：
- JSON parse 失败返回什么 code？
- 请求 schema 失败返回什么 code？
- 生成失败如何分类？
- traceback 为什么输出到 stderr 而不是 stdout？

### Q25. sidecar 超时或卡住时，Rust 层应该如何处理？

面试官想考：你是否关注子进程生命周期。

追问点：
- 420 秒端到端超时和 Python 内部 deadline 有什么关系？
- 超时后是否需要杀掉子进程？
- 如何避免 UI 永远等待？
- progress 事件对用户感知有什么帮助？

## 七、证据校验与输出校验

### Q26. `PlanReport` schema 校验解决了什么，解决不了什么？

面试官想考：你是否能区分格式正确和事实正确。

追问点：
- Pydantic 能校验字段、类型、枚举、日期和金额边界。
- Pydantic 不能证明车次、票价、酒店、景点是真的。
- 为什么还需要工具调用证据校验？

### Q27. 实时交通为什么要校验 12306 去程和返程都有成功证据？

面试官想考：你是否理解 `realtime_verified=true` 必须有来源。

追问点：
- 如何判断工具调用方向匹配用户请求？
- 为什么还要检查返回 payload 里真的包含该 train_no？
- 为什么票价也需要成功的 `12306_query-ticket-price` 证据？
- 如果证据不足，系统如何清理或降级 transport？

### Q28. 实时酒店为什么要校验搜索证据和详情证据？

面试官想考：你是否理解具体酒店名比泛化住宿建议风险更高。

追问点：
- 酒店名称、hotel_id、地址、价格、房型、取消政策如何互相印证？
- generic accommodation name 为什么要降级？
- 没有实时证据的 price/room/cancellation 字段为什么要清空？

### Q29. 景点为什么要通过 Baidu Places 证据过滤 realtime verified 项？

面试官想考：你是否理解“景点真实存在”也需要证据来源。

追问点：
- `_remove_unsupported_verified_attractions` 做了什么？
- 为什么不能让 Agent 自己标记景点实时验证？
- RAG 和 Baidu Places 在景点证据中各自适合做什么？

### Q30. `validate_required_evidence` 的设计思路是什么？为什么它不等同于最终事实校验？

面试官想考：你是否理解“尝试调用过工具”和“工具返回的事实支持输出”是两层概念。

追问点：
- required evidence group 包括哪些？
- 只看 attempted tools 有什么不足？
- 最终为什么还要有 live transport、hotel、attraction 的精细校验？

## 八、RAG 与知识边界

### Q31. 为什么 RAG 设计成离线建库、在线只检索？

面试官想考：你是否理解 runtime 可控性和数据准备边界。

追问点：
- 用户点击生成时为什么不能读 `travel_guide.xlsx` 并重建索引？
- RAG 是背景知识，还是实时事实来源？
- Milvus collection 未准备好时应如何降级？

### Q32. RAG、Baidu Places、12306、天气 API 的证据性质有什么不同？

面试官想考：你是否能按可信度和实时性区分证据。

追问点：
- 哪些是实时事实？
- 哪些是本地经验知识？
- 哪些只能辅助推荐理由，不能支撑 `realtime_verified=true`？

## 九、扩展与取舍

### Q33. 如果要支持多轮修改行程，你会怎么改当前 Agent 架构？

面试官想考：你是否能在现有边界上扩展，而不是推倒重来。

追问点：
- 是否需要新增 `revise_plan` 协议？
- 上一版 `PlanReport` 和用户修改要求如何传入？
- Agent checkpointer 和桌面历史记录是否应该合并？
- 修改时如何防止把未验证字段悄悄改成 verified？

### Q34. 如果要降低重复查询 12306 和酒店 MCP 的成本，你会怎么设计缓存？

面试官想考：你是否能在性能和事实新鲜度之间做取舍。

追问点：
- 缓存 key 应包含哪些字段？
- 票务和酒店价格缓存 TTL 应该多长？
- 缓存结果能否直接支撑 `realtime_verified=true`？
- 如何在报告里表达缓存的新鲜度？

### Q35. 如果面试官质疑“Agent 生成后又被后处理覆盖，这不是自相矛盾吗”，你怎么回答？

面试官想考：你是否能解释混合架构的合理性。

追问点：
- Agent 负责综合、取舍和叙事。
- 确定性代码负责硬事实和安全边界。
- 后处理是安全网，不是对 Agent 的否定。
- 成本是重复查询和复杂度，收益是可信度和可测试性。

## 十、快速连环追问

1. 为什么 `PlanReport` 是主契约，而 Markdown 只是导出形式？
2. 为什么 stdout 不能打印普通日志？
3. 为什么 MCP 加载失败时返回空工具列表，而不是直接崩溃？
4. 为什么 MCP 工具调用需要单次 timeout？
5. 为什么工具菜单越干净，Agent 越可靠？
6. 为什么 prompt 不能替代工具装配和证据校验？
7. 为什么 repair 是一次，而不是直到成功？
8. 为什么 RAG 不负责实时车票、天气和酒店价格？
9. 为什么 `realtime_verified` 不能由模型自由决定？
10. 为什么前端不直接展示内部字段名？
11. 为什么 sidecar 要有端到端 deadline？
12. 为什么失败后仍然要尽量返回诚实、可执行的规划？
13. 如果 LLM 成功但 12306 失败，报告应如何表达？
14. 如果 12306 成功但模型输出了不存在的车次，校验如何拦住？
15. 如果酒店 MCP 成功但推荐理由很模板化，系统如何改善？

## 十一、参考答案

### A1. 这个项目里的 Agent 不是普通聊天机器人

这是一个有明确输入、工具证据、结构化输出和桌面交付链路的旅行规划 Agent。用户输入先被建模为 `PlanRequest`，Agent 不能随意返回聊天文本，而是必须生成经过 Pydantic 校验的 `PlanReport`。Vue 负责交互和展示，Rust 负责本地配置、历史、导出和 sidecar 进程边界，Python 负责 Agent、工具调用、证据校验和降级。它的核心不是“能聊天”，而是“能调用工具生成可校验的旅行计划”。

### A2. 为什么采用 Agent-first

Agent-first 的价值在于让模型根据任务上下文选择和组合工具，适合旅行规划这种需要综合天气、交通、住宿、景点、预算和偏好的问题。纯固定流程更可控，但很容易变成僵硬的数据拼接器。项目没有完全放任 Agent，而是通过工具菜单裁剪、中间件限流、`PlanReport` schema、一次 repair、实时证据校验和确定性后处理兜住关键事实。因此这里的 Agent-first 是受约束的 Agent-first。

### A3. `create_travel_butler_agent` 注入的依赖

它注入了模型、本地工具、MCP 工具、系统提示词、中间件、checkpointer、结构化输出格式和 Agent 名称。模型由 `build_chat_model` 从本地配置构建；工具包括天气、地图、RAG、住宿和可选的 12306/酒店 MCP；中间件限制模型调用、工具调用和工具重试；`MemorySaver` 保存单次请求内状态；`response_format=PlanReport` 强制输出契约。这个函数本质上是 Agent 装配中心。

### A4. 为什么 user message 用字段清单

字段清单更接近 API payload，能减少模型漏读或误读。比如出发城市、目的城市、去返程日期、时间窗口、预算和偏好都逐行展开，模型更容易稳定读取，测试也更容易断言。自然语言段落会把结构化表单重新变成含混文本，反而增加歧义。这里体现的是把 prompt 当接口设计。

### A5. Agent 的工具来源

本地工具提供天气、地图、RAG、住宿和交通 fallback 等能力；MCP 工具提供 12306 实时票务和酒店实时搜索/详情能力。MCP 工具加载后会被超时代理包装，避免单个远程工具拖死整次生成。工具名还会做 sanitize 和 alias 映射，因为外部工具名未必完全符合模型或 LangChain 的挂载要求，校验证据时又需要映射回真实工具名。

### A6. 为什么拆确定性函数和 `@tool` 包装

确定性能力函数负责真实 HTTP 调用、解析、归一化、降级和 schema 映射，应该可以脱离 LLM 单测。`@tool` 包装只是把这些能力暴露给 Agent。这样同一能力既能由 Agent 调用，也能由 orchestrator 做确定性预取或后处理调用。工具是系统边界，不应该把 provider SDK 和失败细节直接暴露给模型。

### A7. MCP 可用时移除交通 fallback 的原因

如果 12306 MCP 和本地 `get_transport_context` 同时存在，模型可能选择更容易调用的 fallback，然后仍然写出看似实时的交通建议。提示词只能建议优先级，不能保证工具选择。项目在装配层直接裁剪工具菜单：MCP 可用时不注入本地交通 fallback，从源头减少错误路径。后续还会用 `requires_live_transport_evidence` 要求实时证据。

### A8. 工具挂载探针的价值

工具存在不等于能被 Agent 挂载。某些工具可能 schema 不兼容、名称不合法、参数定义不被当前模型/框架接受。`filter_mountable_tools` 用一个探针 Agent 验证单个工具是否可挂载，失败就过滤并通过 progress 报告。这样不会因为一个坏工具导致整个 Agent 创建失败。

### A9. 酒店 MCP payload 归一化

酒店 MCP 可能要求英文枚举或规范地点名，但模型容易给出中文 `placeType` 或“杭州东站”这类自然表达。代理层把“城市”“火车站”等中文别名映射为工具需要的枚举，把常见地点别名规范化。这个逻辑放在工具代理层最合适，因为它属于外部协议适配，不应靠 prompt 反复提醒，也不应污染前端。

### A10. 中间件分别防什么

`ToolCallLimitMiddleware(run_limit=22)` 防止 Agent 不断调用工具、成本失控或陷入循环；`ModelCallLimitMiddleware(run_limit=8)` 防止多轮推理过长；`ToolRetryMiddleware(max_retries=1)` 允许偶发工具失败重试一次，但不无限重试。桌面应用需要可预期的响应时间和成本，中间件就是运行时护栏。

### A11. 工具重试和 repair 的区别

工具重试发生在 Agent 调用某个工具失败时，处理的是外部工具的瞬时错误。`run_agent_with_repair` 的 repair 发生在最终输出阶段，处理的是 Agent 返回内容不能被解析为合法 `PlanReport`，或输出没有通过关键校验。前者修工具调用，后者修报告结构和证据问题。两者都限制次数，是为了避免无限循环和长时间等待。

### A12. 中间件不能完全解决可控性

中间件只能限制次数和重试策略，不能判断事实是否真实。真正的可控性来自多层防线：prompt 约束行为，工具菜单减少错误选择，schema 约束输出结构，证据校验验证工具调用与报告字段，后处理覆盖关键实时事实。像车次、票价、酒店价格这类事实，必须靠工具证据和确定性校验，不能交给 prompt。

### A13. 一次生成请求链路

用户在 Vue 表单提交后，前端调用 Tauri command。Rust 接收 `PlanRequest`，启动或调用 Python sidecar，通过 stdin 写入一行 JSONL 请求。Python `stdio_server` 解析 `ProtocolRequest`，调用 `agent_orchestrator.generate_plan`。生成过程中 Python 输出 progress/result/error JSONL 到 stdout，Rust 逐行解析并转发进度给前端。成功后 Vue 渲染 `PlanReport`，Rust 负责历史保存和 Markdown 导出。

### A14. 为什么用 JSONL over stdio

stdio 不需要开放 HTTP 端口，适合桌面 sidecar，分发和安全边界更简单。JSONL 让一个请求和多条事件都能按行传输，Rust 易于解析。stdout 必须只输出协议 JSON，否则日志或 traceback 会污染协议流，导致 Rust 解析失败。诊断信息应该全部走 stderr。

### A15. `GenerationDeadline` 的作用

它提供端到端请求时间预算，而不是只给单个工具设置 timeout。MCP 加载、MCP 调用、天气查询、Agent invoke 等阶段都会通过 `capped_timeout` 共享剩余时间，避免前面阶段耗尽时间后后面还继续跑。deadline 到期应转成明确失败，不应后台无界运行。finally 中取消未完成任务，是为了避免并发预取泄漏。

### A16. 为什么并发预取交通、天气和酒店

这些外部查询互相独立，并发执行可以降低总延迟。预取结果会被格式化成 `Verified evidence context` 注入给 Agent，让模型先看到确定性证据，再生成综合报告。生成后 `_apply_live_transport` 和 `_apply_weather` 仍会覆盖关键字段，是为了防止模型没用好证据或生成了不一致内容。失败的外部工具会降级，不应拖垮整次生成。

### A17. 同步 invoke 放线程并加 timeout 的原因

不同 Agent 或模型实现可能只提供同步 `invoke`，也可能提供异步 `ainvoke`。同步调用如果直接执行，会阻塞事件循环或工作线程。项目把同步 invoke 放进线程，并用 queue 等待结果和 timeout 控制，避免卡住整个 sidecar。超时会转成 `RuntimeError`，再由协议层返回失败事件。

### A18. 诚实降级

诚实降级是指工具失败时可以继续生成规划，但必须明确标注哪些信息未实时验证，不能编造实时事实。12306 不可用时只能给非实时交通建议，`realtime_verified=false`；天气不可用时返回 `unavailable` 或季节性建议；RAG 未准备好不能临时读 Excel 重建索引；地图或酒店失败时不能编造具体酒店评分、距离和价格。

### A19. 为什么后处理覆盖实时交通和天气

交通和天气是高风险实时事实，适合由确定性代码兜底。`_apply_live_transport` 只在拿到 verified live transport 时覆盖报告交通段，并清理“12306 不可用”等旧提醒；`_apply_weather` 用确定性天气查询结果覆盖天气段并清理过时提醒。代价是可能重复查询，收益是最终报告更可信、更可测试。

### A20. 酒店候选和理由重写

Hotel MCP now collects a wider verified candidate pool, up to 30 deduped hotels. The model does not author hotel facts directly. It selects up to 6 candidates by hotel_id/name and writes only reason text. Code assembles final AccommodationOption values from the verified candidate pool, preserving authoritative name, id, location, price, room, cancellation, and realtime_verified fields.

流程是：Hotel MCP 先收集最多 30 个已验证候选，确定性代码去重并排序；模型只按 `hotel_id`/名称选择最多 6 个候选并生成理由；确定性代码再从已验证候选池组装最终 `AccommodationOption`，最后随证据传入并汇总为 `PlanReport`。如果模型选择无效，代码使用候选池中的有效项降级；旧的 stock template reason 重写逻辑仍作为安全网。

### A21. 外部工具全不可用是否直接失败

不一定。只要 LLM 和基础配置可用，系统仍可生成诚实的非实时规划，但必须明确说明交通、天气、酒店或景点没有实时验证，不能给出伪实时票价、余票、天气和商户评分。真正的终止性失败包括模型认证失败、Agent 调用失败、无法生成合法 `PlanReport` 等。认证失败应分类为 `AUTHENTICATION_FAILED`。

### A22. `run_agent_with_repair` 流程

它先构造字段清单式 user message，用唯一 `thread_id` 调用 Agent。第一次输出后提取 `PlanReport`，再做实时交通、酒店、景点等证据校验和降级清理。如果解析或校验失败，会追加错误原因，要求 Agent 只返回合法 JSON object，并只 repair 一次。repair 后 schema 仍无效就抛错；如果只是实时证据不足，则清理 unsupported verified 内容后返回降级报告。

### A23. 为什么 repair 只做一次

一次 repair 能覆盖偶发格式错误、外层 wrapper、Markdown 包裹或字段缺失等常见问题。多次 repair 会增加成本、延迟和不确定性，还可能让用户长时间等待。超过一次仍失败，说明问题更可能是 prompt、schema、工具或模型配置层面的系统问题，应该返回明确错误，而不是在后台盲目循环。

### A24. `stdio_server` 如何转换异常

JSON 解析失败返回 `INVALID_JSON`；协议请求不符合 `ProtocolRequest` 返回 `INVALID_REQUEST`；生成过程异常会进入 `classify_generation_error`，认证类问题返回 `AUTHENTICATION_FAILED`，其他返回 `GENERATION_FAILED`。traceback 打到 stderr，stdout 只输出 `ErrorEvent` JSON，保证 Rust 协议解析稳定。

### A25. sidecar 超时处理

Python 内部有 `GenerationDeadline` 控制各阶段预算，Rust 侧也应有端到端超时保护。超时后不能让 UI 无限等待，应返回错误事件或命令失败，并清理或杀掉卡住的子进程。progress 事件可以让用户知道当前卡在哪个阶段，例如工具加载、天气查询、Agent 生成或 repair。

### A26. `PlanReport` schema 能解决什么

schema 能保证字段存在、类型正确、枚举合法、金额非负、日期和时间字段符合基本约束。它不能证明事实真实，例如某个车次是否存在、票价是否准确、酒店是否真的有房、景点是否来自百度。事实正确性还需要工具调用证据和后处理校验。

### A27. 实时交通证据校验

只要报告里出现 `realtime_verified=true` 的交通选项，就必须能在 Agent 输出消息里找到成功的 `12306_query-tickets` 调用，并且去程和返程方向、日期、城市匹配用户请求。具体 train_no 必须出现在 12306 返回 payload 中，票价还要有成功的 `12306_query-ticket-price` 证据。证据不足时，系统会移除或降级这些实时交通项。

### A28. 实时酒店证据校验

具体酒店推荐风险很高，必须由已验证候选池支撑。Hotel MCP 先提供最多 30 个去重候选，确定性代码排序后交给模型选择最多 6 个 `hotel_id`/名称和理由。校验会检查选择的 id/name 是否存在于候选池；最终酒店名、id、地址、价格、房型、取消政策和 `realtime_verified` 都由确定性代码从候选池复制，避免把模型生成内容包装成真实库存。

### A29. 景点证据过滤

对于标记为 realtime verified 的景点，项目会从成功的 `search_baidu_places` 结果里提取名称，只保留能被百度结果支持的项。RAG 可以提供旅行经验和文化背景，但不适合证明一个实时 POI 搜索结果。这样可以避免模型把听起来合理但未经工具确认的景点标成已验证。

### A30. `validate_required_evidence` 的定位

它检查 Agent 是否至少尝试过关键证据组，例如天气、交通、地图/景点、RAG。它解决的是“有没有尝试取证”的问题，不解决“取到的证据是否支持最终字段”的问题。因此它只是粗粒度门槛，最终还需要 live transport、hotel、attraction 等更精细的事实校验。

### A31. RAG 为什么离线建库

RAG 建库包括读 Excel、切块、embedding、写 Milvus，成本高且耗时，不应放在用户点击生成的 runtime 链路里。在线阶段只查询已准备好的 collection，保证响应可控。RAG 在这个项目里是本地旅行经验知识，不是实时事实来源；未准备好时应诚实降级，而不是临时重建。

### A32. 不同证据源的性质

12306 和天气 API 是实时事实源，可以支撑车次、余票、票价、天气等高时效字段。酒店 MCP 是实时或准实时的商户和房态来源，可以支撑具体酒店候选。Baidu Places 更适合证明 POI 存在和地点相关性。RAG 是本地经验知识，适合补充文化背景、住宿经验和游玩建议，但不能单独支撑 `realtime_verified=true`。

### A33. 多轮修改如何扩展

可以新增 `revise_plan` 协议，传入上一版 `PlanReport`、用户修改要求和必要的锁定字段。Agent checkpointer 可以用于一次修改会话内的上下文，但不应和桌面历史记录混在一起；历史仍保存最终产物。修改时必须重新校验实时字段，不能因为上一版或模型改写就把未验证内容变成 `realtime_verified=true`。

### A34. 如何设计缓存

缓存 key 应包含城市/车站、日期、时间窗口、人数或房型等影响结果的字段。票务和酒店价格 TTL 应较短，因为余票和价格变化快；天气可以稍长但仍需记录获取时间。缓存能否支撑 `realtime_verified=true` 取决于 TTL 和产品定义，最好在报告中表达“查询时间”或“缓存时间”，避免把旧数据伪装成刚查到的实时数据。

### A35. 后处理覆盖是否矛盾

不矛盾，这是务实的混合架构。Agent 负责综合证据、生成行程、做取舍和写用户能理解的理由；确定性代码负责硬事实、安全边界和最终一致性。后处理是安全网，不是否定 Agent。它的代价是复杂度和可能的重复查询，换来的是可信度、可测试性和失败后的可解释性。

## 十二、快速连环追问参考答案

1. `PlanReport` 可校验、可渲染、可导出；Markdown 只是展示形态。
2. stdout 是机器协议通道，日志会破坏 JSONL 解析。
3. MCP 是可选实时能力，失败时应诚实降级，而不是让整单崩溃。
4. 单个远程工具可能卡住，timeout 能保护端到端生成预算。
5. 工具越少且越符合当前能力状态，Agent 选错路径的概率越低。
6. prompt 只能约束意图，工具装配和证据校验才能约束事实。
7. 一次 repair 覆盖偶发格式问题，多次循环会拖慢且不可控。
8. RAG 是本地知识增强，不是实时票务、天气或价格来源。
9. `realtime_verified` 是证据状态，必须由工具结果和代码校验支撑。
10. 前端应给用户行动建议，不暴露内部实现字段。
11. deadline 防止某个阶段耗尽时间后整次请求无限等待。
12. 旅行规划允许非实时建议，但必须诚实标注限制。
13. 应返回非实时交通建议，并提示出行前重新查 12306。
14. 校验会检查 train_no 是否出现在成功的 12306 ticket payload 中。
15. 系统会用小模型或确定性规则基于真实证据重写酒店理由。
