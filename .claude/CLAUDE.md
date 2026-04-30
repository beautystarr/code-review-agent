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

### 当前目标  v0.2
- v0.2 目标 : 实现 并行编排、多agents、api 与 前端 
- v0.2的产品数据流
    HTTP POST /review (diff 文本)
    → DiffParser
    → ParallelOrchestrator (asyncio.gather)
    → 5 Agents 并行
    → SSE 流式推送进度
    → Aggregator 汇总
    → 前端实时渲染

## 技术栈

- Python 3.11+
- uv 
- Pydantic 
- Anthropic SDK
- python-dotenv
- pytest
- 任务板中会有补充

## 当前版本边界

- v0.2 要做 
    1.5 个领域 Agent(Logic / Security / Performance / Style / Test)
    2.ParallelOrchestrator
    3.FastAPI + SSE
    4.React 前端
    7.有最小冒烟测试 

- v0.2 不做  
    数据库持久化
    用户认证
    Prompt Cache(v0.3 再做)
    不自动提交代码 
    不自动修改用户仓库 
    不处理生产数据 
    不读取真实密钥内容

## 架构原则 
- ./core/schemas.py 是唯一的数据契约来源 
- 所有Agent 必须继承 BaseAgent 
- Agent 输入统一为 list[CodeChange]
- Agent 输出统一为 ReviewResult
- Orchestrator 只负责编排，不修改Review数据 
- Reporter 只负责展示，不修改Review 数据 
- DiffParser 只负责解析， 不调用 LLM 
- 异步优先，Agent 使用 async def review（...）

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

## 测试命令 
- uv run pytest 
- uv run python -m core.main --diff tests/fixtures/sample.diff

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

