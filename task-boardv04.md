# Task Board - v0.4 (RAG-Enhanced Review)

## 目标
在 v0.2 并行多 Agent 基础上，接入 RAG 系统，为每次 Review 提供：
- diff 变更函数的调用者 / 被调用者上下文代码
- 相关接口与函数定义
- commit message 协同输入
- 新增 ImpactAgent，专门分析调用链是否因改动而被破坏

## 新数据流
```
diff + commit_message
       ↓
  CodeChange[]
       ↓
  ContextEnricher  ←── Milvus Hybrid Search (BM25 + Dense)
       ↓                      ↑
  ReviewContext          Indexer（离线预建索引，目标 repo）
  (changes + chunks
   + commit_msg)
       ↓
  ParallelOrchestrator
  ├── LogicAgent
  ├── SecurityAgent
  ├── PerformanceAgent
  ├── StyleAgent
  ├── TestAgent
  └── ImpactAgent (新)
       ↓
  ReviewResult[] → Aggregator → Report
```

## 技术选型
| 组件 | 选型 |
|---|---|
| 向量数据库 | Milvus Lite（开发）|
| 向量化模型 | 智谱 `embedding-3`  |
| 稀疏检索 | Milvus 2.5 内置 BM25 Function |
| 混合重排 | RRF（Reciprocal Rank Fusion，倒数排名融合）|
| 代码切块 | `tree-sitter`（函数/类级别切块，支持 Python / JS / TS / Go）|

## 新增依赖
| 依赖 | 理由 |
|---|---|
| `pymilvus>=2.5` | Milvus Lite + BM25 内置 + Hybrid Search |
| `tree-sitter` + grammar 包 | 多语言 AST 切块（Python / JS / TS / Go）|
| 智谱  | 向量化 API |

---

## TASK-401 [✅] RAG 基础设施

- 产出：
  - `rag/__init__.py`
  - `rag/schemas.py` — `CodeChunk`, `RetrievalResult`, `RetrievalContext`
  - `rag/code_chunker.py` — tree-sitter 切块（函数/类级别，含 symbol_names 提取，支持 Python / JS / TS / Go）
  - `rag/embedder.py` — 向量化封装（智谱 ，统一接口）
  - `rag/indexer.py` — CLI：`python -m rag.indexer --repo <path>`，遍历源码 → 切块 → 向量化 → 写入 Milvus
  - `rag/retriever.py` — Hybrid Search：BM25 sparse + dense，RRF 重排，返回 top-k chunks
  - `tests/test_rag_indexer.py`
  - `tests/test_rag_retriever.py`

- Milvus Collection 字段：

  | 字段 | 类型 |
  |---|---|
  | `id` | VARCHAR |
  | `file_path` | VARCHAR |
  | `start_line` / `end_line` | INT |
  | `chunk_type` | VARCHAR（function/class/method/module）|
  | `symbol_names` | VARCHAR（逗号分隔）|
  | `content` | VARCHAR |
  | `dense_vector` | FLOAT_VECTOR |
  | `sparse_vector` | SPARSE_FLOAT_VECTOR |

- 边界：
  - 支持 Python / JavaScript / TypeScript / Go 文件（v0.4）
  - Milvus Lite 本地文件存储，无需 Docker
  - Indexer 是离线工具，不影响主流程

---

## TASK-402 [✅] Schema 扩展 + ContextEnricher

- 产出：
  - `core/schemas.py` — 追加 `CodeChunkContext`, `ReviewContext`
  - `core/context/__init__.py`
  - `core/context/enricher.py` — `ContextEnricher`：`CodeChange[]` → `ReviewContext`
  - `tests/test_enricher.py`

- 新增 Schema：
  ```python
  class CodeChunkContext(BaseModel, frozen=True):
      file: str
      content: str
      chunk_type: str
      relevance_score: float
      context_type: Literal["caller", "callee", "interface", "related_test"]

  class ReviewContext(BaseModel, frozen=True):
      changes: list[CodeChange]
      retrieved_chunks: list[CodeChunkContext]
      commit_message: str = ""
  ```

- 检索策略（per CodeChange）：
  1. 从 diff 抽取变更函数/类名
  2. Hybrid Search：symbol_names BM25 + 代码语义向量
  3. 按 context_type 分类（caller / callee / interface）
  4. 去重，限 top-5 chunks（控制 prompt 长度）

- 边界：
  - `use_rag=False` 时跳过，降级为原有流程
  - 检索失败不阻塞 Review

---

## TASK-403 [✅] Agent Prompt 注入

- 产出：
  - `core/agents/base_agent.py` — `review()` 新增可选参数 `context: ReviewContext | None = None`
  - 5 个现有 Agent 更新，注入上下文到 prompt
  - `docs/prompts.md` — 各 Agent prompt 新增 `## Retrieved Context` 和 `## Commit Message` 节

- Prompt 结构：
  ```
  ## Retrieved Context（相关上下文代码）
  [caller snippet]
  [interface definition]
  ...

  ## Commit Message
  fix: resolve race condition in payment processor

  ## Diff Changes
  [原有 diff 内容]
  ```

- `ParallelOrchestrator.run()` 新增 `context` 参数，透传给所有 Agent
- 边界：`context=None` 时行为与 v0.2 完全一致（向后兼容）

---

## TASK-404 [✅] ImpactAgent

- 产出：
  - `core/agents/impact_agent.py` — `ImpactAgent`
  - `api/agents_factory.py` — 注册 `"impact"` Agent
  - `docs/prompts.md` — ImpactAgent system prompt
  - `tests/test_impact_agent.py`

- Agent 职责：
  - 输入：`ReviewContext`（重点使用 `caller` 类型的 chunks）
  - 分析维度：
    - 函数签名是否变化（参数增减/类型变化）
    - 返回值是否变化
    - 新增异常是否被 caller 处理
    - 接口协议是否被破坏
  - Issue 类型：`caller_broken` / `interface_incompatible` / `missing_exception_handling`

---

## TASK-405 [✅] API & 前端更新

- 产出：
  - `api/models.py` — `ReviewRequest` 新增 `commit_message`, `repo_index_id`, `use_rag`
  - `api/routes/index.py` — `POST /index`（提交 repo 路径，异步建索引，返回 `index_id`）
  - `api/routes/index.py` — `GET /index/{index_id}/status`
  - `frontend/` — commit message 输入框、RAG 开关、ImpactAgent 展示卡片

- `ReviewRequest` 扩展：
  ```python
  commit_message: str = ""
  repo_index_id: str | None = None
  use_rag: bool = False
  ```

- 边界：`use_rag=False` 为默认值，保持 v0.2 行为不变

---

## Definition of Done（v0.4 整体）
- [x] `python -m rag.indexer --repo <path>` 可建索引
- [x] `use_rag=True` + `repo_index_id` 时，Agent prompt 中包含检索到的上下文代码
- [x] ImpactAgent 正常输出 ReviewResult，不阻塞其他 Agent
- [x] `use_rag=False` 时行为与 v0.2 完全一致
- [x] pytest 全部通过（102/102）
- [x] 无密钥泄露
