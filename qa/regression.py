#!/usr/bin/env python3
"""Run restart and error regression checks in a copied, disposable project."""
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

import eval as suite

QA = Path(__file__).resolve().parent
PROJECT = QA.parent
PYTHON = QA / ".venv314" / "bin" / "python3.14"
UVICORN = QA / ".venv314" / "bin" / "uvicorn"


def port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    value = sock.getsockname()[1]
    sock.close()
    return value


def get(url: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            data = response.read()
            try:
                return response.status, json.loads(data)
            except Exception:
                return response.status, {"body": data.decode("utf-8", "replace")}
    except urllib.error.HTTPError as exc:
        data = exc.read()
        try:
            return exc.code, json.loads(data)
        except Exception:
            return exc.code, {"body": data.decode("utf-8", "replace")}
    except urllib.error.URLError:
        return 0, {}


def post_json(url: str, data: dict) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(data).encode(), headers={"Content-Type": "application/json"}, method="POST"), timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def upload(base: str, path: Path, content_type: str = "application/pdf") -> str:
    boundary = "qa" + str(time.time_ns())
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\nContent-Type: {content_type}\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(base + "/documents", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read())["document_id"]


def start_api(workspace: Path, api_port: int, log_path: Path) -> subprocess.Popen:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(workspace)
    log = open(log_path, "ab")
    proc = subprocess.Popen([str(UVICORN), "app.main:app", "--host", "127.0.0.1", "--port", str(api_port)], cwd=workspace, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"API exited during startup; see {log_path}")
        status, _ = get(f"http://127.0.0.1:{api_port}/health")
        if status == 200:
            return proc
        time.sleep(.1)
    proc.terminate()
    raise TimeoutError("API startup timed out")


def stop(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def main() -> int:
    if not PYTHON.exists() or not UVICORN.exists():
        print("Missing QA venv: create qa/.venv314 and install the declared requirements first", file=sys.stderr)
        return 2
    # Preserve the prior baseline report before this run overwrites it.
    prior = QA / "report.json"
    if prior.exists() and not (QA / "report.before-regression.json").exists():
        shutil.copy2(prior, QA / "report.before-regression.json")

    workspace = Path(tempfile.mkdtemp(prefix="disposable-regression-", dir=QA))
    shutil.copytree(PROJECT / "app", workspace / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(PROJECT / "requirements.txt", workspace / "requirements.txt")
    shutil.copytree(PROJECT / "web", workspace / "web", ignore=shutil.ignore_patterns("node_modules", "dist", "__pycache__"))
    # Reuse installed packages read-only by symlink, while keeping Vite's cache
    # in the disposable workspace rather than writing into the working project.
    (workspace / "web" / "node_modules").symlink_to(PROJECT / "web" / "node_modules", target_is_directory=True)
    (workspace / "web" / "vite.config.qa.mjs").write_text(
        f'import react from "@vitejs/plugin-react";\n'
        f'export default {{ root: {json.dumps(str(workspace / "web"))}, plugins: [react()], cacheDir: {json.dumps(str(workspace / "vite-cache"))} }};\n'
    )
    for name, pages in suite.DOCUMENTS.items():
        suite.make_pdf(QA / f"{name}.pdf", pages)
    suite.make_pdf(QA / "sem_texto.pdf", None)

    api_port, web_port = port(), port()
    base = f"http://127.0.0.1:{api_port}"
    pdf = QA / "atlas.pdf"
    records: dict[str, object] = {"workspace": str(workspace), "api_port": api_port, "web_port": web_port, "restart_tests": [], "error_tests": []}
    api = start_api(workspace, api_port, workspace / "api.log")
    try:
        document_id = upload(base, pdf)
        suite.wait_processed(base, document_id)
        records["uploaded_document_id"] = document_id
        stop(api)  # real server restart; disposable disk state remains intact
        api = start_api(workspace, api_port, workspace / "api.log")

        status, words = get(f"{base}/documents/{document_id}/words")
        factual_status, factual = post_json(f"{base}/documents/{document_id}/ask", {"question": "What is the project code?"})
        records["restart_tests"].append({"sequence": "upload → restart → GET /words → factual ask", "words_status": status, "words_count": len(words.get("words", [])), "ask_status": factual_status, "citation": factual.get("citation"), "pass": status == 200 and bool(words.get("words")) and factual_status == 200 and factual.get("citation", {}).get("page") == 1})

        stop(api)
        api = start_api(workspace, api_port, workspace / "api.log")
        early_status, early = post_json(f"{base}/documents/{document_id}/ask", {"question": "What is the signal frequency?"})
        records["restart_tests"].append({"sequence": "second restart → ask before GET /words", "ask_status": early_status, "citation": early.get("citation"), "pass": early_status == 200 and early.get("citation", {}).get("page") == 1})

        summary_checks = []
        for question in ("sobre oq é o documento?", "qual o assunto do documento?"):
            status, body = post_json(f"{base}/documents/{document_id}/ask", {"question": question})
            citation = body.get("citation") or {}
            summary_checks.append({"question": question, "status": status, "found": body.get("found"), "answer": body.get("answer"), "page": citation.get("page"), "pass": status == 200 and body.get("found") is True and bool(body.get("answer")) and citation.get("page") == 1})
        records["summary_checks"] = summary_checks

        blank_id = upload(base, QA / "sem_texto.pdf")
        suite.wait_processed(base, blank_id)
        blank_status, blank = post_json(f"{base}/documents/{blank_id}/ask", {"question": "What is printed?"})
        records["error_tests"].append({"case": "pdf_without_text", "status": blank_status, "body": blank, "pass": blank_status == 422 and (blank.get("detail") == "pdf_without_text" or blank.get("detail", {}).get("code") == "pdf_without_text")})

        txt_path = workspace / "unsupported.txt"
        txt_path.write_text("Synthetic text fixture only.")
        txt_id = upload(base, txt_path, "text/plain")
        suite.wait_processed(base, txt_id)
        unsupported_status, unsupported = post_json(f"{base}/documents/{txt_id}/ask", {"question": "What does it say?"})
        records["error_tests"].append({"case": "unsupported_format", "status": unsupported_status, "body": unsupported, "pass": unsupported_status == 415 and (unsupported.get("detail") == "unsupported_format" or unsupported.get("detail", {}).get("code") == "unsupported_format")})

        corrupt_id = upload(base, pdf)
        suite.wait_processed(base, corrupt_id)
        corrupt_path = workspace / "uploads" / f"{corrupt_id}.pdf"
        corrupt_path.write_bytes(b"synthetic corrupt pdf for extraction failure check")
        stop(api)
        api = start_api(workspace, api_port, workspace / "api.log")
        extraction_status, extraction = post_json(f"{base}/documents/{corrupt_id}/ask", {"question": "What is the project code?"})
        records["error_tests"].append({"case": "extraction_failed", "status": extraction_status, "body": extraction, "pass": extraction_status == 422 and (extraction.get("detail") == "extraction_failed" or extraction.get("detail", {}).get("code") == "extraction_failed")})

        # Run the fixed 16 answerable / 8 abstention matrix plus lexical-overlap negatives.
        run = subprocess.run([str(PYTHON), str(QA / "eval.py"), "--base-url", base, "--final"], cwd=QA, text=True, capture_output=True, timeout=90)
        records["corpus_runner_exit"] = run.returncode
        try:
            records["corpus_metrics"] = json.loads(run.stdout)
        except Exception:
            records["corpus_runner_stdout"] = run.stdout[-2500:]
            records["corpus_runner_stderr"] = run.stderr[-2500:]

        # Leave API active for browser E2E in the same disposable app copy.
        env = os.environ.copy()
        env["VITE_API_BASE"] = base
        vite_log = open(workspace / "vite.log", "ab")
        vite = subprocess.Popen([str(PROJECT / "web" / "node_modules" / ".bin" / "vite"), "--config", "vite.config.qa.mjs", "--host", "127.0.0.1", "--port", str(web_port), "--strictPort"], cwd=workspace / "web", env=env, stdout=vite_log, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if vite.poll() is not None:
                raise RuntimeError("Vite exited during startup")
            status, _ = get(f"http://127.0.0.1:{web_port}/")
            if status == 200:
                break
            time.sleep(.1)
        records["browser_e2e"] = {"url": f"http://127.0.0.1:{web_port}", "api_url": base, "note": "Open in the persistent browser and exercise upload, citation click, document switch, player and error messages; stop servers after E2E."}
        records["vite_pid"] = vite.pid
        records["api_pid"] = api.pid
        (QA / "regression-report.json").write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps(records, ensure_ascii=False, indent=2))
        return 0
    except Exception:
        stop(api)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
