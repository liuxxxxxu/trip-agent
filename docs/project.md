# Travel Planner Agent 项目面试笔记

> 视角：技术面试官  
> 重点：系统架构设计、Agent 构建、请求链路、工具与证据链、可靠性与降级策略

## 项目介绍

Travel Planner Agent 是一个本地桌面旅行规划应用。用户在桌面端填写出发地、目的地、日期、预算、出行时间窗口和偏好后，系统会调用 Python sidecar 中的 LangChain Agent，结合天气、12306 实时车票、百度地图、住宿推荐和本地 RAG 旅行知识库，生成结构化的旅行规划报告，并在桌面端以决策卡片、每日行程、预算和核验提醒的形式展示，也支持历史记录和 Markdown 导出。

项目采用三层架构：

| 层级 | 技术 | 核心职责 |
|---|---|---|
| 桌面体验层 | Vue 3 + TypeScript | 表单输入、进度展示、报告渲染、历史记录入口、设置页 |
| 桌面宿主层 | Tauri + Rust | 本地配置、历史持久化、Markdown 导出、启动 Python sidecar、解析 JSONL 协议 |
| Agent 智能层 | Python + LangChain + Pydantic | 创建旅行管家 Agent、装配工具、调用模型、结构化输出 `PlanReport`、失败修复和诚实降级 |

项目的核心架构思想是：Vue 负责用户体验，Rust 负责本地系统能力和进程边界，Python 负责 Agent 与工具生态。三层之间用结构化契约对齐，最重要的契约是 `PlanRequest` 和 `PlanReport`。

## 整个请求链路流程图

```mermaid
flowchart TD
    A["用户在 PlannerForm 填写旅行需求"] --> B["Vue 调用 Tauri invoke(generate_plan)"]
    B --> C["Rust plan_command 接收 PlanRequest"]
    C --> D["sidecar_manager 启动 python -m travel_planner_agent"]
    D --> E["Rust 向 Python stdin 写入一行 JSON 请求"]
    E --> F["stdio_server 解析 ProtocolRequest 并校验 PlanRequest"]
    F --> G["agent_orchestrator.generate_plan"]
    G --> H["load_service_config 加载本地配置"]
    H --> I["create_travel_butler_agent 装配模型、工具、中间件和 PlanReport 输出格式"]
    I --> J["run_agent_with_repair 调用 Agent 生成结构化报告"]
    J --> K{"PlanReport 校验是否通过"}
    K -- "否" --> L["追加错误信息后只 repair 一次"]
    L --> K
    K -- "是" --> M["确定性后处理：实时交通和天气可用时覆盖关键字段"]
    M --> N["Python stdout 输出 progress/result/error JSONL 事件"]
    N --> O["Rust 逐行解析事件，转发 plan-progress 并返回 PlanReport"]
    O --> P["Vue 渲染 TripHero、DecisionCards、DailyTimeline、BudgetSummary 等组件"]
    P --> Q["成功后可保存历史并导出 Markdown"]
```

**Q0:请求链路：**前端填写数据，构建Plan Request请求，通过invoke JSON RPC的方式调用后端Rust接口，后端Rust主进程会采用sidecar模式，通过stdin/out IPC方式调用Python Agent生成报告，然后转换成Plan Response，序列化返回给前端页面，前端页面进行渲染展示。

## 面试问答

### Q1. 你如何用一句话介绍这个项目？

**参考回答：**  
这是一个本地优先的桌面旅行规划 Agent 应用。它用 Vue 提供交互体验，用 Tauri/Rust 管理本地配置、历史和跨进程通信，用 Python LangChain Agent 调用天气、地图、12306、住宿和 RAG 工具，最终生成可校验的结构化旅行计划。

面试官真正想听的是：这不是一个单纯的聊天机器人，而是一个有输入契约、工具证据、结构化输出和桌面端交付形态的 Agent 产品。

### Q2. 为什么选择 Tauri + Vue + Rust + Python sidecar，而不是纯 Web 或 Electron？

**参考回答：**  
这个项目需要同时解决桌面体验、本地安全、Python Agent 生态和工具调用能力。Vue 适合快速构建复杂表单和报告 UI；Tauri/Rust 适合做桌面宿主、本地文件、配置、历史、导出和进程管理；Python 适合承载 LangChain、MCP、Milvus、HTTP 工具和 Pydantic schema。

相比纯 Web，Tauri 更适合保存本地配置和启动 sidecar；相比 Electron，Tauri 体积更小，Rust 层也更适合做严格的进程和协议边界；相比把所有逻辑放到前端，Python sidecar 可以复用成熟 Agent 生态，并避免把密钥和工具调用直接暴露给 UI。

### Q3. 三层之间的边界怎么划分？

**参考回答：**  
Vue 不直接调用天气、地图、12306 或 LLM，它只提交 `PlanRequest` 并展示 `PlanReport`。Rust 不理解旅行规划业务，它负责 Tauri command、sidecar 生命周期、JSONL 协议、超时、配置、历史和导出。Python 不处理桌面 UI 和本地历史，它负责 Agent 构建、工具调用、结构化输出和运行时降级。

这个边界的好处是每层都可以独立测试和演进：前端测试报告展示，Rust 测试协议和文件能力，Python 测试 Agent 工厂、schema、工具和 orchestrator。

### Q4. 系统里最关键的数据契约是什么？

**参考回答：**  
最关键的是 `PlanRequest` 和 `PlanReport`。`PlanRequest` 定义用户输入，包括城市、日期、预算、偏好和去返程时间窗口；`PlanReport` 定义最终报告，包括 overview、transport、weather、accommodations、attractions、daily_itinerary、budget_estimate 和 practical_reminders。

这个项目没有让模型直接输出 Markdown，而是强制 Agent 输出 Pydantic 校验过的结构化 `PlanReport`。这样 Rust 可以安全解析，Vue 可以按字段渲染，历史和导出也可以复用同一份数据。

### Q5. 为什么不让 Agent 直接输出一篇 Markdown 报告？

**参考回答：**  
Markdown 对用户友好，但对系统不友好。模型直接输出 Markdown 时，字段不稳定，前端难以做卡片化渲染，也很难判断哪些交通和天气信息是真实核验过的。

结构化 `PlanReport` 的好处是可校验、可测试、可复用。Vue 可以把交通、住宿、预算、提醒分别渲染成专门组件；Markdown 导出也只是结构化数据的另一种展示形式，而不是系统主契约。

### Q6. 这个项目里的 Agent 是怎么构建的？

**参考回答：**  
Python 侧通过 `create_travel_butler_agent` 创建 `travel_butler_agent`。构建过程包括：

- 用 `init_chat_model` 根据本地配置创建聊天模型。
- 装配本地工具，例如天气、百度地图、住宿、RAG 和交通 fallback。
- 如果 12306 MCP 服务可用，就加载 MCP 工具，并移除本地交通 fallback。
- 注入系统提示词，要求 Agent 作为旅行规划师收集证据并返回 `PlanReport`。
- 注入中间件：工具调用上限、模型调用上限和工具重试。
- 使用 `MemorySaver` 作为单次请求内的检查点。
- 用 `response_format=PlanReport` 强制结构化输出。

这说明项目中的 Agent 不是一个裸 prompt，而是模型、工具、运行约束、记忆和输出契约的组合体。

### Q7. Agent-first 和传统固定编排有什么区别？

**参考回答：**  
固定编排是由代码按顺序调用天气、交通、地图、RAG，再把证据交给模型写报告。Agent-first 则把工具选择和信息综合交给 Agent，由 Agent 根据系统提示和工具菜单决定如何收集证据并生成报告。

但本项目不是完全放任 Agent。它用工具菜单裁剪、中间件限流、Pydantic schema、一次 repair 和确定性后处理来约束 Agent。也就是说，Agent 负责综合和生成，代码负责边界、契约和关键事实兜底。

### Q8. 为什么实时 12306 可用时要移除本地交通 fallback 工具？

**参考回答：**  
这是为了减少 Agent 选错工具的可能。如果 12306 MCP 工具已经可用，Agent 的交通信息就应该来自实时票务查询，而不是本地非实时 fallback。否则模型可能绕开实时工具，调用 fallback 后仍写出看似实时的交通建议。

这体现了一个重要原则：不要只靠 prompt 约束高风险事实。工具装配层应该直接减少错误路径，让 Agent 可选的工具菜单更干净。

### Q9. `run_agent_with_repair` 为什么只修复一次？

**参考回答：**  
`run_agent_with_repair` 先把 `PlanRequest` 转成字段清单式 user message，然后调用 Agent。若输出不能被解析为 `PlanReport`，就把校验错误追加到下一次消息里，只进行一次 repair。

只修复一次是工程取舍：它能处理偶发格式错误，但避免无限重试、成本失控和用户长时间等待。多次失败时应该返回明确错误，由 UI 或日志暴露问题，而不是让 Agent 在后台盲目循环。

### Q10. 为什么 user message 采用字段清单，而不是自然语言长段落？

**参考回答：**  
字段清单更接近 API payload，能降低模型漏读字段的概率。比如出发城市、目的城市、去程时间窗口、返程时间窗口、预算和偏好都逐行给出，便于测试，也便于模型稳定读取。

这体现了一个 Agent 工程原则：prompt 也应该像接口一样设计。用户输入已经是结构化表单，就不应该在传给模型时再变成含混的自然语言。

### Q11. 项目如何处理工具失败？

**参考回答：**  
项目采用诚实降级。工具失败不一定导致整个规划失败，但结果必须明确标注为非实时或不可用，不能伪装成真实数据。

例如 12306 MCP 不可用时，交通部分只能给非实时建议，`realtime_verified` 不能设为 true；天气 API 不可用时，可以返回季节性建议或 unavailable；RAG 索引未准备时，不能临时读取 Excel 并假装已经检索到知识库。用户看到的应是可执行的建议和必要的核验提醒，而不是被包装过的幻觉。

### Q12. 景点推荐和图片证据链是怎么设计的？

**参考回答：**
景点推荐不是由模型凭空编写，而是要求 Agent 调用 `search_baidu_places`。这个工具会查询百度 Places，归一化为 `Recommendation`，并且只有来自百度 POI 的景点才标记 `realtime_verified=true`。系统提示词要求 Agent 在工具返回至少 6 条时选择 6 个景点，并把工具结果里的 `image_url`、`image_source`、`image_credit`、`image_license`、`image_page_url` 原样带入最终 `PlanReport`。

图片不是静态补丁，也不是城市级兜底图。工具会先尝试百度官方 POI 图片，即 Places 请求带 `photo_show=true`；如果当前百度 AK 返回 `Permission Denied`，会记录日志并去掉 `photo_show` 重新查询普通 POI。百度 POI 里如果有 `detail_info.new_alias` 或 `alias`，会拆成额外搜索词，再用景点名称、城市和别名去查 Wikipedia pageimages 与 Wikimedia Commons。

这个链路的原则是“真实匹配优先，宁可为空也不贴错图”。因此系统会过滤明显不相关的 Wikipedia 页面或 Commons 命中，不再使用通用城市地标 fallback。某个景点实在找不到可信图片时，图片字段允许为空，同时日志会记录 `attraction image not found` 或具体失败原因，方便复盘到底是百度无图、AK 无权限，还是开放图片源没有匹配结果。

### Q13. RAG 为什么设计成离线建库、在线只检索？

**参考回答：**  
旅行指南源数据在 `ref_info/travel_guide.xlsx`，离线脚本负责切分、embedding 和写入 Milvus；运行时只查询已经准备好的 Milvus collection。

这样做有三个好处：第一，避免用户点击生成时等待建库；第二，避免每次运行污染或重建向量库；第三，sidecar 运行路径更可控。RAG 在这个项目里是背景知识增强，不是实时事实来源，实时事实仍然要靠 12306 和天气等工具。

### Q14. Rust 和 Python 之间为什么用 JSONL over stdin/stdout？

**参考回答：**  
JSONL over stdio 简单、稳定、无端口暴露。Rust 启动 Python 子进程后，向 stdin 写入一行 JSON 请求；Python 向 stdout 输出多行事件，每一行都是 JSON。progress 事件可以有多条，最终只能有一条 result 或 error。

这个协议要求 stdout 只能输出机器可读 JSON，日志、traceback 和诊断必须写 stderr。否则 Rust 逐行解析 stdout 时会被日志污染，导致协议解析失败。

### Q15. Rust sidecar manager 解决了哪些工程问题？

**参考回答：**  
它负责定位 sidecar 目录、配置环境变量、发现 `.env`、传入 Tauri config 路径、启动 Python、写入请求、读取 stdout/stderr、解析事件、转发进度、处理 result/error，并设置桌面端外层超时。当前 Rust 侧把 Python 生成预算设为 720 秒，并额外给 120 秒退出清理窗口，所以外层 `GENERATION_TIMEOUT` 是 840 秒；Python sidecar 内部还有独立的 `GenerationDeadline`，默认生成预算是 600 秒，用来约束天气、交通、住宿、Agent first_generation 等阶段。

这部分看起来不是 Agent 算法，但非常关键。桌面 Agent 产品经常不是死在 prompt 上，而是死在进程路径、环境变量、日志污染、超时和打包后的资源定位上。

### Q16. 配置和密钥如何设计更安全？

**参考回答：**  
真实 API key 应保存在操作系统 Tauri app-config 目录下的本地配置文件里。UI 读取和保存配置时只处理脱敏值；Python 配置对象的 repr 和字典输出也要避免泄露密钥。项目根目录 `.env` 应只保存非敏感运行配置，例如 embedding 维度或 MCP URL。

这个设计的重点是密钥不进入 Git、不进入 stdout 协议、不进入前端展示、不进入错误日志。

### Q17. 前端为什么采用专门报告组件，而不是通用 JSON 渲染？

**参考回答：**  
通用 JSON 渲染会把 `snake_case` 字段名、嵌套对象和技术状态直接暴露给用户，体验很差。项目用 `TripHero`、`DecisionCards`、`DailyTimeline`、`BudgetSummary`、`RecommendationList` 和 `VerificationNotice` 等组件，把结构化数据翻译成用户能做决策的界面。

这说明 `PlanReport` 是系统契约，不是 UI 文案。Agent 负责生成数据，前端负责表达数据。

### Q18. `VerificationNotice` 的价值是什么？

**参考回答：**  
它把核验提醒集中到一个位置，而不是让每张卡片都重复技术免责声明。比如交通、天气、住宿、景点里如果存在非实时核验信息，前端可以统一提醒用户出行前再次核验。

这个设计既诚实，又不破坏报告阅读体验。面向用户的是行动建议，而不是内部字段解释。

### Q19. 这个项目怎么测试？

**参考回答：**  
测试分层比较清楚：

- Python 测 schema、工具归一化、Agent factory、orchestrator、stdio 协议和 smoke request。
- Rust 测 sidecar 协议解析、超时杀进程、资源路径、配置和导出。
- Vue 测表单、报告组件和展示逻辑。
- 根目录 `npm run test` 串联 Python、Rust、前端、前端 build 和协议 smoke 测试。

Agent 系统不能只测最终 UI，也不能默认依赖真实 LLM。底层工具、schema 和协议要用确定性测试兜住，真实 LLM/MCP 更适合作为手工或受控集成验证。景点图片链路也有专门测试覆盖：百度 `photo_show` 权限失败后的重试、百度别名传入 Wikimedia、Wikipedia 页面图命中、错误页面拒绝、Commons 兜底以及找不到真实图片时保持字段为空。

### Q20. 如果 12306、天气、地图都不可用，系统应该失败吗？

**参考回答：**  
不一定。只要 LLM 和基础配置可用，系统仍可以生成一份诚实降级的行程建议。但报告必须明确哪些数据没有实时核验，不能输出具体余票、票价、天气或商户评分等伪实时信息。

如果核心模型认证失败，或 Agent 无法生成合法 `PlanReport`，才应该返回 `AUTHENTICATION_FAILED` 或 `GENERATION_FAILED` 这样的终止错误。

### Q21. 如果让你继续演进这个项目，你会怎么做？

**参考回答：**  
我会优先做三类演进：

1. 加强可观测性：把 `first_generation` 脱敏 prompt、工具调用、百度图片权限、Wikimedia 命中和 miss 都沉淀到可检索日志，方便定位是模型、工具、配置还是外部 API 卡住。
2. 优化实时工具结果复用：Agent 已经调用过 12306 时，orchestrator 后处理可以复用证据，避免重复查询。
3. 支持多轮修订：增加 `revise_plan` 协议，传入上一版 `PlanReport` 和用户修改要求，同时保持历史报告与 Agent checkpointer 分层。

这个回答要注意边界：不是一上来就做长期记忆和全自动预订。旅行规划涉及高风险真实世界信息，扩展时仍要坚持结构化输出、证据校验和用户确认。

## 面试官追问清单

1. 你为什么认为 `PlanReport` 比 Markdown 更适合作为系统主契约？
2. 如果 stdout 混入 Python 日志，Rust 侧会发生什么？
3. MCP 可用时为什么要裁剪工具菜单？
4. 一次 repair 和多次 retry 的取舍是什么？
5. `MemorySaver` 和桌面历史记录有什么区别？
6. RAG 为什么不能在用户请求链路里自动重建？
7. 如何判断一条交通建议是否可以标记 `realtime_verified=true`？
8. 前端为什么不直接展示 `realtime_verified` 字段名？
9. 如果 sidecar 超时，Rust 应该怎么处理子进程？
10. 这个项目里哪些问题应该靠 prompt 解决，哪些必须靠代码约束？

## 总结

这个项目的亮点不是单纯调用大模型，而是把 Agent 放进一个可交付的桌面系统里：前端负责决策体验，Rust 负责本地和进程边界，Python 负责 Agent 和工具生态，三层用 `PlanRequest` 与 `PlanReport` 对齐。Agent 的可控性来自多层防线：工具菜单裁剪、调用上限、结构化输出、一次 repair、实时证据校验思路和确定性后处理。面试时围绕这些边界、取舍和失败策略展开，会比单纯介绍技术栈更有说服力。
