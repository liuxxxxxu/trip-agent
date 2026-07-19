# 决策优先旅行报告 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将桌面端旅行报告渲染为决策优先的攻略卡片，完全杜绝原始对象和技术字段名出现在用户界面中。

**Architecture:** `PlanReport` 保持 Agent 到桌面端的唯一契约。Vue 展示层以小型、显式字段读取的组件组合报告；每个组件只接收自己需要的结构化类型。系统提示词只约束结构化数据的事实质量和面向用户的短文本，不再要求模型生成 Markdown 版式。

**Tech Stack:** Vue 3、TypeScript、Vitest、Vue Test Utils、Python、pytest、LangChain、Pydantic。

## Global Constraints

- 不修改 `PlanReport`、sidecar JSON 协议、Rust schema 或历史记录格式。
- 不实现 Markdown 或 PDF 导出；现有导出行为不在本计划范围内。
- 用户界面不得渲染 `snake_case` 字段名、`key: value` 对象拼接结果、`null` 或 `realtime_verified`。
- 任一交通、住宿或景点未实时验证时，只显示一次统一核验提示。
- 所有前端测试使用 `npm.cmd --workspace @travel-planner-agent/desktop run test -- <test-file>`；Python 测试使用 `D:\anaconda\envs\langchain1.2\python.exe -m pytest`。

---

## File Structure

- Modify: `sidecar/travel_planner_agent/agent_factory.py` — 将 Agent 提示词改为结构化输出职责。
- Modify: `sidecar/tests/test_agent_factory.py` — 锁定提示词不含 Markdown 排版要求且保留结构化输出约束。
- Create: `apps/desktop/src/components/report/reportPresentation.ts` — 纯展示辅助函数：交通方向标签、预算合计、是否需要统一核验提示。
- Create: `apps/desktop/src/components/report/TripHero.vue` — 行程总览头图。
- Create: `apps/desktop/src/components/report/DecisionCards.vue` — 去程、返程与住宿决策卡。
- Create: `apps/desktop/src/components/report/DailyTimeline.vue` — 每日三段式时间轴。
- Create: `apps/desktop/src/components/report/RecommendationList.vue` — 景点推荐列表。
- Create: `apps/desktop/src/components/report/BudgetSummary.vue` — 预算区间与合计。
- Create: `apps/desktop/src/components/report/VerificationNotice.vue` — 全局唯一的出行前核验提示。
- Modify: `apps/desktop/src/components/PlanReportView.vue` — 组合专属组件并删除通用对象格式化逻辑。
- Modify: `apps/desktop/src/components/PlanReportView.test.ts` — 覆盖完整、混合核验和降级报告场景。
- Modify: `apps/desktop/src/styles.css` — 添加报告组件的卡片、时间轴和窄屏样式，移除旧行式报告样式。

## Interfaces

`reportPresentation.ts` 导出下列稳定接口，其他报告组件仅依赖这些接口和 `src/types.ts` 中已有类型：

```ts
import type { BudgetItem, Recommendation, TransportOption } from "../../types";

export function transportLabel(direction: TransportOption["direction"]): "去程" | "返程";
export function totalBudgetRange(items: BudgetItem[]): { min: number; max: number } | null;
export function needsVerification(
  transport: TransportOption[],
  accommodations: Recommendation[],
  attractions: Recommendation[],
): boolean;
```

`PlanReportView` 接受现有接口：

```ts
defineProps<{ report: import("../types").PlanReport }>();
```

报告组件的 props 必须是已有模型的最小切片：

```ts
TripHero: { overview: Overview; weather: WeatherSection }
DecisionCards: { transport: TransportOption[]; accommodations: Recommendation[] }
DailyTimeline: { days: DayPlan[] }
RecommendationList: { attractions: Recommendation[] }
BudgetSummary: { items: BudgetItem[] }
VerificationNotice: { reminders: string[] }
```

### Task 1: 将 Agent 提示词收敛为结构化输出契约

**Files:**
- Modify: `sidecar/travel_planner_agent/agent_factory.py:15-87`
- Modify: `sidecar/tests/test_agent_factory.py:1-37`

**Consumes:** `PlanReport` 继续作为 `create_agent(..., response_format=PlanReport)` 的输出格式。

**Produces:** 仅约束结构化事实、短文本风格和实时状态准确性的 `TRAVEL_BUTLER_SYSTEM_PROMPT`。

- [ ] **Step 1: 写出失败的提示词契约测试**

在 `sidecar/tests/test_agent_factory.py` 添加测试：

```python
from travel_planner_agent.agent_factory import TRAVEL_BUTLER_SYSTEM_PROMPT


def test_system_prompt_prioritizes_structured_plan_report_over_markdown_layout():
    assert "完整且可校验的 PlanReport" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "如实设置 `realtime_verified`" in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "Markdown 语法" not in TRAVEL_BUTLER_SYSTEM_PROMPT
    assert "强制使用表格" not in TRAVEL_BUTLER_SYSTEM_PROMPT
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_factory.py::test_system_prompt_prioritizes_structured_plan_report_over_markdown_layout -q`

Expected: FAIL，因为现有提示词包含“Markdown 语法”和“强制使用表格”。

- [ ] **Step 3: 最小化替换系统提示词正文**

在 `agent_factory.py` 中用以下字符串替换整个 `TRAVEL_BUTLER_SYSTEM_PROMPT` 赋值；不要改变 `create_travel_butler_agent()`：

```python
TRAVEL_BUTLER_SYSTEM_PROMPT = """# 角色与任务
你是一位资深、务实且亲切的人文旅行规划师。请调用可用工具收集依据，并返回完整且可校验的 PlanReport。

# 输出契约
- 只返回符合 PlanReport schema 的结构化结果；不要输出 schema 之外的自由格式正文、Markdown 标题或表格。
- 填写所有必需字段。交通、住宿、景点、每日行程和预算应服务于用户的日期、预算和偏好。
- `reason`、`preference_fit`、`note`、`summary` 和 `packing_notes` 使用简洁、自然、像朋友提供实用建议的中文。
- 如实设置 `realtime_verified`。未能实时核验时，使用建议性措辞，绝不把参考信息伪装成实时数据。
- 不在文本字段中写入 JSON 键值对、技术字段名或重复免责声明；展示层会负责面向用户的版式和统一核验提示。

# 工具使用
在返回结果前，至少尝试天气、交通、地图或景点以及旅行指南检索；工具不可用时在对应字段提供诚实、可执行的降级建议。
"""
```

- [ ] **Step 4: 运行提示词与 Agent 工厂测试**

Run: `D:\anaconda\envs\langchain1.2\python.exe -m pytest sidecar/tests/test_agent_factory.py -q`

Expected: PASS，包含新增提示词契约测试和既有 Agent 组装测试。

- [ ] **Step 5: 提交**

```powershell
git add sidecar/travel_planner_agent/agent_factory.py sidecar/tests/test_agent_factory.py
git commit -m "refactor: focus agent prompt on structured reports"
```

### Task 2: 建立报告展示辅助函数及其测试

**Files:**
- Create: `apps/desktop/src/components/report/reportPresentation.ts`
- Modify: `apps/desktop/src/components/PlanReportView.test.ts:1-45`

**Consumes:** `BudgetItem`、`Recommendation` 和 `TransportOption`（来自 `apps/desktop/src/types.ts`）。

**Produces:** 给报告卡片使用的方向标签、预算合计和单一核验状态判断函数。

- [ ] **Step 1: 写出失败的辅助函数测试**

在 `PlanReportView.test.ts` 中导入三个函数，并添加：

```ts
import { needsVerification, totalBudgetRange, transportLabel } from "./report/reportPresentation";

test("derives human labels, totals, and one verification decision from report data", () => {
  expect(transportLabel("outbound")).toBe("去程");
  expect(transportLabel("return")).toBe("返程");
  expect(totalBudgetRange([{ category: "交通", min_amount: 73, max_amount: 117, note: "高铁" }]))
    .toEqual({ min: 73, max: 117 });
  expect(needsVerification(
    [{ direction: "outbound", train_no: "G1", departure_station: "上海虹桥", arrival_station: "杭州东", departure_time: "08:00", arrival_time: "09:00", duration: "1小时", seat_summary: "充足", price_summary: "73元", reason: "快捷", realtime_verified: false }],
    [],
    [],
  )).toBe(true);
});
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `npm.cmd --workspace @travel-planner-agent/desktop run test -- src/components/PlanReportView.test.ts`

Expected: FAIL，提示找不到 `./report/reportPresentation`。

- [ ] **Step 3: 实现纯展示辅助函数**

创建 `reportPresentation.ts`：

```ts
import type { BudgetItem, Recommendation, TransportOption } from "../../types";

export function transportLabel(direction: TransportOption["direction"]): "去程" | "返程" {
  return direction === "outbound" ? "去程" : "返程";
}

export function totalBudgetRange(items: BudgetItem[]): { min: number; max: number } | null {
  if (items.length === 0) return null;
  return items.reduce(
    (total, item) => ({ min: total.min + item.min_amount, max: total.max + item.max_amount }),
    { min: 0, max: 0 },
  );
}

export function needsVerification(
  transport: TransportOption[],
  accommodations: Recommendation[],
  attractions: Recommendation[],
): boolean {
  return [...transport, ...accommodations, ...attractions].some((item) => !item.realtime_verified);
}
```

- [ ] **Step 4: 运行组件测试并确认通过**

Run: `npm.cmd --workspace @travel-planner-agent/desktop run test -- src/components/PlanReportView.test.ts`

Expected: PASS。

- [ ] **Step 5: 提交**

```powershell
git add apps/desktop/src/components/report/reportPresentation.ts apps/desktop/src/components/PlanReportView.test.ts
git commit -m "feat: add report presentation helpers"
```

### Task 3: 以专属卡片和时间轴替换通用对象渲染

**Files:**
- Create: `apps/desktop/src/components/report/TripHero.vue`
- Create: `apps/desktop/src/components/report/DecisionCards.vue`
- Create: `apps/desktop/src/components/report/DailyTimeline.vue`
- Create: `apps/desktop/src/components/report/RecommendationList.vue`
- Create: `apps/desktop/src/components/report/BudgetSummary.vue`
- Create: `apps/desktop/src/components/report/VerificationNotice.vue`
- Modify: `apps/desktop/src/components/PlanReportView.vue:1-44`
- Modify: `apps/desktop/src/components/PlanReportView.test.ts:1-45`

**Consumes:** Task 2 的 `transportLabel`、`totalBudgetRange` 和 `needsVerification`；既有 `PlanReport` 子模型。

**Produces:** 没有通用对象序列化的 `PlanReportView`，并在报告中只出现一次核验提示。

- [ ] **Step 1: 为卡片、降级和单一核验提示写失败测试**

重构 `PlanReportView.test.ts` 的 fixture，使其包含去程、返程、一条住宿、一条景点、两天行程和两项预算；添加：

```ts
test("renders decision-first cards without technical field names", () => {
  const wrapper = mount(PlanReportView, { props: { report: completeReport } });
  expect(wrapper.get("[data-testid='transport-outbound']").text()).toContain("去程");
  expect(wrapper.text()).toContain("上海虹桥");
  expect(wrapper.text()).toContain("Day 1");
  expect(wrapper.text()).toContain("出行前请核验");
  expect(wrapper.text()).not.toContain("departure_station");
  expect(wrapper.text()).not.toContain("realtime_verified");
  expect(wrapper.text()).not.toMatch(/\bdirection:\s/);
  expect(wrapper.findAll("[data-testid='verification-notice']")).toHaveLength(1);
});

test("uses natural empty states when recommendations or itinerary are absent", () => {
  const wrapper = mount(PlanReportView, {
    props: { report: { ...completeReport, transport: [], accommodations: [], attractions: [], daily_itinerary: [], budget_estimate: [] } },
  });
  expect(wrapper.text()).toContain("暂未获得可用车次，建议在 12306 查询");
  expect(wrapper.text()).toContain("暂未获得住宿推荐");
  expect(wrapper.text()).toContain("暂未安排每日行程");
  expect(wrapper.text()).not.toContain("暂无信息");
});
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `npm.cmd --workspace @travel-planner-agent/desktop run test -- src/components/PlanReportView.test.ts`

Expected: FAIL，因为尚不存在测试选择器、专属卡片或降级文案。

- [ ] **Step 3: 创建展示组件并使用明确字段读取**

实现每个组件的 `script setup` props 与关键模板。交通卡必须保留以下实现形态，确保 `train_no` 仅在有值时作为“参考车次”呈现，且不展示键名：

```vue
<article v-for="item in transport" :key="`${item.direction}-${item.train_no}`" :data-testid="`transport-${item.direction}`" class="decision-card">
  <p class="card-kicker">{{ transportLabel(item.direction) }}</p>
  <h3>{{ item.departure_station }} → {{ item.arrival_station }}</h3>
  <p>{{ item.departure_time }} 出发 · {{ item.arrival_time }} 抵达</p>
  <dl>
    <div><dt>耗时</dt><dd>{{ item.duration }}</dd></div>
    <div><dt>参考票价</dt><dd>{{ item.price_summary }}</dd></div>
  </dl>
  <p v-if="item.train_no">参考车次：{{ item.train_no }}</p>
  <p class="card-reason">{{ item.reason }}</p>
</article>
```

`DailyTimeline.vue` 对每个 `DayPlan` 固定显示“上午、下午、晚上”；`notes` 用“今日贴士”列表显示。`RecommendationList.vue` 使用 `name`、`reason`、`location_note`。`BudgetSummary.vue` 显示每项 `min_amount`–`max_amount` 与 Task 2 的总计。所有空数组必须显示 Step 1 的精确中文降级文案。

`VerificationNotice.vue` 固定使用：

```vue
<aside data-testid="verification-notice" class="verification-notice">
  <h3>出行前请核验</h3>
  <p>请在出发前集中核验 12306 车票、天气、景区预约和实时路况。</p>
  <ul v-if="reminders.length"><li v-for="reminder in reminders" :key="reminder">{{ reminder }}</li></ul>
</aside>
```

将 `PlanReportView.vue` 改为只组合子组件：

```vue
<TripHero :overview="report.overview" :weather="report.weather" />
<DecisionCards :transport="report.transport" :accommodations="report.accommodations" />
<DailyTimeline :days="report.daily_itinerary" />
<RecommendationList :attractions="report.attractions" />
<BudgetSummary :items="report.budget_estimate" />
<VerificationNotice
  v-if="needsVerification(report.transport, report.accommodations, report.attractions)"
  :reminders="report.practical_reminders"
/>
```

删除 `reportSections`、`entries`、`formatValue` 和 `isUnverified`，以及它们的所有使用位置。

- [ ] **Step 4: 运行报告组件测试并确认通过**

Run: `npm.cmd --workspace @travel-planner-agent/desktop run test -- src/components/PlanReportView.test.ts`

Expected: PASS，所有三个展示场景通过。

- [ ] **Step 5: 提交**

```powershell
git add apps/desktop/src/components/PlanReportView.vue apps/desktop/src/components/PlanReportView.test.ts apps/desktop/src/components/report
git commit -m "feat: render decision-first travel report"
```

### Task 4: 应用卡片视觉层级并完成前端验证

**Files:**
- Modify: `apps/desktop/src/styles.css:29-30`
- Modify: `apps/desktop/src/components/PlanReportView.test.ts`

**Consumes:** Task 3 的 BEM 风格类名：`report-hero`、`decision-grid`、`decision-card`、`daily-timeline`、`timeline-entry`、`recommendation-list`、`budget-summary`、`verification-notice`。

**Produces:** 在现有桌面 960px 最小宽度下可读、可换行、具备明确行动层级的报告界面。

- [ ] **Step 1: 添加 DOM 结构的失败断言**

在完整报告测试中添加：

```ts
expect(wrapper.get(".report-hero").text()).toContain("杭州");
expect(wrapper.get(".decision-grid").findAll(".decision-card").length).toBeGreaterThanOrEqual(2);
expect(wrapper.get(".daily-timeline").findAll(".timeline-entry")).toHaveLength(2);
expect(wrapper.get(".budget-summary").text()).toContain("合计");
```

- [ ] **Step 2: 运行测试并确认失败**

Run: `npm.cmd --workspace @travel-planner-agent/desktop run test -- src/components/PlanReportView.test.ts`

Expected: FAIL，缺少约定的视觉结构类。

- [ ] **Step 3: 替换旧通用行样式并添加报告视觉样式**

在 `styles.css` 删除旧的 `.report-section`、`.report-rows`、`.report-row`、`.report-value` 样式，加入：

```css
.report-view { display: grid; gap: 18px; padding: 20px; }
.report-hero { border-radius: 12px; background: linear-gradient(135deg, #174e48, #23766d); color: #fff; padding: 22px; }
.report-hero p { margin-bottom: 0; color: #d8f0ec; }
.decision-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.decision-card, .recommendation-list, .budget-summary, .verification-notice { border: 1px solid #dce7e5; border-radius: 10px; background: #fbfdfc; padding: 14px; }
.decision-card h3, .card-kicker { color: #174e48; }.card-kicker { margin-bottom: 5px; font-size: 12px; font-weight: 700; }
.decision-card dl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 12px 0; }.decision-card dt { color: #687783; font-size: 12px; }.decision-card dd { margin: 2px 0 0; font-weight: 700; }
.daily-timeline { display: grid; gap: 12px; }.timeline-entry { border-left: 3px solid #75b7ad; padding: 4px 0 4px 14px; }.timeline-entry ul { margin-bottom: 0; padding-left: 18px; }
.verification-notice { border-color: #ead39a; background: #fffaf0; color: #6a4c0a; }
@media (max-width: 1050px) { .decision-grid { grid-template-columns: 1fr; } }
```

保持全局 `body { min-width: 960px; }` 不变；本任务只让报告面板在已有窄桌面断点下从双列决策卡变成单列。

- [ ] **Step 4: 运行前端单测和生产构建**

Run: `npm.cmd --workspace @travel-planner-agent/desktop run test`

Expected: PASS。

Run: `npm.cmd --workspace @travel-planner-agent/desktop run build`

Expected: PASS，`vue-tsc --noEmit` 与 Vite 均无错误。

- [ ] **Step 5: 运行全仓库回归**

Run: `npm.cmd run test`

Expected: PASS，Python、Rust、前端、前端构建和协议 smoke 测试全部通过。

- [ ] **Step 6: 提交**

```powershell
git add apps/desktop/src/styles.css apps/desktop/src/components/PlanReportView.test.ts
git commit -m "style: polish decision-first report cards"
```

## Plan Self-Review

- **Spec coverage:** Task 1 覆盖提示词职责；Task 2 提供核验和预算显示逻辑；Task 3 覆盖六个展示组件、无技术字段、统一核验与降级；Task 4 覆盖决策优先视觉层级和完整回归。Markdown/PDF 被明确排除，符合已确认范围。
- **Placeholder scan:** 已检查；没有待定标记、泛化的“处理错误”或未定义的实现步骤。
- **Type consistency:** 所有 props 和辅助函数均引用 `apps/desktop/src/types.ts` 已有的 `PlanReport` 子模型；不需要 schema 迁移。
