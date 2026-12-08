"""Paired two-round evaluation runner for synthetic PDFs and queries."""
from __future__ import annotations

import hashlib
import json
import importlib.metadata
import statistics
import time
from pathlib import Path
from typing import Any

from .baseline_adapter import extract_pdf_pages, load_baseline, retrieve
from .degraded import MUTATIONS, degrade
from .fixtures import load_frozen_inputs, sha256, temporary_pdfs
from .oracle import evaluate_result, validate_oracle_pages
from .report import candidate_metrics


def _functional(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key != "elapsed_ms"}


def _run_candidate(name: str, queries: list[dict], oracle: dict[str, dict], pdf_pages: dict[str, list[str]], pdf_errors: dict[str, str], find_evidence: Any, rounds: int) -> dict[str, Any]:
    all_rounds: list[list[dict[str, Any]]] = []
    for _ in range(rounds):
        rows: list[dict[str, Any]] = []
        for case in queries:
            start = time.perf_counter_ns()
            try:
                if case["document_id"] in pdf_errors:
                    raise RuntimeError(pdf_errors[case["document_id"]])
                observed = retrieve(case["question"], pdf_pages[case["document_id"]], find_evidence)
                if name == "degraded":
                    observed = degrade(case["id"], observed, len(pdf_pages[case["document_id"]]))
                elapsed = (time.perf_counter_ns() - start) / 1_000_000
                checked = evaluate_result(observed, oracle[case["id"]], pdf_pages[case["document_id"]])
                expected = oracle[case["id"]]
                citation = expected.get("citation") or {}
                rows.append({"id": case["id"], "document_id": case["document_id"], "question": case["question"], "stratum": case["stratum"], "expected_found": expected["found"], "expected_page": citation.get("page"), "expected_anchor": citation.get("anchor"), "observed": observed, **checked, "elapsed_ms": round(elapsed, 4)})
            except Exception as exc:  # error is retained and is never an abstention
                elapsed = (time.perf_counter_ns() - start) / 1_000_000
                expected = oracle[case["id"]]
                citation = expected.get("citation") or {}
                rows.append({"id": case["id"], "document_id": case["document_id"], "question": case["question"], "stratum": case["stratum"], "expected_found": expected["found"], "expected_page": citation.get("page"), "expected_anchor": citation.get("anchor"), "observed": None, "classification": "execution_error", "passed": False, "page_correct": False, "anchor_correct": False, "error": f"{type(exc).__name__}: {exc}", "elapsed_ms": round(elapsed, 4)})
        all_rounds.append(rows)
    signature = [[_functional(row) for row in round_rows] for round_rows in all_rounds]
    stable = all(item == signature[0] for item in signature[1:])
    # Aggregate durations by query across rounds while keeping functional outcome from round one.
    aggregated: list[dict[str, Any]] = []
    for index, original in enumerate(all_rounds[0]):
        row = dict(original)
        row["elapsed_ms"] = round(statistics.median([rr[index]["elapsed_ms"] for rr in all_rounds]), 4)
        row["round_elapsed_ms"] = [rr[index]["elapsed_ms"] for rr in all_rounds]
        aggregated.append(row)
    return {"rows": aggregated, "rounds_functionally_stable": stable, "round_signatures_sha256": [hashlib.sha256(json.dumps(sig, sort_keys=True, ensure_ascii=False).encode()).hexdigest() for sig in signature]}


def run_evaluation(rounds: int = 2) -> dict[str, Any]:
    if rounds < 2:
        raise ValueError("At least two rounds are required to verify functional reproducibility")
    manifest, queries, oracle = load_frozen_inputs()
    find_evidence, extract_pages, baseline_identity = load_baseline()
    with temporary_pdfs(manifest) as temp_paths:
        pdf_hashes = {doc_id: sha256(path) for doc_id, path in sorted(temp_paths.items())}
        pages_by_doc: dict[str, list[str]] = {}
        pdf_errors: dict[str, str] = {}
        for doc_id, path in temp_paths.items():
            try:
                pages_by_doc[doc_id] = extract_pdf_pages(path, extract_pages)
            except Exception as exc:
                pdf_errors[doc_id] = f"{type(exc).__name__}: {exc}"
        page_counts = {doc_id: len(pages) for doc_id, pages in pages_by_doc.items()}
        for rel, count in manifest["pdf_pages"].items():
            doc_id = Path(rel).stem
            if doc_id in page_counts and page_counts[doc_id] != count:
                raise ValueError(f"PDF page count differs from frozen manifest: {rel}")
        validate_oracle_pages(queries, oracle, pages_by_doc)
        # All candidates use the same extracted pages; warm-up is outside measured rounds.
        first_doc = queries[0]["document_id"]
        if first_doc in pages_by_doc:
            find_evidence(queries[0]["question"], pages_by_doc[first_doc])
        base = _run_candidate("baseline", queries, oracle, pages_by_doc, pdf_errors, find_evidence, rounds)
        degraded = _run_candidate("degraded", queries, oracle, pages_by_doc, pdf_errors, find_evidence, rounds)
    if not base["rounds_functionally_stable"] or not degraded["rounds_functionally_stable"]:
        raise RuntimeError("Functional outputs changed between repeated rounds")
    candidates = {"baseline": base, "degraded": degraded}
    paired_regressions, paired_improvements = [], []
    expected_control: list[dict[str, str]] = []
    for case_id, mutation in MUTATIONS.items():
        expected_control.append({"id": case_id, "mutation": mutation})
    for case in queries:
        base_row = next(row for row in base["rows"] if row["id"] == case["id"])
        bad_row = next(row for row in degraded["rows"] if row["id"] == case["id"])
        item = {"id": case["id"], "stratum": case["stratum"], "baseline_classification": base_row["classification"], "degraded_classification": bad_row["classification"]}
        if base_row["passed"] and not bad_row["passed"]:
            paired_regressions.append(item)
        elif not base_row["passed"] and bad_row["passed"]:
            paired_improvements.append(item)
    baseline_rows_by_id = {row["id"]: row for row in base["rows"]}
    degraded_rows_by_id = {row["id"]: row for row in degraded["rows"]}
    actual_mutation_failures = [
        {"id": case_id, "mutation": mutation, "classification": next(row["classification"] for row in degraded["rows"] if row["id"] == case_id)}
        for case_id, mutation in MUTATIONS.items()
        if baseline_rows_by_id[case_id]["passed"]
        and not degraded_rows_by_id[case_id]["passed"]
        and ((mutation == "wrong_page" and degraded_rows_by_id[case_id]["classification"] == "citation_or_retrieval_failure")
             or (mutation == "unsupported_abstention" and degraded_rows_by_id[case_id]["classification"] == "false_abstention")
             or (mutation == "false_positive" and degraded_rows_by_id[case_id]["classification"] == "false_positive"))
    ]
    control_proven = len(actual_mutation_failures) == len(MUTATIONS)
    baseline_metrics = candidate_metrics(base["rows"], queries)
    degraded_metrics = candidate_metrics(degraded["rows"], queries)
    baseline_errors = baseline_metrics["errors"] > 0
    baseline_exit = 2 if baseline_errors else (0 if baseline_metrics["pass_count"] == 24 else 1)
    degraded_exit = 2 if degraded_metrics["errors"] > 0 else (1 if degraded_metrics["pass_count"] < 24 else 0)
    return {
        "report_version": "1.0.0",
        "scope": "offline synthetic lexical regression; not an AI or user-PDF quality estimate",
        "corpus_id": manifest["corpus_id"],
        "corpus_hashes": {name: manifest["artifacts_sha256"][name] for name in sorted(manifest["artifacts_sha256"])},
        "pdf_hashes": pdf_hashes,
        "query_ids": [case["id"] for case in queries],
        "rounds": rounds,
        "functional_outputs_stable": all(value["rounds_functionally_stable"] for value in candidates.values()),
        "baseline": baseline_identity,
        "runtime": {"python": __import__("sys").version.split()[0], "pdfplumber": importlib.metadata.version("pdfplumber"), "pdfminer.six": importlib.metadata.version("pdfminer.six")},
        "expected_control_mutations": expected_control,
        "candidates": {
            "baseline": {"method": "real lexical baseline from frozen source revision", "input_hashes": pdf_hashes, "round_signatures_sha256": base["round_signatures_sha256"], "metrics": baseline_metrics, "rows": base["rows"]},
            "degraded": {"method": "deterministic degraded wrapper over same lexical baseline", "input_hashes": pdf_hashes, "round_signatures_sha256": degraded["round_signatures_sha256"], "metrics": degraded_metrics, "rows": degraded["rows"]},
        },
        "paired": {"regressions": paired_regressions, "improvements": paired_improvements, "mutation_failures_detected": actual_mutation_failures},
        "gates": {"baseline_exit_code": baseline_exit, "degraded_exit_code": degraded_exit, "negative_control_proven": control_proven, "negative_control_expected_exit_code": 1},
    }
