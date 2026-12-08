"""Strict retrieval/citation oracle; errors are not abstentions."""
from __future__ import annotations

import re
from typing import Any


def normalize_whitespace(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def validate_oracle_pages(queries: list[dict[str, Any]], oracle: dict[str, dict], pages_by_doc: dict[str, list[str]]) -> None:
    for case in queries:
        expected = oracle[case["id"]]
        if not expected["found"] or case["document_id"] not in pages_by_doc:
            continue
        citation = expected.get("citation") or {}
        page = citation.get("page")
        anchor = normalize_whitespace(citation.get("anchor"))
        pages = pages_by_doc[case["document_id"]]
        if not isinstance(page, int) or page < 1 or page > len(pages) or not anchor:
            raise ValueError(f"Invalid frozen page/anchor for query {case['id']}")
        if anchor not in normalize_whitespace(pages[page - 1]):
            raise ValueError(f"Frozen anchor missing from extracted expected page for query {case['id']}")


def evaluate_result(observed: dict[str, Any], expected: dict[str, Any], page_texts: list[str]) -> dict[str, Any]:
    if not isinstance(observed, dict):
        return {"classification": "execution_error", "passed": False, "error": "malformed_result", "page_correct": False, "anchor_correct": False}
    if observed.get("error") is not None:
        return {"classification": "execution_error", "passed": False, "error": observed["error"], "page_correct": False, "anchor_correct": False}
    if not isinstance(observed.get("found"), bool):
        return {"classification": "execution_error", "passed": False, "error": "malformed_result", "page_correct": False, "anchor_correct": False}
    citation = observed.get("citation")
    page = observed.get("page")
    snippet = observed.get("snippet")
    if expected["found"]:
        if not observed["found"]:
            return {"classification": "false_abstention", "passed": False, "page_correct": False, "anchor_correct": False, "error": None}
        target_page = expected.get("citation", {}).get("page")
        anchor = normalize_whitespace(expected.get("citation", {}).get("anchor"))
        page_correct = page == target_page and isinstance(page, int) and page >= 1
        snippet_norm = normalize_whitespace(snippet)
        citation_page = citation.get("page") if isinstance(citation, dict) else None
        citation_excerpt = citation.get("excerpt") if isinstance(citation, dict) else None
        anchor_correct = bool(
            observed["found"]
            and anchor
            and page_correct
            and anchor in snippet_norm
            and citation_page == target_page
            and anchor in normalize_whitespace(citation_excerpt)
            and target_page <= len(page_texts)
            and anchor in normalize_whitespace(page_texts[target_page - 1])
        )
        passed = bool(page_correct and anchor_correct)
        return {"classification": "correct" if passed else "citation_or_retrieval_failure", "passed": passed, "page_correct": bool(page_correct), "anchor_correct": bool(anchor_correct), "error": None}
    no_citation = not observed["found"] and page is None and snippet is None and citation is None
    return {
        "classification": "correct_abstention" if no_citation else "false_positive",
        "passed": no_citation,
        "page_correct": False,
        "anchor_correct": False,
        "error": None,
    }
