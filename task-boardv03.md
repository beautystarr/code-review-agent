# Task Board - v0.3

### TASK-301 [🔴] GitHub PR URL 输入
- 负责:实例 A | 分支:feat/v03-github-input
- 产出:
  - core/parser/github_parser.py
  - api/routes/review.py(扩展支持 github_pr_url 字段)
  - frontend(textarea 旁加 "Use PR URL" 切换)
  - tests/test_github_parser.py
- 边界:不做 OAuth,只支持公开 PR

### TASK-302 [🔴] Benchmark 脚本
- 负责:eval 实例 | 分支:feat/v03-eval
- 产出:
  - eval/benchmark.py
  - eval/test_cases/(10 个不同长度 diff)
  - eval/results/benchmark.json
- 维度:串行 vs 并行 P50/P95/P99,跑 50+ 次

### TASK-303 [🔴] Locust 压测
- 负责:eval 实例
- 产出:
  - eval/locustfile.py
  - eval/results/load_test_report.html
- 目标:50 并发 < 0.5% 错误率

### TASK-304 [🔴] Bug Recall 评估
- 负责:eval 实例 + 人工标注
- 产出:
  - eval/quality_eval.py
  - eval/samples/(30 个 GitHub bugfix PR + ground_truth)
  - eval/results/quality_eval.json
- 配置对比:单 Agent vs 多 Agent

### TASK-305 [🔴] 综合报告与录屏
- 负责:人工
- 产出:
  - README.md(v0.3 章节)
  - docs/performance-report.md
  - 录屏视频
  - git tag v0.3.0