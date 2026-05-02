# Task Board - v0.2

## 状态
🔴 TODO  🟡 DOING  ✅ DONE

---

### TASK-101 [🔴] 4 个新 Agent + Aggregator
- 负责:实例 A | 分支:feat/v02-agents
- 依赖:v0.1 的 LogicAgent
- 产出:
  - core/agents/security_agent.py
  - core/agents/performance_agent.py
  - core/agents/style_agent.py
  - core/agents/test_agent.py
  - core/agents/aggregator.py
  - tests/test_security_agent.py
  - tests/test_performance_agent.py
  - tests/test_style_agent.py
  - tests/test_test_agent.py
  - tests/test_aggregator.py
- 设计要求:
  - 每个 Agent 复用 LogicAgent 的结构,只改 system prompt
  - prompts 集中放在 docs/prompts.md(可被 Agent 读取)
  - Aggregator 输入 list[ReviewResult],输出去重排序后的 list[ReviewIssue]
- 边界:不实现 Orchestrator
- 验收:5 个 Agent 各自单测通过

---

### TASK-102 [🔴] ParallelOrchestrator
- 负责:我信任的仆人
- 分支:main
- 依赖:TASK-101
- 产出:
  - core/orchestrator/parallel.py
  - tests/test_parallel.py
- 技术要求:
  - asyncio.gather 并发调度
  - 单 Agent 失败不阻塞其他 Agent(return_exceptions=True)
  - 提供 callback 接口,完成一个 Agent 推送一次进度
- 验收:
  - 用 LogicAgent + LogicAgent + LogicAgent(模拟 3 个)做并行测试
  - 单测覆盖:全部成功、部分失败、全部失败


---

### TASK-103 [🔴] FastAPI 后端 + SSE
- 负责:实例 B | 分支:feat/v02-api
- 依赖:TASK-102
- 产出:
  - api/main.py
  - api/routes/review.py
  - api/routes/stream.py
  - api/models.py
  - tests/test_api.py
- 接口设计:
  POST /review
    body: { "diff": "...", "agents": ["logic", "security", ...] }
    response: { "task_id": "uuid" }
  GET /stream/{task_id}
    SSE: event: progress / data: { agent_name, status, issues_count }
    SSE: event: complete / data: { full_report }
- 技术选型:
  - sse-starlette
  - 内存任务存储(dict + asyncio.Queue),不持久化
- 验收:
  - 用 curl 验证 SSE 流式输出
  - 用 pytest + httpx 测接口

---

### TASK-104 [🔴] React 前端
- 负责:实例 C | 分支:feat/v02-frontend
- 依赖:TASK-104
- 产出:
  - frontend/package.json
  - frontend/src/App.tsx
  - frontend/src/components/CodeInput.tsx
  - frontend/src/components/AgentBoard.tsx
  - frontend/src/components/ReportView.tsx
  - frontend/src/lib/api.ts
- 技术选型:
  - Vite + React 18 + TypeScript
  - Tailwind CSS
  - shadcn/ui(组件库)
  - EventSource API(SSE 客户端)
- 功能要求:
  - 左侧:diff 文本输入 + 提交按钮
  - 右侧:5 个 Agent 卡片,实时显示进度(等待/运行中/完成)
  - 下方:汇总报告,按严重级别分组
- 验收:
  - npm run dev 启动,localhost 可访问
  - 端到端能跑通完整流程

---

### TASK-105 [🔴] 端到端联调 + 录屏
- 负责:人工
- 依赖:TASK-105
- 验收:
  - 真实 diff 输入,5 Agent 并行,前端实时展示
  - git tag v0.2.0
  - 录屏完成