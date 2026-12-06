#!/usr/bin/env python3
"""Restart/API regression using only synthetic PDFs and a disposable app copy.

Run from the repository root after installing requirements.txt into the active
Python environment: python qa/restart_regression.py
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
ABSTAIN = "não encontrei evidência no documento"


def synthetic_pdf(pages: list[str]) -> bytes:
    """Create a tiny ASCII text PDF in memory; no fixture file is checked in."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    page_ids = [3 + 2 * i for i in range(len(pages))]
    objects[1] = ("<< /Type /Pages /Kids [" + " ".join(f"{i} 0 R" for i in page_ids) + f"] /Count {len(pages)} >>").encode()
    for i, page_text in enumerate(pages):
        content_id = 4 + 2 * i
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> /Contents {content_id} 0 R >>".encode())
        literal = page_text.encode("ascii").decode("ascii").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        content = f"BT /F1 12 Tf 50 740 Td ({literal}) Tj ET".encode()
        objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{idx} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(pdf)
    pdf += f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode()
    for offset in offsets[1:]:
        pdf += f"{offset:010d} 00000 n \n".encode()
    pdf += f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(pdf)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def json_request(url: str, *, method: str = "GET", data: dict | None = None) -> tuple[int, dict]:
    body = None if data is None else json.dumps(data).encode()
    headers = {} if body is None else {"Content-Type": "application/json"}
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read())
        except Exception:
            return error.code, {}
    except urllib.error.URLError:
        return 0, {}


def upload(base: str, filename: str, payload: bytes, mime: str = "application/pdf") -> str:
    boundary = "qa" + str(time.time_ns())
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: {mime}\r\n\r\n").encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(base + "/documents", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read())["document_id"]


def wait_processed(base: str, doc_id: str) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        status, payload = json_request(f"{base}/documents/{doc_id}/status")
        if status == 200 and payload.get("status") == "completed":
            return
        time.sleep(0.1)
    raise TimeoutError(f"synthetic document {doc_id} did not finish processing")


def start_api(workspace: Path, port: int, log) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(workspace)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=workspace, env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("Uvicorn exited during startup; check the temporary server log")
        status, _ = json_request(base + "/health")
        if status == 200:
            return proc
        time.sleep(0.1)
    proc.terminate()
    raise TimeoutError("temporary API did not become ready")


def stop_api(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def check(name: str, passed: bool, details: dict, results: list[dict]) -> None:
    results.append({"check": name, "passed": bool(passed), **details})


def main() -> int:
    # Dependency installation belongs to the caller/CI environment. Never
    # bootstrap into a host venv or touch the working project's data directory.
    try:
        __import__("fastapi")
        __import__("uvicorn")
        __import__("pdfplumber")
    except ImportError as error:
        print(json.dumps({"error": f"Missing declared Python dependency: {error.name}", "hint": "install requirements.txt into the active Python environment"}))
        return 2

    results: list[dict] = []
    api = None
    with tempfile.TemporaryDirectory(prefix="leitor-qa-") as temporary:
        workspace = Path(temporary)
        shutil.copytree(PROJECT / "app", workspace / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        api_port = free_port()
        base = f"http://127.0.0.1:{api_port}"
        log = open(workspace / "api.log", "ab")
        fixture = synthetic_pdf([
            "QA synthetic report. Project code: QAZ-91. Wind prototype: Zephyr.",
            "Safety review date: April 12. Project location: North Hollow.",
        ])
        try:
            api = start_api(workspace, api_port, log)
            doc_id = upload(base, "qa-synthetic.pdf", fixture)
            wait_processed(base, doc_id)

            # Real process restart while the disposable SQLite/upload/cache stay.
            stop_api(api)
            api = start_api(workspace, api_port, log)
            words_status, words = json_request(f"{base}/documents/{doc_id}/words")
            ask_status, ask = json_request(f"{base}/documents/{doc_id}/ask", method="POST", data={"question": "What is the project code?"})
            check("restart_then_words_then_factual_ask", words_status == 200 and bool(words.get("words")) and ask_status == 200 and ask.get("citation", {}).get("page") == 1 and "QAZ-91" in ask.get("answer", ""), {"words_status": words_status, "words_count": len(words.get("words", [])), "ask_status": ask_status, "citation": ask.get("citation")}, results)

            # Second real restart, with ask before any words/cache endpoint call.
            stop_api(api)
            api = start_api(workspace, api_port, log)
            ask_first_status, ask_first = json_request(f"{base}/documents/{doc_id}/ask", method="POST", data={"question": "What is the safety review date?"})
            check("second_restart_ask_before_words", ask_first_status == 200 and ask_first.get("citation", {}).get("page") == 2 and "April 12" in ask_first.get("answer", ""), {"status": ask_first_status, "citation": ask_first.get("citation")}, results)

            for prompt in ("sobre oq é o documento?", "qual o assunto do documento?"):
                status, body = json_request(f"{base}/documents/{doc_id}/ask", method="POST", data={"question": prompt})
                check(f"summary_prompt:{prompt}", status == 200 and body.get("found") is True and body.get("citation", {}).get("page") == 1 and "QA synthetic report" in body.get("answer", ""), {"status": status, "answer": body.get("answer"), "citation": body.get("citation")}, results)

            # The question must be scoped to the selected document.
            other = upload(base, "qa-other.pdf", synthetic_pdf(["Other synthetic report. Project code: OTHER-42."]))
            wait_processed(base, other)
            switch_status, switched = json_request(f"{base}/documents/{other}/ask", method="POST", data={"question": "What is the Zephyr wind prototype code QAZ-91?"})
            check("document_isolation", switch_status == 200 and switched.get("document_id") == other and switched.get("found") is False and switched.get("answer") == ABSTAIN, {"status": switch_status, "body": switched}, results)

            blank_id = upload(base, "qa-no-text.pdf", synthetic_pdf([""]))
            wait_processed(base, blank_id)
            blank_status, blank = json_request(f"{base}/documents/{blank_id}/ask", method="POST", data={"question": "What is the project code?"})
            check("pdf_without_text", blank_status == 422 and blank.get("detail") == "pdf_without_text", {"status": blank_status, "body": blank}, results)

            text_id = upload(base, "qa-unsupported.txt", b"Synthetic unsupported format.", "text/plain")
            wait_processed(base, text_id)
            format_status, format_body = json_request(f"{base}/documents/{text_id}/ask", method="POST", data={"question": "What is written?"})
            check("unsupported_format", format_status == 415 and format_body.get("detail") == "unsupported_format", {"status": format_status, "body": format_body}, results)

            corrupt_id = upload(base, "qa-corrupt.pdf", fixture)
            wait_processed(base, corrupt_id)
            (workspace / "uploads" / f"{corrupt_id}.pdf").write_bytes(b"synthetic invalid PDF")
            stop_api(api)
            api = start_api(workspace, api_port, log)
            extract_status, extract_body = json_request(f"{base}/documents/{corrupt_id}/ask", method="POST", data={"question": "What is the project code?"})
            check("extraction_failed_after_restart", extract_status == 422 and extract_body.get("detail") == "extraction_failed", {"status": extract_status, "body": extract_body}, results)
        finally:
            stop_api(api)
            log.close()
    report = {"runner_python": sys.version.split()[0], "temporary_storage_cleaned": True, "api_port": api_port, "checks": results, "passed": sum(x["passed"] for x in results), "failed": sum(not x["passed"] for x in results)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
