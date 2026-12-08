"""Validate frozen synthetic inputs and copy PDFs into an automatically cleaned tempdir."""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


ROOT = Path(__file__).resolve().parent
FIXTURE_ROOT = ROOT / "fixtures"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_frozen_inputs() -> tuple[dict, list[dict], dict[str, dict]]:
    manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text())
    queries_data = json.loads((FIXTURE_ROOT / "queries.json").read_text())
    oracle_data = json.loads((FIXTURE_ROOT / "oracle.json").read_text())
    queries = queries_data["cases"]
    oracle_cases = oracle_data["cases"]
    if manifest["documents"] != 3 or manifest["queries"] != 24:
        raise ValueError("Frozen corpus must contain exactly three PDFs and 24 queries")
    if len(queries) != 24 or len(oracle_cases) != 24:
        raise ValueError("Query/oracle count mismatch")
    query_ids = [item["id"] for item in queries]
    oracle_ids = [item["id"] for item in oracle_cases]
    if len(set(query_ids)) != 24 or set(query_ids) != set(oracle_ids):
        raise ValueError("Query IDs must be unique and match oracle IDs exactly")
    by_id = {item["id"]: item for item in oracle_cases}
    query_found = Counter(item["stratum"] for item in queries)
    if Counter(item["found"] for item in oracle_cases) != {True: 16, False: 8}:
        raise ValueError("Oracle must contain 16 answerable and 8 no-evidence cases")
    expected_strata = manifest["strata"]
    if dict(query_found) != expected_strata:
        raise ValueError("Query strata do not match frozen manifest")
    for doc_id, counts in manifest["distribution"].items():
        cases = [item for item in queries if item["document_id"] == doc_id]
        if len(cases) != counts["queries"] or sum(bool(by_id[item["id"]]["found"]) for item in cases) != counts["answerable"]:
            raise ValueError(f"Document distribution mismatch for {doc_id}")
    for rel_path, expected_hash in manifest["artifacts_sha256"].items():
        path = FIXTURE_ROOT / rel_path
        if not path.is_file() or sha256(path) != expected_hash:
            raise ValueError(f"Frozen artifact hash mismatch: {rel_path}")
    valid_pdf_paths = set(manifest["pdf_pages"])
    for case in queries:
        if case["pdf"] not in valid_pdf_paths or Path(case["pdf"]).stem != case["document_id"]:
            raise ValueError(f"Query references an unknown/mismatched synthetic PDF: {case['id']}")
    if any(not by_id[item["id"]]["found"] and by_id[item["id"]]["citation"] is not None for item in queries):
        raise ValueError("No-evidence oracle entries must not have citations")
    return manifest, queries, by_id


@contextmanager
def temporary_pdfs(manifest: dict) -> Iterator[dict[str, Path]]:
    """Yield temporary copies of all frozen PDFs; TemporaryDirectory cleans on all exits."""
    with tempfile.TemporaryDirectory(prefix="leitor-rapido-eval-") as temp:
        temp_root = Path(temp)
        paths: dict[str, Path] = {}
        for rel_path in manifest["pdf_pages"]:
            source = FIXTURE_ROOT / rel_path
            target = temp_root / Path(rel_path).name
            shutil.copyfile(source, target)
            paths[target.stem] = target
        if len(paths) != 3:
            raise ValueError("Expected three temporary PDF copies")
        yield paths
