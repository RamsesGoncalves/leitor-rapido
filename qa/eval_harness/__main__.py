"""CLI entry point: python -m qa.eval_harness --output DIR [--candidate both|baseline|degraded]."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .report import write_reports
from .runner import run_evaluation


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline synthetic lexical PDF regression harness")
    parser.add_argument("--output", required=True, type=Path, help="Directory for JSON and Markdown reports")
    parser.add_argument("--candidate", choices=("both", "baseline", "degraded"), default="both")
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args(argv)
    try:
        report = run_evaluation(rounds=args.rounds)
        json_path, md_path = write_reports(report, args.output)
    except Exception as exc:
        print(f"HARNESS ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    print(f"JSON: {json_path}\nMarkdown: {md_path}")
    if args.candidate == "both":
        code = report["gates"]["baseline_exit_code"]
        if not report["gates"]["negative_control_proven"]:
            code = 2
        return code
    code = report["gates"][f"{args.candidate}_exit_code"]
    if args.candidate == "degraded" and not report["gates"]["negative_control_proven"]:
        return 2
    return code


if __name__ == "__main__":
    raise SystemExit(main())
