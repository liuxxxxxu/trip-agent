# Travel Planner Agent 面试问答手册

> 视角：技术面试官  
> 目标：帮助你系统理解本仓库（Superpowers 工作流下的 Vibe Coding 项目）的架构、Agent 实现与工作流落地  
> 重点：Agent 实体设计、跨进程协议、工具证据链、降级策略、Superpowers 文档驱动开发  
> 风格：先抛问题 → 给出参考答案 → 补充「思考路径」，还原面试官真正想考察的判断力

---

## 0. 项目一句话画像

**Travel Planner Agent** 是一个本地桌面端旅行规划应用：

| 层 | 技术 | 职责 |
|---|---|---|
| 体验层 | Vue 3 + TypeScript | 表单、进度、决策优先报告卡片、设置、历史 |
| 桌面宿主 | Tauri + Rust | 配置/历史/导出、拉起 Python sidecar、stdin/stdout 协议转发 |
| 智能层 | Python + LangChain Agent | `travel_butler_agent`、工具调用、结构化 `PlanReport` |
| 外部能力 | 和风天气 / 百度地图 / 12306 MCP / Milvus RAG | 实时与本地知识证据 |

核心原则可以记成一句话：

> **Vue 管体验，Rust 管桌面与本地文件，Python 管智能与工具；三者通过唯一的结构化契约 `PlanReport` 对齐。**

---

## 1. 整体架构与分层

### Q1. 为什么选 Tauri + Vue + Rust + Python Sidecar，而不是纯 Web 或纯 Electron + 一个后端？

**参考答案：**

1. **本地优先与密钥安全**：旅行规划依赖 LLM、Embedding、和风、百度等密钥。密钥应落在操作系统应用配置目录的明文配置里，由 Rust 管理，UI 只看到脱敏值，绝不提交到仓库或聊天日志。
2. **进程隔离**：Agent 依赖重（LangChain、MCP client、Milvus、HTTP 客户端），放在 Python 子进程中，崩溃/超时不会直接拖垮 UI 主进程。Rust 负责 spawn、超时（约 420s）、进度事件转发。
3. **无开放端口**：Sidecar 不监听网络端口，只用 **JSONL over stdin/stdout**。stdout 仅协议事件，日志走 stderr，降低误暴露与解析歧义。
4. **职责清晰**：Vue 不直接调工具 API；Python 不写本地历史文件；Rust 不做业务规划。边界清晰便于测试与迭代。

**思考路径：**

面试官想听的不是技术名词堆砌，而是 **「为什么这样切边界」**：

- 若全放 Python 服务：需要端口、生命周期、跨平台安装更重。
- 若全放前端：密钥与工具调用不安全，也无法用 LangChain/MCP 生态。
- Sidecar 模式 = **把 AI 当成本地可替换引擎**，桌面壳稳定，智能层可独立演进。

---

### Q2. 请画出一次「生成行程」的端到端数据流。

**参考答案（主干）：**

```text
用户提交 PlannerForm (Vue)
  → Tauri command: generate_plan(PlanRequest)
  → Rust plan_command: spawn_blocking
  → sidecar_manager: python -m travel_planner_agent
  → stdin 写入一行 JSON: {id, type:"generate_plan", payload: PlanRequest}
  → stdio_server 校验 ProtocolRequest / PlanRequest
  → agent_orchestrator.generate_plan()
       ├─ create_travel_butler_agent(config)
       ├─ run_agent_with_repair(agent, request)  // Agent 工具调用 + 结构化输出
       ├─ fetch_live_transport_options()        // 确定性覆盖实时交通（若成功）
       └─ fetch_weather_section()               // 确定性覆盖实时天气（若成功）
  → stdout 多行 progress + 一行 result/error
  → Rust 解析事件，emit "plan-progress"，返回 PlanReport
  → Vue 渲染 DecisionCards / Timeline 等
  → 成功后 Rust history_store 持久化
```

**思考路径：**

好的回答会区分 **「控制流」** 与 **「数据契约」**：

- 控制流：谁启动谁、谁超时、谁转发进度。
- 数据契约：`PlanRequest` 进、`PlanReport` 出；进度是旁路事件，不污染主结果结构。

---

### Q3. 三层之间的「唯一真相源」是什么？为什么强调它？

**参考答案：**

**`PlanReport`（Pydantic / Rust schema / TypeScript interface 对齐）** 是 Agent、Sidecar 协议、Rust、Vue 之间的唯一结构化契约。

- Agent 不产出面向用户的 Markdown 主结果。
- Vue 不依赖模型「写排版」，而是用专用组件读字段渲染。
- 历史与 Markdown 导出都消费同一份结构化 JSON，避免桌面 / 导出内容漂移。

这在 `decision-first-plan-report` 设计里被明确为：

> 前端专用渲染器 + `PlanReport` 不变 + 提示词只约束事实与短文本。

**思考路径：**

这是 **「结构化输出 vs 自然语言输出」** 的经典取舍：

| 方案 | 优点 | 风险 |
|---|---|---|
| 模型直接出 Markdown | 上手快 | 版式不稳定、难校验、难做卡片 UI |
| 模型出结构化 JSON | 可校验、可测试、多端复用 | 提示词与 schema 设计成本更高 |

本项目选择后者，并把展示职责从 Agent 挪到 Vue——这是 **Agent 架构成熟度** 的重要标志。

---

## 2. Agent 实体：从「工作流脚本」到「Agent-First」

### Q4. 初始设计与 Agent-First 设计的核心差异是什么？

**参考答案：**

早期设计（`2026-07-17-travel-planner-agent-design`）更像 **Orchestrator 驱动的固定工作流**：

- Orchestrator 按固定顺序调用天气/交通/地图/RAG；
- 工具只是能力封装；
- 模型主要负责「在已收集证据上写报告」。

Agent-First 设计（`2026-07-18-agent-first-travel-butler-design`）则把核心改成：

```python
travel_butler_agent = create_agent(
    model=...,
    tools=...,
    system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
    middleware=...,
    checkpointer=MemorySaver...,
    response_format=PlanReport,
    name="travel_butler_agent",
)
```

此时 **Agent 是一等公民**：它拥有角色提示词、工具集、中间件、内存状态与结构化输出契约。  
`agent_orchestrator` 降级为 **运行时适配器**，不再手写整份报告。

**思考路径：**

面试官会追问：固定工作流更可控，为什么还要 Agent？

- **优点**：工具选择更灵活；与 LangChain/MCP 生态对齐；提示词可演进工具策略。
- **风险**：模型可能跳过工具、选错工具、胡编实时数据。
- **本项目的对冲**：middleware 限流 + 提示词强制证据 +（后续）运行时证据校验 + 确定性后处理覆盖关键字段。

理解「Agent-First 不是放弃控制，而是 **把控制从硬编码顺序迁移到契约与校验层**」——这是高分答案。

---

### Q5. `create_travel_butler_agent` 注入了哪些依赖？各自解决什么问题？

**参考答案：**

| 依赖 | 实现要点 | 解决的问题 |
|---|---|---|
| `model` | `init_chat_model` + 本地 `ServiceConfig` | 可替换供应商，密钥不进代码 |
| `tools` | 本地 `@tool` + 可选 12306 MCP tools | 证据来源可插拔 |
| `system_prompt` | 旅行管家角色 + 工具与 12306 证据规则 | 行为契约 |
| `middleware` | ToolCallLimit(16) / ModelCallLimit(4) / ToolRetry(1) | 防 runaway、控成本、瞬时失败重试 |
| `checkpointer` | `MemorySaver().with_allowlist([PlanReport])` | 单次请求内状态，不跨会话 |
| `response_format` | `PlanReport` | 强制结构化输出 |
| `name` | `travel_butler_agent` | 追踪与日志归因 |

**思考路径：**

能逐项说清「注入点对应的工程风险」比背 API 更重要：

- 没有 tool limit → 可能死循环烧钱；
- 没有 structured format → 前端契约破碎；
- 没有 prompt 证据规则 → 模型用先验知识伪造实时票务；
- 没有 in-memory-only checkpointer → 过早引入持久记忆复杂度。

---

### Q6. 为什么第一版明确 Non-Goals：不做持久 checkpointer、多轮改稿、长期记忆？

**参考答案：**

因为产品形态是 **表单 one-shot 生成**，不是对话式旅行助手。  
持久线程、跨会话偏好、会话编辑会引入：

- 状态一致性与迁移；
- 隐私与本地存储策略；
- UI 交互复杂度（diff 编辑、冲突合并）。

设计文档明确：历史由 **Rust/Tauri** 存最终 `PlanReport`，不是存 Agent 原始 message 轨迹。  
这是刻意的 MVP 边界，而不是能力缺失。

**思考路径：**

优秀工程师会 **主动缩小 Agent 状态边界**：  
「能丢弃的状态就丢弃；只持久化用户真正需要回看的产物。」

---

## 3. 运行时适配器与修复（Repair）

### Q7. `agent_orchestrator` 现在还做什么？为什么还需要它？

**参考答案：**

当前 `generate_plan` 很薄，但关键：

1. `load_service_config()` 装载配置；
2. `create_travel_butler_agent(config)` 构建 Agent；
3. `run_agent_with_repair(...)` 执行 + 一次结构化修复；
4. **确定性后处理**：
   - `fetch_live_transport_options`：成功则覆盖 `report.transport`，并清理「非实时交通」类提醒；
   - `fetch_weather_section`：成功且非 unavailable 则覆盖 `report.weather`，并清理季节性/非实时天气提醒。

所以它是 **适配器 + 可信字段覆盖层**，不是业务报告拼装器。

**思考路径：**

这里体现一个重要架构模式：

> **Agent 负责综合与生成；确定性代码负责「绝不能撒谎」的关键字段。**

交通票务与天气正是高风险实时字段。让模型写文案可以，但实时结果最好由可测的确定性路径兜底/覆盖——尤其在发现 Agent 可能绕开 MCP 工具之后（见 handoff 文档）。

---

### Q8. `run_agent_with_repair` 的策略是什么？失败时如何对用户呈现？

**参考答案：**

1. 把 `PlanRequest` 转成简洁 user message（字段逐行展开）；
2. 生成独立 `thread_id`，`agent.invoke(...)`；
3. 从输出提取 `PlanReport`（兼容 `PlanReport` 实例 / `structured_response` / dict）；
4. 校验失败 → **仅一次 repair invoke**（附带上次错误信息）；
5. 仍失败 → `RuntimeError`，由 `stdio_server` 转为 `error` 事件（如 `GENERATION_FAILED` / `AUTHENTICATION_FAILED`）。

注意：设计文档与测试里还有 `validate_required_evidence` / `validate_live_transport_evidence`，但当前 `run_agent_with_repair` 主路径侧重 **schema 修复**；实时交通的硬保证更多落在工厂工具装配与 orchestrator 后处理上（见 Q12）。

**思考路径：**

面试官想听你是否理解 **「分层防御」**：

| 层 | 手段 |
|---|---|
| 提示词 | 要求先调工具、不得伪造实时 |
| 工具装配 | MCP 可用时移除本地交通 fallback |
| 中间件 | 调用次数上限 |
| 结构化输出 | Pydantic |
| 一次 repair | 容错但不无限重试 |
| 后处理覆盖 | 实时交通/天气确定性回写 |

任何单层都不可靠，组合才可靠。

---

### Q9. 为什么 user message 要用「字段清单」而不是自然语言段落？

**参考答案：**

`build_agent_user_message` 把每个字段写成：

```text
departure_city: Shanghai
outbound_departure_time_start: 08:00
...
```

好处：

- 降低模型漏读字段概率；
- 便于测试断言「时间窗是否传入」；
- 与 form 结构化输入同构，减少自然语言歧义；
- 符合 one-shot、不问问题的产品策略。

**思考路径：**

这是 **Prompt 作为接口** 的思维：把用户消息当作「序列化的 API payload」，而不是闲聊。

---

## 4. 工具系统与证据链

### Q10. 工具模块为什么要拆成「确定性能力函数 + 薄 `@tool` 包装」？

**参考答案：**

设计明确要求两层：

1. **能力函数**：HTTP、解析、降级映射、归一化到 schema；**不依赖 LangChain**，可单测；
2. **`@tool` 包装**：给 Agent 调用。

例如天气：`build_weather_section` 决定 `real_forecast | seasonal_guidance | unavailable`，工具只负责取数与委托。

好处：

- 单测不需要真实 LLM；
- 工具失败时返回规范化降级态，而不是抛给模型自由发挥；
- 同一能力既可被 Agent 调用，也可被 orchestrator 确定性调用。

**思考路径：**

「工具是能力边界，不是模型的玩具函数。」  
模型不应直接碰供应商 SDK；所有外部世界交互都经工具归一化。

---

### Q11. 当前 Agent 绑定了哪些工具？MCP 与本地工具如何共存？

**参考答案：**

本地工具集（`travel_butler_tools`）：

- `get_weather_context`
- `get_transport_context`（**仅当 12306 MCP 不可用时注入**）
- `search_baidu_places`
- `retrieve_travel_guide_context`（只查已建好的 Milvus，不读 xlsx、不重建索引）
- `rank_accommodation_candidates`

可选 MCP 工具（`MultiServerMCPClient`，Streamable HTTP，默认 `http://127.0.0.1:8000/mcp`）：

- `12306_query-tickets`
- `12306_query-ticket-price`
- （以及其他容器暴露的 12306 工具）

工厂逻辑：

```text
mcp_tools = load_12306_mcp_tools(url)  // 失败则 []
若存在 12306_query-tickets:
    不注入 get_transport_context
否则:
    注入本地交通 fallback
tools = 本地工具 + mcp_tools
```

**思考路径：**

这是 **「能力可用性决定工具菜单」**，而不是永远塞满所有工具让模型自己选。  
菜单越干净，错误路径越少。

---

### Q12. 请用「事故复盘」方式讲：12306 被本地 fallback 绕过的 bug 说明了什么？

**参考答案（基于 handoff）：**

**现象**：MCP 容器正常，但报告仍是「12306 实时查询暂不可用」类文案。  

**根因**：MCP 工具与 `get_transport_context` **同时在工具列表里**；提示词只能「建议」模型优先 12306，不能强制；模型调用了本地降级工具。证据校验若把两者都算作 transport 证据，会放行假实时路径。

**修复原则**：

1. **装配层硬约束**：MCP 成功加载则移除 fallback 工具；
2. **证据层硬约束**：实时模式下要求去返程都有成功的 `12306_query-tickets`（以及已核验车次的票价证据）；
3. **后处理确定性路径**：orchestrator 再拉一次 live transport 覆盖报告交通段；
4. **测试锁定**：「MCP 在 → 无 fallback」「MCP 不在 → 有 fallback 且非实时」。

**思考路径：**

这是 Agent 工程最经典的坑：

> **不要用 Prompt 解决本该用类型系统 / 工具装配 / 校验解决的问题。**

面试里能讲出这个 case，说明你理解 **Agent 可控性** 而不只是会调 `create_agent`。

---

### Q13. RAG 为什么要「离线建库、在线只检索」？

**参考答案：**

- 源数据：`ref_info/travel_guide.xlsx`
- 离线：`python -m travel_planner_agent.rag.index_travel_guide` 分块、embedding、写入 Milvus
- 在线：仅 embedding query + 检索；**禁止**读表、重建索引、把 indexing 暴露为 Agent 工具

原因：

1. 建库成本高、耗时长，不应绑在用户点击「生成」路径；
2. 避免每次生成污染向量库；
3. 干净克隆/打包场景下，未准备索引时诚实降级，而不是假装有指南出处。

**思考路径：**

RAG 在这里是 **补充知识**，不是实时事实源。实时票务/天气仍靠实时工具。  
「知识补充 vs 实时证据」分工清晰，报告才能诚实标注 provenance。

---

### Q14. 什么叫「诚实降级（honest downgrade）」？举本项目例子。

**参考答案：**

单工具失败 **不导致整单失败**；失败结果必须被 **显式标记**，不得伪造：

| 失败 | 降级行为 |
|---|---|
| 天气 API | `seasonal_guidance` 或 `unavailable`，附打包建议 |
| 12306 MCP | 非实时交通指引，`realtime_verified=false` |
| 百度地图 | 住宿/景点改为区域级或 RAG 辅助，不编酒店名评分 |
| RAG 未准备 | 无本地指南增强，继续其他规划 |
| 住宿候选不足 | 区域建议，不编造具体酒店 |

前端 `VerificationNotice` 统一提示「出行前再核验」，避免卡片里重复技术免责声明。

**思考路径：**

Agent 产品信任的核心不是「永远成功」，而是 **失败时仍然可信**。  
`realtime_verified` 字段是契约级的诚实信号。

---

## 5. 协议、配置与进程安全

### Q15. JSONL stdio 协议如何设计？为何 stdout 禁日志？

**参考答案：**

- 请求：一行 `{"id","type":"generate_plan","payload":PlanRequest}`
- 事件：多行 `progress`，终结于恰好一个 `result` 或 `error`（同 id）
- stdout：只允许协议 JSON
- stderr：traceback / 诊断

Rust 侧按行解析；若 stdout 混入日志，协议解析会脆弱甚至永久卡死。

**思考路径：**

这是 **机器可读通道与人类可读通道分离** 的 IPC 纪律。  
Sidecar 协议 = 内部 RPC，不是 printf 调试口。

---

### Q16. 配置加载优先级与密钥脱敏如何做？

**参考答案：**

Python `load_service_config` 合并来源（环境 / Tauri `config.json` / `.env`）：

- 密钥字段用 `_SecretValue`，`repr` 显示 `***`，`as_dict` 脱敏；
- 项目 `.env` 只放非敏感运行项（如 `EMBED_DIMENSION`）；
- 真实 API key 在 OS 级 Tauri app-config 目录；
- UI load/save 返回脱敏值；保存未改动的脱敏占位符时保留原密钥。

Rust 只把 **config path** 传给子进程环境变量，不把密钥打进日志或事件。

**思考路径：**

安全设计的面试要点：

1. 密钥存放位置  
2. 传输边界（谁能看到明文）  
3. 日志/错误是否泄漏  
4. Git 忽略规则  

本项目把这些写进 design + final review，说明 Superpowers 流程会把安全当验收项。

---

### Q17. 可移植 exe 与 dotenv 发现解决了什么工程问题？

**参考答案：**

开发态资源路径与 release 打包路径不同。Rust 会：

- 定位 `sidecar/travel_planner_agent` 包目录；
- 设置 `TRAVEL_PLANNER_RESOURCE_DIR`；
- 按优先级发现 `.env`：可执行文件同目录 → resource → 项目根。

保证「用户把 exe 和必要资源放在一起就能跑」，而不是依赖开发者机器上的绝对路径心智。

**思考路径：**

Agent demo 常死在「我本机可跑」。  
桌面 Agent 的一半工程量是 **分发与路径**，不是 prompt。

---

## 6. 前端：决策优先报告与契约边界

### Q18. 为什么报告 UI 要「决策优先卡片」而不是把 `PlanReport` 通用递归渲染？

**参考答案：**

通用 `formatValue()` 会把 `snake_case`、嵌套对象、技术字段直接甩给用户。  
决策优先设计按用户决策顺序组织：

1. `TripHero`：去哪、何时、预算、偏好  
2. `DecisionCards`：去程/返程/住宿关键决定  
3. `DailyTimeline`：每天上/下/晚  
4. `RecommendationList`：景点  
5. `BudgetSummary`：区间与合计  
6. `VerificationNotice`：统一核验一次

组件 **显式读字段**，测试断言「界面不出现字段名」。

**思考路径：**

这是前后端契约思维的前端侧：  
**Agent 输出的是数据，不是 UI。** 展示翻译权在前端。

---

### Q19. `realtime_verified` 在 UI 上如何处理才符合设计？

**参考答案：**

- 正文卡片 **不渲染** 该技术字段；
- 遍历交通/住宿/景点，只要有未实时核验项，底部 **只出现一次** `VerificationNotice`；
- 文案面向行动（再查 12306、天气、预约），不是堆免责声明。

**思考路径：**

状态字段服务系统；用户看到的是行动建议。  
把内部状态直接暴露 = 把实现细节泄漏给用户。

---

## 7. Superpowers 工作流如何在本仓库落地

### Q20. 本项目的 Superpowers / SDD 工作流长什么样？

**参考答案（从仓库痕迹还原）：**

```text
规格（specs/）
  → 实现计划（plans/，task 勾选、文件清单、测试命令）
  → 分 task 实现与报告（.superpowers/sdd/task-N-report.md）
  → 最终审查与修复报告（final-review-fix-report.md）
  → 问题交接（handoffs/，复现、根因、建议修复）
```

典型文档职责：

| 目录/文件 | 作用 |
|---|---|
| `docs/superpowers/specs/*-design.md` | 目标、Non-Goals、架构、验收标准 |
| `docs/superpowers/plans/*-plan.md` | Task 拆解、改哪些文件、红绿测步骤 |
| `.superpowers/sdd/*-report.md` | 执行留痕、验证结果 |
| `docs/superpowers/handoffs/*` | 线上/手工验证发现的缺陷交接 |

工作流关键词：**先写契约与边界，再写代码；每个 task 可独立验证；审查发现的问题有修复闭环。**

**思考路径：**

Vibe Coding 不是「边聊边糊」。  
Superpowers 把 vibe 收敛为：

1. **可审查的设计决策**（为什么 Agent-first、为什么不持久记忆）  
2. **可执行的计划**（文件级 task）  
3. **可复现的验证**（pytest / cargo / vitest / smoke）  
4. **可交接的故障叙事**（handoff）

面试时能讲清「文档如何驱动代码演进」，比会背目录名更有价值。

---

### Q21. 举一个「规格 → 计划 → 实现」的完整切片例子。

**参考答案：Live 12306 MCP 车票候选**

1. **Spec**（`2026-07-20-live-12306-mcp-ticket-candidates-design`）  
   - 目标：每方向最多 3 个实时候选；时间窗排序；票价二次查询；失败诚实降级。  
   - 架构：Agent 直接调 MCP 工具，不自研 12306 爬虫。  
2. **数据契约**  
   - `PlanRequest` 增加四个 `HH:MM` 时间窗字段；  
   - `TransportOption.outside_requested_time_window`。  
3. **实现**  
   - `agent_factory` 挂 MCP tools + 提示词强制去返程查票查价；  
   - middleware tool limit 提到 16；  
   - `live_transport` 做确定性排序与覆盖；  
   - 前端表单时间控件 + 报告分组展示。  
4. **Handoff 反馈**  
   - 手工验证发现 fallback 绕过 → 再改装配策略。  

这完整展示了 **设计—实现—真实验证—回修** 闭环。

**思考路径：**

单元测试全绿 ≠ 产品正确。  
Handoff 文档的存在说明团队承认：**Agent 行为必须在真实工具拓扑下验证。**

---

### Q22. 验收标准如何从设计文档落到测试？

**参考答案：**

| 层级 | 例子 |
|---|---|
| Python 单元 | schema 校验、工具归一化、agent factory 工具装配、repair 一次、stdio 协议 |
| Python 集成 | fake agent/model，不依赖真 LLM 密钥 |
| Rust | sidecar 超时杀进程、配置脱敏、history title、markdown 导出路径沙箱 |
| Vue | 表单时间窗校验、报告卡片不出现 snake_case、核验提示只出现一次 |
| Smoke | 一行 request → 多行 progress + result 的 JSONL |

根脚本 `npm run test` 串联 python/rust/frontend/build/smoke，对应 final review 的「clean-clone 可验证」要求。

**思考路径：**

测试金字塔与 Agent 系统的映射：

- 底层：确定性工具与 schema（高确定性）  
- 中层：adapter / protocol（契约）  
- 上层：UI 呈现与少量 e2e/smoke  
- 真 LLM/真 MCP：手工或受控集成，不作为默认 CI 硬依赖

---

## 8. 深入设计取舍（高频追问）

### Q23. 为什么不让 Agent 完全自治地决定一切工具调用顺序？

**参考答案：**

完全自治会导致：

- 覆盖率不稳定（漏天气/漏 RAG）；
- 测试不可重复；
- 实时字段易被先验知识污染。

本项目采取 **受约束自治**：

- 提示词要求至少尝试关键工具；
- 工具菜单按能力可用性裁剪；
- 关键实时字段可用确定性后处理覆盖；
- 中间件限制调用预算。

这是 **可控 Agent**，不是 **开放式自主代理**。

---

### Q24. `MemorySaver` 与桌面 History 有何不同？

**参考答案：**

| | Agent Checkpointer | History Store |
|---|---|---|
| 位置 | Python 进程内 | Rust 本地文件 |
| 内容 | 运行中 messages / 中间状态 | 最终 `PlanReport` |
| 生命周期 | 单次生成可丢弃 | 用户可回看/导出 |
| 目的 | 同线程 repair / 工具循环 | 产品功能 |

混为一谈会导致把调试轨迹当产品数据，或错误地期待「重启应用后 Agent 还记得上次对话」。

---

### Q25. 若让你演进到「多轮修改行程」，架构上会改哪里？

**参考答案（开放题参考）：**

1. **产品**：从 form one-shot 到 thread 对话或「报告上编辑」；  
2. **协议**：`generate_plan` 扩展为 `revise_plan`，带 `thread_id` + 上一版 `PlanReport`；  
3. **Checkpointer**：持久化（SQLite 等），仍与 History 产物分层；  
4. **UI**：diff 视图、字段级锁定（如锁定交通候选）；  
5. **校验**：修订不得悄悄把 `realtime_verified` 从 false 改 true，除非重新取证。  

同时保持 Non-Goal：不自动购票、不执行高风险写操作。

**思考路径：**

面试官考的是 **扩展点是否与现有边界兼容**，而不是空想一个新系统。

---

### Q26. 如何评价当前 orchestrator「Agent 生成后再覆盖 transport/weather」？是否自相矛盾？

**参考答案：**

不矛盾，是 **务实的混合架构**：

- Agent 仍负责整体行程综合（住宿、景点、日程、预算、文案）；  
- 对「可确定性获取且必须真实」的字段，后处理保证一致性；  
- 当 Agent 已正确取证时，覆盖结果应等价或更规范；  
- 当 Agent 失败或绕路时，覆盖是安全网。

代价是双重查询成本（Agent 可能查过 12306，后处理再查）。可用缓存或「仅在 report 未 verified 时覆盖」优化。

**思考路径：**

纯 Agent 派与纯工作流派之争里，生产系统常常落在中间：  
**LLM 做模糊综合，代码做硬事实。**

---

## 9. 模块地图（面试白板用）

```text
apps/desktop/
  src/                  Vue 体验
  src-tauri/src/
    plan_command.rs     命令入口
    sidecar_manager.rs  进程与协议
    config_manager.rs   本地配置
    history_store.rs    历史
    markdown_exporter.rs

sidecar/travel_planner_agent/
  stdio_server.py       JSONL 服务器
  agent_orchestrator.py 适配器 + 后处理
  agent_factory.py      create_agent 装配
  agent_runtime.py      invoke / repair / 证据校验工具
  schemas.py            PlanRequest / PlanReport / Events
  live_transport.py     12306 确定性候选
  tools/                weather maps trains accommodation
  rag/                  offline index + online retrieve
  config.py             配置与脱敏

docs/superpowers/
  specs/  plans/  handoffs/
.superpowers/sdd/       task 与 final review 报告
```

---

## 10. 模拟面试：15 分钟连环问（自测清单）

建议你闭卷自答，再对照上文：

1. 三层职责边界是什么？  
2. 为什么 stdout 只能打协议 JSON？  
3. `PlanReport` 为什么是唯一契约？  
4. Agent-First 相对固定编排改变了什么？  
5. middleware 三个 limit 各自防什么？  
6. MCP 可用时为什么要卸掉 `get_transport_context`？  
7. repair 只做一次的原因？  
8. RAG 在线路径禁止做什么？  
9. 决策优先 UI 与 Agent 输出如何分工？  
10. Superpowers 的 specs/plans/handoffs 分别解决什么协作问题？  
11. 如何在不调用真实 LLM 的情况下测 orchestrator？  
12. 若 Baidu 与 12306 同时挂了，用户应看到什么（而不是什么）？  

**自测通过标准：**  
每个问题能在 1–2 分钟内讲清「决策—机制—取舍—风险」，而不是只报文件名。

---

## 11. 关键代码锚点（带着问题去读源码）

| 你想理解… | 先读 |
|---|---|
| Agent 如何被创建 | `sidecar/travel_planner_agent/agent_factory.py` |
| 一次 invoke + repair | `agent_runtime.py` → `run_agent_with_repair` |
| 适配器后处理 | `agent_orchestrator.py` |
| 协议边界 | `stdio_server.py` + `shared/protocol/README.md` |
| 契约字段 | `schemas.py` + `apps/desktop/src/types.ts` |
| 12306 候选排序 | `live_transport.py` |
| Rust 如何跑 sidecar | `sidecar_manager.rs` + `plan_command.rs` |
| 设计演进 | `docs/superpowers/specs/` 按日期阅读 |
| 真实故障思维 | `docs/superpowers/handoffs/2026-07-20-12306-agent-fallback-bug.md` |

---

## 12. 总结：本项目最值得带走的架构观

1. **边界比模型更重要**：Vue / Rust / Python 各管一段，契约只有 `PlanReport`。  
2. **Agent 是实体，不是脚本注释**：`create_agent` 注入模型、工具、中间件、结构化输出。  
3. **可控性靠多层防御**：提示词 + 工具菜单 + 限流 + schema + repair + 确定性覆盖。  
4. **诚实降级是产品特性**：失败要可解释，不能靠幻觉填平。  
5. **Superpowers 把 vibe 变成可交付物**：spec → plan → task report → review → handoff。  
6. **实时事实与综合叙事分离**：MCP/API 给事实，Agent 给可执行的旅行叙事，UI 给决策体验。

---

*文档基于仓库当前实现与 `docs/superpowers` 设计文档整理，用于学习与面试准备。若代码演进，以源码与最新 spec 为准。*
