"""Run the real lexical/extraction functions from the frozen source revision.

The app modules are deliberately not imported: their module initializers create
product storage directories and initialize application state. Instead this
adapter AST-extracts only the named pure functions from the allowed app files.
"""
from __future__ import annotations

import ast
import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Any

import pdfplumber


BASE_REVISION = "97dca53"
APP_MAIN_PATH = "app/main.py"
PROCESSING_PATH = "app/processing.py"
EXPECTED_SOURCE_SHA256 = {
    APP_MAIN_PATH: "468a2e86d132e991a40f79a75d58c637ab2fa73f5ebc49b141376f8770b6073c",
    PROCESSING_PATH: "c46d4842a98075304e33544c6555a885cc4ca62c89e0f777762e47966a7d5808",
}


def _source_at_pinned_revision(path: str) -> str:
    source_path = Path(__file__).resolve().parents[2] / path
    source = source_path.read_text(encoding="utf-8")
    digest = hashlib.sha256(source.encode()).hexdigest()
    if digest != EXPECTED_SOURCE_SHA256[path]:
        raise RuntimeError(f"Baseline source differs from pinned {BASE_REVISION} bytes: {path}")
    return source


def _selected_nodes(source: str, names: set[str], assignments: set[str] = frozenset()) -> list[ast.stmt]:
    tree = ast.parse(source)
    selected: list[ast.stmt] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names:
            selected.append(node)
        elif isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id in assignments for target in node.targets
        ):
            selected.append(node)
    return selected


def _exec_selected(source: str, names: set[str], assignments: set[str], namespace: dict[str, Any]) -> None:
    nodes = _selected_nodes(source, names, assignments)
    found = {node.name for node in nodes if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    missing = names - found
    if missing:
        raise RuntimeError(f"Expected baseline definitions are missing: {sorted(missing)}")
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(module, f"{BASE_REVISION}:{APP_MAIN_PATH if 'extract_pages' not in names else PROCESSING_PATH}", "exec"), namespace)


def load_baseline() -> tuple[Any, Any, dict[str, str]]:
    main_source = _source_at_pinned_revision(APP_MAIN_PATH)
    processing_source = _source_at_pinned_revision(PROCESSING_PATH)
    retrieval_ns: dict[str, Any] = {"re": re, "unicodedata": unicodedata}
    _exec_selected(
        main_source,
        {"_terms", "_find_evidence"},
        {"_WORD_RE", "_STOPWORDS"},
        retrieval_ns,
    )
    extraction_ns: dict[str, Any] = {"pdfplumber": pdfplumber}
    _exec_selected(processing_source, {"extract_pages"}, set(), extraction_ns)
    identity = {
        "revision": BASE_REVISION,
        "adapter": "ast-selected-app-main._find_evidence+app-processing.extract_pages",
        "main_sha256": hashlib.sha256(main_source.encode()).hexdigest(),
        "processing_sha256": hashlib.sha256(processing_source.encode()).hexdigest(),
    }
    return retrieval_ns["_find_evidence"], extraction_ns["extract_pages"], identity


def retrieve(question: str, pages: list[str], find_evidence: Any) -> dict[str, Any]:
    evidence = find_evidence(question, pages)
    if evidence is None:
        return {"found": False, "page": None, "snippet": None, "citation": None}
    page, snippet = evidence
    return {
        "found": True,
        "page": page,
        "snippet": snippet,
        "citation": {"page": page, "excerpt": snippet},
    }


def extract_pdf_pages(path: Path, extract_pages: Any) -> list[str]:
    return extract_pages(str(path))
