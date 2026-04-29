# Task Board - v0.1

## 状态
🔴 TODO  🟡 DOING  ✅ DONE  ❌ BLOCKED

---

### TASK-001 [✅] 数据契约 + Agent 基类
- 负责:人工
- 产出:
  - core/schemas.py
  - core/agents/base_agent.py
  - core/agents/__init__.py
  - core/__init__.py
- 验收:可被后续任务 import

---

### TASK-002 [🔴] DiffParser
- 负责:实例 A | 分支:feat/diff-parser
- 依赖:TASK-001
- 产出:
  - core/parser/__init__.py
  - core/parser/diff_parser.py
  - tests/test_diff_parser.py
  - tests/fixtures/sample.diff
- 选型:unidiff (uv add unidiff)
- 接口:def parse_diff(diff_path: str) -> list[CodeChange]
- 边界:只解析 unified diff,不读 git,不调 LLM
- 验收:
  - uv run pytest tests/test_diff_parser.py 通过
  - 覆盖单文件、多文件、空 diff 三种场景

---

### TASK-003 [🔴] LogicAgent
- 负责:实例 B | 分支:feat/logic-agent
- 依赖:TASK-001
- 产出:
  - core/agents/logic_agent.py
  - tests/test_logic_agent.py
- 选型:
  - SDK:anthropic 官方
  - 模型:claude-haiku-4-5-20251001
  - 重试:tenacity 指数退避,最多 3 次 (uv add tenacity)
- 类属性:name="logic", focus="业务逻辑、空指针、边界条件、异常处理"
- 边界:不实现 Orchestrator,不真实调用 API(测试用 mock)
- 验收:
  - mock API 单测通过
  - 覆盖正常返回、API 失败重试、JSON 校验失败

---

### TASK-004 [🔴] Orchestrator + Reporter + Main
- 负责:人工
- 依赖:TASK-002, TASK-003
- 产出:
  - core/orchestrator/__init__.py
  - core/orchestrator/serial.py
  - core/reporter/__init__.py
  - core/reporter/markdown_builder.py
  - core/main.py
- 验收:CLI 可执行

---

### TASK-005 [🔴] 端到端冒烟测试
- 负责:人工
- 依赖:TASK-004
- 验收:
  - uv run python -m core.main --diff tests/fixtures/sample.diff
  - 输出可读 Markdown 报告
  - git tag v0.1.0