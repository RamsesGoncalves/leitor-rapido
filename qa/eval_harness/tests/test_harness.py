from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from qa.eval_harness.baseline_adapter import load_baseline, retrieve
from qa.eval_harness.degraded import MUTATIONS, degrade
from qa.eval_harness.fixtures import load_frozen_inputs, temporary_pdfs
from qa.eval_harness.oracle import evaluate_result, validate_oracle_pages
from qa.eval_harness.report import candidate_metrics, render_markdown, write_reports
from qa.eval_harness.runner import run_evaluation


ROOT = Path(__file__).resolve().parents[3]
def test_frozen_inputs_distribution_anchors_and_hashes():
    manifest, queries, oracle = load_frozen_inputs()
    assert len(manifest["pdf_pages"]) == 3
    assert len(queries) == 24
    assert sum(bool(oracle[item["id"]]["found"]) for item in queries) == 16
    assert sum(not oracle[item["id"]]["found"] for item in queries) == 8
    assert {item["stratum"] for item in queries} == set(manifest["strata"])
    assert sum(oracle[item["id"]]["citation"] is None for item in queries) == 8


def test_temp_pdfs_are_removed_on_success_and_failure(tmp_path):
    manifest, _, _ = load_frozen_inputs()
    captured = []
    with temporary_pdfs(manifest) as paths:
        captured.extend(paths.values())
        assert len(paths) == 3 and all(path.exists() for path in paths.values())
    assert all(not path.exists() for path in captured)
    with pytest.raises(RuntimeError):
        with temporary_pdfs(manifest) as paths:
            captured.extend(paths.values())
            raise RuntimeError("synthetic cleanup probe")
    assert all(not path.exists() for path in captured)


def test_real_baseline_recovers_cited_anchor_without_importing_product_app():
    manifest, queries, oracle = load_frozen_inputs()
    find_evidence, extract_pages, identity = load_baseline()
    assert identity["revision"] == "97dca53"
    with temporary_pdfs(manifest) as paths:
        pages = {doc: extract_pages(str(path)) for doc, path in paths.items()}
        validate_oracle_pages(queries, oracle, pages)
        case = next(item for item in queries if oracle[item["id"]]["found"])
        output = retrieve(case["question"], pages[case["document_id"]], find_evidence)
        checked = evaluate_result(output, oracle[case["id"]], pages[case["document_id"]])
        assert "classification" in checked
        assert isinstance(output["found"], bool)
        assert "page" in output and "citation" in output


def test_oracle_separates_abstention_from_error_and_requires_citation():
    _, _, oracle = load_frozen_inputs()
    positive = next(value for value in oracle.values() if value["found"])
    negative = next(value for value in oracle.values() if not value["found"])
    pages = ["synthetic anchor text"]
    err = evaluate_result({"error": "timeout"}, negative, pages)
    assert err["classification"] == "execution_error"
    assert evaluate_result(["malformed"], negative, pages)["classification"] == "execution_error"
    assert evaluate_result({"found": False, "page": None, "snippet": None, "citation": None}, positive, pages)["classification"] == "false_abstention"
    citation = negative.copy()
    assert evaluate_result({"found": False, "page": None, "snippet": None, "citation": {"page": None}}, negative, pages)["classification"] == "false_positive"
    assert positive["citation"]["page"] >= 1


def test_control_has_three_fixed_failure_classes():
    assert set(MUTATIONS.values()) == {"wrong_page", "false_positive", "unsupported_abstention"}
    found = {"found": True, "page": 1, "snippet": "anchor", "citation": {"page": 1, "excerpt": "anchor"}}
    neg = {"found": False, "page": None, "snippet": None, "citation": None}
    assert degrade("A-LIT-02", found, 2)["page"] == 2
    assert degrade("C-LIT-01", found, 2)["found"] is False
    assert degrade("A-NEG-LEX-01", neg, 2)["found"] is True


def test_reports_include_denominators_strata_and_latency(tmp_path):
    manifest, queries, oracle = load_frozen_inputs()
    report = run_evaluation(rounds=2)
    for candidate in report["candidates"].values():
        metrics = candidate["metrics"]
        assert metrics["attempted"] == 24
        assert metrics["answerable"]["n"] == 16
        assert metrics["no_evidence"]["n"] == 8
        assert metrics["latency_ms"]["n"] == 24
        assert set(metrics["strata"]) == set(manifest["strata"])
        assert len(candidate["rows"]) == 24
    out = tmp_path / "report-output"
    json_file, md_file = write_reports(report, out)
    assert json.loads(json_file.read_text()) == report
    assert "not an AI/semantic evaluation" in md_file.read_text()
    assert "16" in render_markdown(report) and "8" in render_markdown(report)


def test_pairing_is_functionally_stable_and_negative_control_is_proven():
    report = run_evaluation(rounds=2)
    assert report["functional_outputs_stable"] is True
    assert report["gates"]["negative_control_proven"] is True
    assert report["gates"]["degraded_exit_code"] == 1
    assert {item["id"] for item in report["paired"]["mutation_failures_detected"]} == set(MUTATIONS)
    assert all(len(value["round_signatures_sha256"]) == 2 for value in report["candidates"].values())


def test_cli_exit_contract_reports_baseline_and_degraded(tmp_path):
    command = [sys.executable, "-m", "qa.eval_harness", "--rounds", "2"]
    baseline = subprocess.run(command + ["--candidate", "baseline", "--output", str(tmp_path / "base")], cwd=ROOT, capture_output=True, text=True)
    degraded = subprocess.run(command + ["--candidate", "degraded", "--output", str(tmp_path / "degraded")], cwd=ROOT, capture_output=True, text=True)
    assert baseline.returncode in (0, 1)
    assert degraded.returncode == 1
    assert (tmp_path / "base" / "report.json").is_file()
    assert (tmp_path / "degraded" / "report.md").is_file()
