"""Canonical metrics and JSON/Markdown renderers."""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Any


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (1-based rank ceil(p*n)); deterministic for small samples."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p * len(ordered)))
    return round(ordered[rank - 1], 4)


def candidate_metrics(rows: list[dict[str, Any]], queries: list[dict[str, Any]]) -> dict[str, Any]:
    answerable_ids = {row["id"] for row in rows if row["expected_found"]}
    absent_ids = {row["id"] for row in rows if not row["expected_found"]}
    errors = [row for row in rows if row["classification"] == "execution_error"]
    answerable = [row for row in rows if row["id"] in answerable_ids]
    absent = [row for row in rows if row["id"] in absent_ids]
    strata: dict[str, dict[str, int]] = {}
    group_labels: dict[str, str] = {}
    for case in queries:
        group_labels[case["id"]] = case["stratum"]
    for label in sorted(set(group_labels.values())):
        group = [row for row in rows if group_labels.get(row["id"]) == label]
        classes = Counter(row["classification"] for row in group)
        strata[label] = {
            "passed": sum(bool(row["passed"]) for row in group),
            "n": len(group),
            "correct_abstentions": classes["correct_abstention"],
            "false_positives": classes["false_positive"],
            "false_abstentions": classes["false_abstention"],
            "citation_or_retrieval_failures": classes["citation_or_retrieval_failure"],
            "errors": classes["execution_error"],
        }
    times = [row["elapsed_ms"] for row in rows if isinstance(row.get("elapsed_ms"), (int, float))]
    page_correct = sum(row["page_correct"] for row in answerable)
    anchor_correct = sum(row["anchor_correct"] for row in answerable)
    correct_abstentions = sum(row["classification"] == "correct_abstention" for row in absent)
    false_positives = sum(row["classification"] == "false_positive" for row in absent)
    false_abstentions = sum(row["classification"] == "false_abstention" for row in answerable)
    return {
        "attempted": len(rows),
        "completed": len(rows) - len(errors),
        "errors": len(errors),
        "answerable": {"correct_retrieval": len([row for row in answerable if row["passed"]]), "n": 16, "correct_page": page_correct, "correct_anchor": anchor_correct, "false_abstentions": false_abstentions},
        "no_evidence": {"correct_abstentions": correct_abstentions, "n": 8, "false_positives": false_positives},
        "strata": strata,
        "latency_ms": {"method": "nearest-rank", "n": len(times), "p50": percentile(times, 0.50), "p95": percentile(times, 0.95)},
        "pass_count": sum(bool(row["passed"]) for row in rows),
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Offline synthetic lexical retrieval regression",
        "",
        "> This is a small synthetic regression suite. It is not an AI/semantic evaluation or an estimate of performance on user PDFs.",
        "",
        f"Corpus: `{report['corpus_id']}` · base `{report['baseline']['revision']}` · runs: {report['rounds']}",
        "",
        "## Candidate metrics",
        "",
        "| Candidate | Answerable retrieval | Exact page | Supporting anchor | Correct abstention | False positive | False abstention | Errors | Latency p50/p95 ms (n) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, value in report["candidates"].items():
        metrics = value["metrics"]
        ans, neg, latency = metrics["answerable"], metrics["no_evidence"], metrics["latency_ms"]
        lines.append(f"| {name} | {ans['correct_retrieval']}/16 | {ans['correct_page']}/16 | {ans['correct_anchor']}/16 | {neg['correct_abstentions']}/8 | {neg['false_positives']}/8 | {ans['false_abstentions']}/16 | {metrics['errors']}/24 | {latency['p50']}/{latency['p95']} ({latency['n']}) |")
    lines.extend(["", "## Per-stratum results", "", "| Candidate | Stratum | Correct | n | Errors |", "|---|---|---:|---:|---:|"])
    for name, value in report["candidates"].items():
        for label, counts in value["metrics"]["strata"].items():
            lines.append(f"| {name} | {label} | {counts['passed']} | {counts['n']} | {counts['errors']} |")
    lines.extend(["", "## Paired comparison", "", f"Regressions: {len(report['paired']['regressions'])}; improvements: {len(report['paired']['improvements'])}.", ""])
    for item in report["paired"]["regressions"]:
        lines.append(f"- Regression `{item['id']}`: {item['baseline_classification']} → {item['degraded_classification']}")
    lines.extend(["", "## Gates and limitations", "", f"Baseline exit: `{report['gates']['baseline_exit_code']}`; degraded control exit: `{report['gates']['degraded_exit_code']}`; negative-control proof: `{report['gates']['negative_control_proven']}`.", "", "Errors are retained in the fixed denominators and are not abstentions. Latency is informational and non-blocking.", ""])
    return "\n".join(lines)


def write_reports(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = out_dir / "report.json", out_dir / "report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    md_path.write_text(render_markdown(report))
    # Fail closed if the serialized report cannot be read back consistently.
    parsed = json.loads(json_path.read_text())
    if parsed != report or "Offline synthetic lexical retrieval regression" not in md_path.read_text():
        raise ValueError("Generated report files failed consistency validation")
    return json_path, md_path
