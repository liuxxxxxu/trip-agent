# 12306 实时查询被 Agent 降级工具绕过

## 现象

桌面端填写行程后，交通部分返回：

> 12306实时查询暂不可用，建议在12306官方APP按出行日期筛选G字头高铁……

而不是 MCP 容器返回的真实车次、余票和票价。

## 可复现条件

1. 本地 12306 MCP 容器正在 `http://127.0.0.1:8000/mcp` 运行。
2. release `.exe` 已具备 RAG 前置条件：同目录 `.env` 有
   `EMBED_DIMENSION=4096`，且旅行指南索引已构建。
3. 在桌面端提交任意带完整去返程时间范围的行程。

## 已确认的事实

- MCP 服务正常。直接加载工具可得到：`12306_query-tickets`、
  `12306_query-ticket-price` 等。
- release sidecar 中已包含 `MultiServerMCPClient` 和 12306 提示词。
- 返回文案与 `get_transport_context` / `build_unavailable_transport` 的
  本地降级输出一致，表明 Agent 选择了该工具，而非成功调用实时 MCP。
- 现有运行时证据校验曾将 `get_transport_context` 和
  `12306_query-tickets` 都接受为交通证据，因此本地降级工具可让报告通过。

## 根因

实时 MCP 工具可用时，`create_travel_butler_agent` 仍把
`get_transport_context` 注入 Agent 工具列表。提示词只能建议模型优先调用
12306，不能强制工具选择；模型可直接调用本地降级工具并生成非实时交通结果。

## 建议修复

将降级策略移到工具装配层，而不是依赖模型遵守提示词：

1. `load_12306_mcp_tools()` 成功返回 `12306_query-tickets` 时，不向 Agent
   注入 `get_transport_context`。
2. 仅当 MCP 工具加载/连接失败时，才注入 `get_transport_context`。
3. 运行时验证在实时 MCP 可用的 Agent 上必须要求去程和返程各一次成功的
   `12306_query-tickets` 调用；不能让本地 fallback 满足实时证据。
4. 添加测试：MCP 工具成功加载时，Agent 的工具集不含
   `get_transport_context`；加载失败时，该 fallback 存在且报告保持
   `realtime_verified=false`。
5. 重新构建 release `.exe`，用本地容器和完整时段输入验证报告含真实车次、
   余票、票价；并确认不再出现该降级文案。

## 相关文件

- `sidecar/travel_planner_agent/agent_factory.py`
- `sidecar/travel_planner_agent/agent_runtime.py`
- `sidecar/travel_planner_agent/tools/__init__.py`
- `sidecar/travel_planner_agent/tools/trains.py`
- `sidecar/tests/test_agent_factory.py`
- `sidecar/tests/test_agent_runtime.py`

## 当前分支状态

功能实现位于隔离分支 `codex/live-12306-mcp-ticket-candidates`。该问题在
release `.exe` 的实际手工验证中发现；不要仅依赖 MCP 工具加载单元测试或
提示词断言作为修复完成的依据。
