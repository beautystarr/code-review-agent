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

### 当前目标  v0.3
- v0.3 目标 : 验证工程深度,产出可量化数据
- v0.3 的产品数据流(增量,主流程不变)
    用户可输入 GitHub PR URL(后端自动拉取 .diff)
         + 主流程同 v0.2
- v0.3增加跑Eval旁路 :批量样本 → benchmark/quality_eval 脚本独立运行

## 技术栈

- Python 3.11+
- uv 
- Pydantic 
- Anthropic SDK
- python-dotenv
- pytest
- httpx(GitHub API 调用)
- locust(压测)
- numpy(百分位数计算)
- 任务板中会有补充

## 当前版本边界

- v0.3 要做 
    1. GitHub PR URL 输入(github_parser)
    2. Benchmark 脚本(eval/benchmark.py)
    3. Locust 压测(eval/locustfile.py)
    4. Bug Recall 评估(eval/quality_eval.py + 30 个标注样本)
    5. 完整压测报告(docs/performance-report.md)

- v0.3 不做  
    数据库持久化
    用户认证
    不自动提交代码 
    不自动修改用户仓库 
    不处理生产数据 
    不读取真实密钥内容

## 架构原则(v0.2)

### 数据契约
- ./core/schemas.py 是唯一的数据契约来源
- 所有 Agent 必须继承 BaseAgent
- Agent 输入统一为 list[CodeChange],输出统一为 ReviewResult
- 异步优先,Agent 使用 async def review(...)

### 模块职责
- DiffParser / GitHubParser只负责解析,不调用 LLM
- GitHubParser 只负责 PR URL → diff 文本,不修改 diff 内容
- Agent 只负责单一领域分析,不调用其他 Agent
- Orchestrator 只负责编排,不修改 Review 数据,不处理 HTTP
- Aggregator 只负责汇总去重,不调用 LLM
- Reporter 只负责展示,不修改 Review 数据
- API 层只负责协议转换(HTTP/SSE),不包含业务逻辑
- Frontend 不直连 LLM API,只与本项目 API 通信
- Eval 模块只用于评估,不影响生产代码路径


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
- 禁止 删除测试来绕过失败
- 禁止吞掉异常
- 禁止在日志、报告、测试中输出API Key、Token、密码
- 禁止让 LLM 返回结果 绕过 Pydantic 校验 
- 禁止修改 v0.2 范围外的架构 
- 禁止在 Agent 内部直接调用其他 Agent
- 禁止在 Orchestrator 中处理 HTTP 细节
- 禁止前端直连 LLM API
- 禁止 eval 脚本污染业务代码路径(eval 是只读消费方)
- 禁止在 README 中夸大压测数据,所有数字必须有 eval/results/ 中的原始日志佐证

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

- 核心数据模型定义在 ./core/schemas.py
- 当前核心模型
    1.core.schemas.CodeChange
    2.core.schemas.ReviewIssue
    3.core.schemas.ReviewResult

不要在 ./core/agents 、 ./core/parser  还有 ./core/reporter 里重复定义相似结构

## 测试命令(v0.2)

### 单元测试
- uv run pytest                              # 全部测试
- uv run pytest tests/test_parallel.py -v    # 并行编排测试

### 后端服务
- uv run uvicorn api.main:app --reload --port 8000

### 前端开发
- cd frontend && npm install
- cd frontend && npm run dev                 # 默认 localhost:5173

### 端到端冒烟
1. 启动后端:uv run uvicorn api.main:app --port 8000
2. 启动前端:cd frontend && npm run dev
3. 浏览器打开 localhost:5173,粘贴 tests/fixtures/sample.diff,点击 Run Review
4. 验证:5 个 Agent 卡片实时更新 → 报告输出

### API 直接验证(不依赖前端)
- curl -X POST localhost:8000/review -H "Content-Type: application/json" -d @tests/fixtures/request.json
- curl -N localhost:8000/stream/{task_id}    # -N 禁用缓冲,看 SSE 流

所有代码改动完成后，至少能通过冒烟测试

## Definition of Done
一个任务完成必须满足 
- 代码能运行
- 数据结构 通过Pydantic 校验
- CLI 主流程可执行
- pytest 通过 
- 无密钥泄露
- 无v0.2范围外改动
- 人类开发者能解释的关键改动
- 通过类型检查(mypy 或 pyright,不强制但鼓励)
- eval 任务的产出必须包含原始数据(JSON / CSV)+ 解读说明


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


## Eval 模块边界
- eval/ 目录的所有脚本是独立运行单元
- eval 调用业务模块(orchestrator、parser),但业务模块不依赖 eval
- eval 产出的数据写入 eval/results/,不影响主流程
- eval 跑 benchmark 时使用便宜模型(haiku 等),节省成本
- eval/samples/ 中的 ground_truth.json 是评估的事实来源,不可修改


## 评估与压测(v0.3 新增)
- uv run python eval/benchmark.py          # 串行 vs 并行 benchmark
- uv run python eval/quality_eval.py       # Bug Recall 评估
- uv run locust -f eval/locustfile.py --host http://localhost:8000