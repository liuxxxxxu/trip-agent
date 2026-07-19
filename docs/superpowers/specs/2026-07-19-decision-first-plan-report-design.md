# 决策优先旅行报告展示设计

## 目标

将桌面端的旅行报告从技术字段的通用对象拼接，改为面向旅客的“看完就能出发”卡片式攻略。首要目标是桌面端的直观与美观；Markdown 和 PDF 导出在后续复用同一份结构化数据实现。

## 已确认的决策

- 采用前端专用渲染器，而非让模型产出 Markdown 作为主结果。
- 采用“决策优先卡片”布局，而非纵向文章或左侧导航工作台。
- `PlanReport` 继续是 Agent、sidecar、Rust、Vue 之间唯一的结构化契约。
- 不修改 sidecar 协议、Pydantic schema 或历史记录格式。

## 架构与职责

```mermaid
flowchart LR
  A["Agent 与工具调用"] --> B["PlanReport：Pydantic 校验"]
  B --> C["Vue 专属展示组件"]
  C --> D["决策优先卡片界面"]
  B --> E["后续 Markdown / PDF 模板"]
```

Agent 负责完整、准确、有依据的结构化数据。Vue 负责将字段转译成人类可读的标题、卡片和时间轴。导出层以后直接消费 `PlanReport`，不要求模型再次组织文案，避免桌面端、Markdown 与 PDF 内容漂移。

系统提示词不再要求 Markdown 标题、表格和视觉排版。它应要求：

- 返回完整且可校验的 `PlanReport`；
- `reason`、`preference_fit`、`note` 等文本自然、简洁、友好；
- 如实设置 `realtime_verified`，不得将建议或参考数据描述为实时数据；
- 不在结构化字段外输出自由格式正文。

## 界面组成

页面按用户决策顺序组织：

1. `TripHero`：目的地、日期、预算与偏好。
2. `DecisionCards`：去程、返程及住宿的关键决定。交通卡展示出发/到达、建议时间、耗时、参考票价和选择理由；内部的 `direction`、`train_no`、`realtime_verified` 等键名不得呈现。
3. `DailyTimeline`：按天展示上午、下午、晚上与“今日贴士”。
4. `RecommendationList`：景点名称、推荐理由、位置提示。
5. `BudgetSummary`：消费区间、合计和建议。
6. `VerificationNotice`：统一的出行前核验说明。

`PlanReportView` 只组合以上组件。移除通用 `formatValue()` 对对象的遍历和字符串拼接；每个组件显式读取其对应模型字段。

## 核验状态与降级

页面先遍历报告中交通、住宿和景点的验证状态。只要任一项目 `realtime_verified` 为 `false`，底部就渲染一次 `VerificationNotice`，集中提示 12306、天气、景区预约和路况的核验动作。正文卡片不展示技术状态，也不重复免责声明。

缺少数据时，组件显示面向用户的降级内容。例如没有可用车次时显示“暂未获得可用车次，建议在 12306 查询”，不能显示 `null`、空白卡片或原始键名。

## 验证策略

为报告组件添加或更新测试，覆盖：

- 完整报告能按卡片和时间轴呈现。
- 验证状态混合时，统一核验提示只出现一次。
- 可用推荐缺失时，出现自然的降级文案。
- 页面文本不包含 `snake_case` 字段名或 `key: value` 对象序列化结果。

后续新增 Markdown/PDF 导出时，针对同一份 fixture 比对导出内容是否包含与界面一致的交通、每日行程、预算和核验信息。

## 范围与非目标

本次只处理报告展示层和系统提示词的职责边界；不调整 Agent 工具调用策略、不更改 `PlanReport` 字段、不迁移历史文件，也不在本次实现 Markdown/PDF 导出功能。
