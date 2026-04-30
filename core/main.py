"""
CLI entry point for code-review-agent v0.1.

Usage:
    python -m core.main --diff <path/to/diff>
    python -m core.main --diff <path/to/diff> --output report.md
"""
import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from core.agents.logic_agent import LogicAgent
from core.orchestrator.serial import SerialOrchestrator
from core.parser.diff_parser import parse_diff
from core.reporter.markdown_builder import build_markdown_report


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="code-review-agent",
        description="Multi-agent code review system (v0.1).",
    )
    parser.add_argument(
        "--diff",
        required=True,
        type=Path,
        help="Path to a unified diff file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("report.md"),
        help="Path to write the Markdown report (default: report.md).",
    )
    parser.add_argument(
        "--log-level",
        default=os.getenv("LOG_LEVEL", "INFO"),
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser.parse_args()


async def run(diff_path: Path, output_path: Path) -> int:
    logger = logging.getLogger("main")

    # 1. 解析 diff
    if not diff_path.exists():
        logger.error(f"Diff file not found: {diff_path}")
        return 1

    logger.info(f"Parsing diff: {diff_path}")
    changes = parse_diff(str(diff_path))
    if not changes:
        logger.warning("No code changes found in diff. Nothing to review.")
        return 0
    logger.info(f"Parsed {len(changes)} code change(s).")

    # 2. 构建 Agent 列表(v0.1 只有 LogicAgent)
    agents = [LogicAgent()]

    # 3. 编排执行
    orchestrator = SerialOrchestrator(agents)
    results = await orchestrator.run(changes)

    # 4. 生成报告
    report = build_markdown_report(results)

    # 5. 输出到文件
    output_path.write_text(report, encoding="utf-8")
    logger.info(f"Report written to: {output_path}")

    # 6. 同时打印到 stdout
    print(report)
    return 0


def main() -> None:
    load_dotenv()
    args = parse_args()
    setup_logging(args.log_level)

    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY not set. Check your .env file.", file=sys.stderr)
        sys.exit(1)

    exit_code = asyncio.run(run(args.diff, args.output))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()