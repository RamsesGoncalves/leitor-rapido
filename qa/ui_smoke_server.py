#!/usr/bin/env python3
"""Temporary API + Vite fixture for manual browser QA; Ctrl-C cleans it up."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from restart_regression import PROJECT, free_port, json_request, start_api, stop_api, synthetic_pdf, wait_processed


def upload(base: str, filename: str, payload: bytes, mime: str = "application/pdf") -> str:
    boundary = "uiqa" + str(time.time_ns())
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: {mime}\r\n\r\n").encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(base + "/documents", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read())["document_id"]


def main() -> int:
    for module in ("fastapi", "uvicorn", "pdfplumber"):
        try:
            __import__(module)
        except ImportError:
            print(f"Install requirements.txt into {sys.executable} first", file=sys.stderr)
            return 2
    api = vite = None
    with tempfile.TemporaryDirectory(prefix="leitor-ui-qa-") as temp:
        workspace = Path(temp)
        shutil.copytree(PROJECT / "app", workspace / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        fixture_dir = workspace / "fixtures"
        fixture_dir.mkdir()
        atlas = synthetic_pdf(["Synthetic Guide. Project code: QAZ-91. Operating mode: solstice.", "Safety review date: April 12. Project location: North Hollow."])
        bruma = synthetic_pdf(["Weather Note. Project code: BRU-13. Wind direction: west.", "Survey date: May 8. Region: Low Basin."])
        blank = synthetic_pdf([""])
        atlas_path, bruma_path, blank_path = fixture_dir / "atlas-ui.pdf", fixture_dir / "bruma-ui.pdf", fixture_dir / "no-text-ui.pdf"
        atlas_path.write_bytes(atlas)
        bruma_path.write_bytes(bruma)
        blank_path.write_bytes(blank)
        txt_path = fixture_dir / "unsupported-ui.txt"
        txt_path.write_text("Synthetic unsupported document.")

        api_port, web_port = free_port(), free_port()
        base = f"http://127.0.0.1:{api_port}"
        log = open(workspace / "api.log", "ab")
        http_log = None
        try:
            api = start_api(workspace, api_port, log)
            ids = {
                "atlas": upload(base, atlas_path.name, atlas),
                "bruma": upload(base, bruma_path.name, bruma),
                "no_text": upload(base, blank_path.name, blank),
                "unsupported": upload(base, txt_path.name, txt_path.read_bytes(), "text/plain"),
            }
            ids["broken"] = upload(base, "broken-ui.pdf", atlas)
            for document_id in ids.values():
                wait_processed(base, document_id)
            (workspace / "uploads" / f"{ids['broken']}.pdf").write_bytes(b"synthetic corrupt PDF only")
            stop_api(api)
            api = start_api(workspace, api_port, log)
            env = os.environ.copy()
            env["VITE_API_BASE"] = base
            web_build = workspace / "web-dist"
            build_log = open(workspace / "build.log", "wb")
            build = subprocess.run([str(PROJECT / "web" / "node_modules" / ".bin" / "vite"), "build", "--outDir", str(web_build), "--emptyOutDir"], cwd=PROJECT / "web", env=env, stdout=build_log, stderr=subprocess.STDOUT, timeout=90)
            build_log.close()
            if build.returncode:
                raise RuntimeError("temporary UI build failed; see temporary build log")
            http_log = open(workspace / "http.log", "ab")
            vite = subprocess.Popen([sys.executable, "-m", "http.server", str(web_port), "--bind", "127.0.0.1", "--directory", str(web_build)], cwd=workspace, stdout=http_log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if vite.poll() is not None:
                    raise RuntimeError("Static UI server did not start; inspect its temporary log")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{web_port}/", timeout=2) as response:
                        if response.status == 200:
                            break
                except Exception:
                    pass
                time.sleep(.1)
            print(json.dumps({"url": f"http://127.0.0.1:{web_port}", "api": base, "fixture_ids": ids, "pdfs_and_store": "temporary directory only", "instructions": ["Open URL in the persistent browser.", "Select atlas-ui.pdf; ask factual question; click citation and confirm page 2 for safety date.", "Switch to bruma-ui.pdf and verify old result/citation clears; test playback.", "Ask on no-text PDF, unsupported TXT, and broken PDF; inspect distinct messages.", "Stop with Ctrl-C; temporary app, DB, cache, uploads and fixtures are removed."]}, ensure_ascii=False, indent=2), flush=True)
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
        finally:
            stop_api(api)
            if vite is not None and vite.poll() is None:
                vite.terminate()
                try:
                    vite.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    vite.kill()
                    vite.wait(timeout=5)
            if http_log is not None:
                http_log.close()
            log.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
