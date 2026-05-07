# Code Review Agent 

## 项目目标 

本项目是一个 多Agent 代码 Review 系统。 

### 历史实现之v0.1
- v0.1 目标 : 先验证最小闭环
- v0.1的产品数据流 
    输入 diff文件 (CLI: python -m core.main --diff <path/to/diff>) 
    -> DiffParser  （读取 diff 文件 ）
    -> CodeChange[]   （解析为结构化变更块）
    -> Orchestrator   （串行调用单个 Agent ，v0.1 只跑 Logic Agent）
    -> LogicAgent       （调用Anthropic API）
    -> ReviewResult    
    -> Markdown Report 
    -> stdout + 文件输出

- 当前阶段只实现一个Agent 

### 历史实现之v0.2
- v0.2 目标 : 实现 并行编排、多agents、api 与 前端 
- v0.2的产品数据流
    HTTP POST /review (diff 文本)
    → DiffParser
    → ParallelOrchestrator (asyncio.gather)
    → 5 Agents 并行
    → SSE 流式推送进度
    → Aggregator 汇总
    → 前端实时渲染

### 历史实现之v0.3
- v0.3 目标 : 验证工程深度
- v0.3 的产品数据流(增量,主流程不变)
    用户可输入 GitHub PR URL(后端自动拉取 .diff) + 主流程同 v0.2

### 当前目标 v0.4
- v0.4 目标 : 接入 RAG，提升 Review 上下文深度，增加调用链破坏性分析
- v0.4 的产品数据流
    diff + commit_message
    → CodeChange[]
    → ContextEnricher（Milvus Hybrid Search：BM25 + Dense，RRF 重排）
    → ReviewContext（changes + retrieved_chunks + commit_message）
    → ParallelOrchestrator → 6 Agents（含新增 ImpactAgent）
    → ReviewResult[] → Aggregator → Report

## 技术栈

- Python 3.11+
- uv
- Pydantic
- Anthropic SDK
- python-dotenv
- pytest
- httpx（GitHub API 调用）
- pymilvus>=2.5（Milvus Lite + BM25 + Hybrid Search）
- tree-sitter + 语言 grammar 包（多语言 AST 切块：Python / JS / TS / Go）
- 向量化模型 SDK（智谱 embedding-3 ）

## 当前版本边界

- v0.4 要做
    1. rag/ 模块（Indexer、Retriever、Embedder、CodeChunker）
    2. core/context/enricher.py（ContextEnricher）
    3. core/schemas.py 追加 CodeChunkContext、ReviewContext
    4. Agent Prompt 注入（ReviewContext 透传）
    5. ImpactAgent（调用链破坏性分析）
    6. API 新增 commit_message、repo_index_id、use_rag 字段
    7. POST /index 端点（异步建索引）
    8. 前端：commit message 输入框、RAG 开关、ImpactAgent 卡片

- v0.4 不做
    数据库持久化
    用户认证
    不自动提交代码
    不自动修改用户仓库
    不处理生产数据
    不读取真实密钥内容

## 架构原则

### 数据契约
- ./core/schemas.py 是唯一的数据契约来源
- 所有 Agent 必须继承 BaseAgent
- Agent 输入统一为 list[CodeChange]，可选接收 ReviewContext；输出统一为 ReviewResult
- 异步优先，Agent 使用 async def review(...)

### 模块职责
- DiffParser / GitHubParser 只负责解析，不调用 LLM
- GitHubParser 只负责 PR URL → diff 文本，不修改 diff 内容
- ContextEnricher 只负责 RAG 检索，不修改 diff 内容，不调用 LLM
- Indexer 只负责离线建索引，不影响主流程
- Retriever 只负责检索，不修改返回结果
- Agent 只负责单一领域分析，不调用其他 Agent
- Orchestrator 只负责编排，不修改 Review 数据，不处理 HTTP
- Aggregator 只负责汇总去重，不调用 LLM
- Reporter 只负责展示，不修改 Review 数据
- API 层只负责协议转换（HTTP/SSE），不包含业务逻辑
- Frontend 不直连 LLM API，只与本项目 API 通信


### 并发与失败处理
- ParallelOrchestrator 使用 asyncio.gather(return_exceptions=True)
- 单 Agent 失败不阻塞其他 Agent
- Agent 失败作为 Exception 透传,由 Aggregator 决定如何展示
- 多 Agent 共享 LLM 客户端时,用 asyncio.Semaphore 限制总并发,防止触发 API 限流


### Prompt 管理
- 所有 Agent 的 system prompt 集中在 docs/prompts.md 或 core/agents/prompts/ 下
- 禁止在 Agent 类中硬编码长 prompt
- Prompt 变更必须有版本号或 git commit 记录

### API 设计
- POST /review 立即返回 task_id,不阻塞
- GET /stream/{task_id} 通过 SSE 推送进度
- 任务状态存内存(v0.2 不持久化),进程重启即清空

### 前后端边界
- 前端只消费 SSE 事件,不解析业务逻辑
- 严重级别、排序规则等由后端 Aggregator 决定
- 前端只做展示和交互


## 禁止事项
- 禁止引入新依赖，除非先说明理由
- 禁止编造不存在的 SDK API
- 禁止删除测试来绕过失败
- 禁止吞掉异常
- 禁止在日志、报告、测试中输出 API Key、Token、密码
- 禁止让 LLM 返回结果绕过 Pydantic 校验
- 禁止在 Agent 内部直接调用其他 Agent
- 禁止在 Orchestrator 中处理 HTTP 细节
- 禁止前端直连 LLM API
- 禁止 ContextEnricher / Indexer / Retriever 调用 LLM
- 禁止 RAG 检索失败时阻塞主流程（必须有降级路径）

## 代码风格
- 文件名使用 snake_case
- 类名使用 PascalCase
- 函数和变量使用 snake_case
- 公共数据结构放在 ./core/schemas.py
- 不要做过度抽象
- 错误信息要能帮助定位问题
- 类型标注必须清楚
- 测试优先覆盖主流程

## 核心数据模型

核心数据模型定义在 ./core/schemas.py，不要在其他模块重复定义相似结构。

- `CodeChange` — diff 变更块
- `ReviewIssue` — 单条 Review 问题
- `ReviewResult` — 单个 Agent 的产出
- `CodeChunkContext` — RAG 检索到的代码片段（v0.4 新增）
- `ReviewContext` — 增强后的输入容器：changes + retrieved_chunks + commit_message（v0.4 新增）

## 测试命令

### 单元测试
- uv run pytest                              # 全部测试
- uv run pytest tests/test_parallel.py -v    # 并行编排测试
- uv run pytest tests/test_rag_indexer.py -v # RAG 索引测试（v0.4）
- uv run pytest tests/test_enricher.py -v    # ContextEnricher 测试（v0.4）

### RAG 索引（v0.4）
- uv run python -m rag.indexer --repo <path/to/repo>

### 后端服务
- uv run uvicorn api.main:app --reload --port 8000

### 前端开发
- cd frontend && npm install
- cd frontend && npm run dev                 # 默认 localhost:5173

### 端到端冒烟
1. 启动后端：uv run uvicorn api.main:app --port 8000
2. 启动前端：cd frontend && npm run dev
3. 浏览器打开 localhost:5173，粘贴 tests/fixtures/sample.diff，点击 Run Review
4. 验证：6 个 Agent 卡片实时更新（含 ImpactAgent）→ 报告输出

### API 直接验证
- curl -X POST localhost:8000/review -H "Content-Type: application/json" -d @tests/fixtures/request.json
- curl -N localhost:8000/stream/{task_id}

所有代码改动完成后，至少能通过冒烟测试

## Definition of Done
一个任务完成必须满足
- 代码能运行
- 数据结构通过 Pydantic 校验
- CLI 主流程可执行
- pytest 通过
- 无密钥泄露
- 无超出当前任务边界的改动
- 人类开发者能解释的关键改动
- 通过类型检查（mypy 或 pyright，不强制但鼓励）
- RAG 相关任务：use_rag=False 时行为与 v0.2 完全一致


## 遇到不确定时
- 禁止猜测 SDK API,优先查官方文档或先说"我不确定 X,需要确认"
- 禁止为了让代码跑通而注释掉测试或异常
- 修改超出当前任务边界的文件前,先停下来询问

## Git 提交规范
- 使用 Conventional Commits: feat / fix / chore / docs / test / refactor
- 一个任务对应一个或多个语义清晰的 commit
- commit message 用英文,简短描述做了什么

## Git权限
- 开发时 Agent(Claude Code 实例本身)允许 uv / pytest / git commit, 但禁止 git push / git reset --hard


## RAG 模块边界（v0.4 新增）
- rag/ 是独立模块，只被 core/context/enricher.py 调用
- Indexer 是离线工具，不在请求链路中运行
- Retriever 检索失败必须静默降级，不抛出异常到主流程
- Milvus 连接配置通过 .env 注入，不硬编码