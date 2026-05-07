"""
Data contracts for code-review-agent.

This is the single source of truth for all data structures
flowing between DiffParser,Agents, Orchestrator, and Reporter.

DO not redefine similar structures in other modules.

"""

from pydantic import BaseModel , Field, ConfigDict
from typing import Literal

# v0.4 RAG context types (placed here per CLAUDE.md: 单一数据契约源)
ContextType = Literal["caller", "callee", "interface", "related_test"]
"""检索到代码片段相对于变更的角色"""

# ----------- 公共类型别名 -----------

Severity = Literal["critical","warning","suggestion"]
""" 问题严重级别 : critical(必须修)、warning(建议修)、suggestion(可选修) """ 


# ---------- 输入侧： 解析 diff 的产物 ------
class CodeChange(BaseModel):

    """
    单个代码变更块（由 DiffParser 产出,作为Agent的输入)
    
    一个 .diff文件 通常卜阿汗多个 CodeChange,
    每个对应一处连续的代码改动（一个 hunk)  。
    """
    
    model_config = ConfigDict(frozen=True) 

    file: str = Field(..., description="文件的相对路径")
    start_line: int = Field(..., ge=1, description="变更起始行号")
    end_line: int = Field(..., ge=1, description="变更结束行号(包含)")
    content: str = Field(..., description="变更后的完整代码片段")
    def line_count(self) -> int:     
        """ 这一块变更覆盖多少行。"""
        return self.end_line - self.start_line + 1 

# ----------- 输出侧： Agent的 review 结果 -----------
class ReviewIssue(BaseModel):
    """
    单挑 review发现。

    Agent 每发现一个问题， 生成一个ReviewIssue。
    """

    model_config = ConfigDict(frozen=True) 

    severity: Severity = Field(..., description="问题严重级别")
    file: str = Field(..., description="问题所在文件的相对路径")
    line: int = Field(..., ge=1, description="问题所在行号")
    message: str = Field(..., min_length = 1 , description="问题描述")
    suggestion: str = Field(..., min_length =1 ,description="修复建议（可选）")

class ReviewResult(BaseModel):
    """
    Agent review 的整体结果。

    包含一个 agent 发现的所有问题。

    Orchestrator 收集所有 agent 的 ReviewResult, 交给 Reporter 生成最终报告。
    """

    model_config = ConfigDict(frozen=True) 

    agent_name: str = Field(..., description="执行 review 的 agent 名称 , 如 'logic' ")
    issues: list[ReviewIssue] = Field(default_factory=list, description="该 agent 发现的所有问题列表")
    duration_ms: int = Field(..., ge=0, description="该 agent 执行 review 的耗时，单位毫秒")

    def issue_count(self) -> int:
        """该 agent 发现了多少问题。"""
        return len(self.issues)


# ----------- v0.4 RAG: 上下文增强 -----------
class CodeChunkContext(BaseModel):
    """单条 RAG 检索到的代码片段, 已经按照其相对于变更的角色分类。

    与 rag.schemas.CodeChunk / RetrievalResult 的区别:
    - rag 层负责存储/检索, 字段更多 (start/end_line, chunk_type 等);
    - core 层只关心 Agent prompt 注入需要的几个字段, 故 narrowing。

    ContextEnricher 是唯一的生产者, Agent 是消费者。
    """

    model_config = ConfigDict(frozen=True)

    file: str = Field(..., description="代码片段所在文件的相对路径")
    content: str = Field(..., min_length=1, description="片段原始源码")
    chunk_type: str = Field(..., description="function / class / method / module")
    relevance_score: float = Field(..., description="RRF 融合后的得分, 越大越相关")
    context_type: ContextType = Field(
        ...,
        description="片段相对变更的角色 (caller/callee/interface/related_test)",
    )


class ReviewContext(BaseModel):
    """Agent 的可选输入容器: 变更 + 检索片段 + commit message。

    与单纯 list[CodeChange] 的区别在于, ReviewContext 会被注入到 Agent prompt
    的 'Retrieved Context' / 'Commit Message' 节, 让 LLM 看到调用方/被调用方的
    定义和 commit 意图。`use_rag=False` 时, ContextEnricher 不会构造它。
    """

    model_config = ConfigDict(frozen=True)

    changes: list[CodeChange] = Field(default_factory=list)
    retrieved_chunks: list[CodeChunkContext] = Field(default_factory=list)
    commit_message: str = Field(default="", description="可选 commit message, 协同输入")