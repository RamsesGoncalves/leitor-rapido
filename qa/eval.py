#!/usr/bin/env python3
"""Reproducible synthetic QA for the local PDF question endpoint."""
from __future__ import annotations

import argparse
import json
import math
import statistics
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ABSTAIN = "não encontrei evidência no documento"

# Cases 1–20 form the development sample (16 answerable, 4 unanswerable).
# Cases 21–24 are sealed final unanswerable holdouts; do not tune against them.
CASES = [
    ("atlas", "What is the project code?", 1),
    ("atlas", "What is the approved budget?", 2),
    ("atlas", "Which city has the observatory?", 3),
    ("atlas", "What is the name of the lunar vehicle?", 1),
    ("atlas", "When is the launch window?", 2),
    ("atlas", "Which mineral was found?", 3),
    ("atlas", "What is the signal frequency?", 1),
    ("atlas", "How many teams participate?", 2),
    ("atlas", "What is the laboratory name?", 3),
    ("atlas", "What temperature was recorded?", 1),
    ("atlas", "Who leads the mission?", 2),
    ("atlas", "What is the test duration?", 3),
    ("atlas", "Tell me the project code.", 1),
    ("atlas", "Name the city with the observatory.", 3),
    ("atlas", "Name the mineral that was found.", 3),
    ("atlas", "Identify the lunar vehicle.", 1),
    ("atlas", "What is the annual scholarship budget?", None),
    ("atlas", "Which animal was seen on the mission?", None),
    ("atlas", "What is the system password?", None),
    ("atlas", "Which ocean hosted the test?", None),
    ("atlas", "What is the glacier depth?", None),
    ("atlas", "Which comet color was recorded?", None),
    ("atlas", "What is the submarine serial number?", None),
    ("atlas", "Which desert festival was held?", None),
]

# Extra negative cases deliberately share one or more lexical terms with evidence,
# but ask for a relation/property that the synthetic PDFs never state.
COINCIDENT_NEGATIVES = [
    ("atlas", "What is the price of the observatory?"),
    ("atlas", "What is the launch city?"),
    ("atlas", "What is the mineral budget?"),
    ("atlas", "What is the laboratory temperature?"),
]

DOCUMENTS = {
    "atlas": [
        "Atlas report. Project code: AT-204. Lunar vehicle: Lince. Signal frequency: 18 MHz. Recorded temperature: 21 degrees.",
        "Approved budget: 4 million credits. Launch window: May 14. Mission lead: Joana Reis. Teams: 3.",
        "Observatory city: Serra Clara. Found mineral: blue quartz. Laboratory: Pontal. Test duration: 6 hours. Animal: no record.",
    ],
    "bruma": [
        "Bruma report. Project code: BR-310. Stratospheric balloon: Nuvem. Signal: 12 MHz.",
        "Approved budget: 2 million credits. Launch: June 9. Lead: Caio Luz. Teams: 2.",
        "Base: Vale Frio. Mineral: green mica. Laboratory: Horizonte. Duration: 4 hours.",
    ],
    "mosaico": [
        "Mosaico report. Code: MS-811. Probe: Pipa. Frequency: 9 MHz.",
        "Budget: 7 million credits. Window: August 3. Lead: Bia Nunes.",
        "Field station: Pedra Alta. Sample: gray basalt. Center: Arco. Test: 8 hours.",
    ],
}


def make_pdf(path: Path, pages: list[str] | None) -> None:
    """Write a minimal valid PDF from synthetic text; None creates image-only blank pages."""
    objects: list[bytes] = []
    page_count = 3 if pages is None else len(pages)
    objects.extend([b"<< /Type /Catalog /Pages 2 0 R >>", b""])
    page_ids = [3 + 2 * i for i in range(page_count)]
    objects[1] = ("<< /Type /Pages /Kids [" + " ".join(f"{x} 0 R" for x in page_ids) + f"] /Count {page_count} >>").encode()
    for i in range(page_count):
        page_id, content_id = 3 + 2 * i, 4 + 2 * i
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >> >> /Contents {content_id} 0 R >>".encode())
        if pages is None:
            content = b""
        else:
            # Encode literal-string bytes as PDFDocEncoding-compatible ASCII escapes.
            safe = pages[i].encode("ascii", "replace").decode("ascii")
            escaped = safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content = f"BT /F1 12 Tf 50 740 Td ({escaped}) Tj ET".encode("ascii")
        objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode()
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return math.nan
    rank = (len(ordered) - 1) * p
    lo, hi = math.floor(rank), math.ceil(rank)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)


def request(url: str, data: dict) -> tuple[int, dict, float]:
    req = urllib.request.Request(url, data=json.dumps(data).encode(), headers={"Content-Type": "application/json"}, method="POST")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            body = json.loads(res.read())
            return res.status, body, (time.perf_counter() - started) * 1000
    except urllib.error.HTTPError as exc:
        return exc.code, {"error": exc.read().decode("utf-8", "replace")}, (time.perf_counter() - started) * 1000


def upload(base: str, pdf: Path) -> str:
    boundary = "----qa" + uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{pdf.name}\"\r\nContent-Type: application/pdf\r\n\r\n").encode() + pdf.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(base.rstrip("/") + "/documents", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.loads(res.read())["document_id"]


def wait_processed(base: str, document_id: str) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        with urllib.request.urlopen(base.rstrip("/") + f"/documents/{document_id}/status", timeout=5) as res:
            state = json.loads(res.read()).get("status")
        if state == "completed":
            return
        if state in ("failed", "error"):
            raise RuntimeError(f"processamento falhou para {document_id}: {state}")
        time.sleep(0.1)
    raise TimeoutError(f"documento {document_id} não ficou pronto em 15 s")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--final", action="store_true", help="also run sealed four-case final holdout")
    args = parser.parse_args()
    for name, pages in DOCUMENTS.items():
        make_pdf(ROOT / f"{name}.pdf", pages)
    make_pdf(ROOT / "sem_texto.pdf", None)

    base = args.base_url.rstrip("/")
    doc_ids = {name: upload(base, ROOT / f"{name}.pdf") for name in DOCUMENTS}
    blank_id = upload(base, ROOT / "sem_texto.pdf")
    for doc_id in [*doc_ids.values(), blank_id]:
        wait_processed(base, doc_id)

    selected = list(enumerate(CASES[:20], start=1))
    if args.final:
        selected += list(enumerate(CASES[20:], start=21))
    page_hits = abstain_hits = 0
    page_n = abstain_n = 0
    latencies: list[float] = []
    failures = []
    rows = []
    for idx, (doc, question, expected_page) in selected:
        status, answer, elapsed = request(f"{base}/documents/{doc_ids[doc]}/ask", {"question": question})
        latencies.append(elapsed)
        is_holdout = idx > 20
        if expected_page is None:
            abstain_n += 1
            ok = status == 200 and answer.get("found") is False and answer.get("answer") == ABSTAIN and answer.get("citation") is None
            abstain_hits += int(ok)
        else:
            page_n += 1
            citation = answer.get("citation") or {}
            ok = status == 200 and answer.get("found") is True and citation.get("page") == expected_page and answer.get("document_id") == doc_ids[doc]
            page_hits += int(ok)
        if not ok:
            failures.append({"case": idx, "holdout": is_holdout, "doc": doc, "question": question, "expected_page": expected_page, "status": status, "actual": answer})
        rows.append({"case": idx, "holdout": is_holdout, "expected_page": expected_page, "ok": ok, "ms": round(elapsed, 2)})

    overlap_false_positives = []
    overlap_latencies = []
    for doc, question in COINCIDENT_NEGATIVES:
        status, answer, elapsed = request(f"{base}/documents/{doc_ids[doc]}/ask", {"question": question})
        overlap_latencies.append(elapsed)
        latencies.append(elapsed)
        correct_abstention = status == 200 and answer.get("found") is False and answer.get("answer") == ABSTAIN and answer.get("citation") is None
        if not correct_abstention:
            overlap_false_positives.append({"doc": doc, "question": question, "status": status, "actual": answer})

    split_counts = {}
    for split, predicate in (("development", lambda row: not row["holdout"]), ("holdout", lambda row: row["holdout"])):
        split_rows = [row for row in rows if predicate(row)]
        answerable = [row for row in split_rows if row["expected_page"] is not None]
        unanswerable = [row for row in split_rows if row["expected_page"] is None]
        correct_pages = sum(row["ok"] for row in answerable)
        correct_abstentions = sum(row["ok"] for row in unanswerable)
        split_counts[split] = {
            "answerable_correct": correct_pages,
            "answerable_denominator": len(answerable),
            "unanswerable_correct_abstentions": correct_abstentions,
            "unanswerable_denominator": len(unanswerable),
            "false_positives": len(unanswerable) - correct_abstentions,
        }

    # Cross-document leakage challenge: terms unique to Atlas must not resolve in Bruma.
    status, switched, switch_ms = request(f"{base}/documents/{doc_ids['bruma']}/ask", {"question": "What is the lunar vehicle Lince?"})
    latencies.append(switch_ms)
    switch_ok = status == 200 and switched.get("found") is False and switched.get("answer") == ABSTAIN and switched.get("citation") is None and switched.get("document_id") == doc_ids["bruma"]
    if not switch_ok:
        failures.append({"case": "document-switch", "status": status, "actual": switched})

    # Blank/image-only PDF must produce the literal abstention.
    status, blank, blank_ms = request(f"{base}/documents/{blank_id}/ask", {"question": "Qual é o código impresso?"})
    latencies.append(blank_ms)
    blank_payload = blank
    if status != 200 and isinstance(blank.get("error"), str):
        try:
            blank_payload = json.loads(blank["error"])
        except json.JSONDecodeError:
            pass
    blank_detail = blank_payload.get("detail")
    blank_code = blank_detail.get("code") if isinstance(blank_detail, dict) else blank_detail
    blank_ok = status == 422 and blank_code == "pdf_without_text"
    if not blank_ok:
        failures.append({"case": "pdf-sem-texto", "status": status, "actual": blank})

    report = {
        "endpoint": base + "/documents/{document_id}/ask",
        "sample": "development + holdout" if args.final else "development only",
        "counts": {"cases_run": len(selected), "answerable_denominator": page_n, "abstention_denominator": abstain_n, "page_correct": page_hits, "abstentions_correct": abstain_hits, "coincident_negative_denominator": len(COINCIDENT_NEGATIVES)},
        "split_counts": split_counts,
        "metrics": {"page_accuracy": page_hits / page_n if page_n else None, "abstention_accuracy": abstain_hits / abstain_n if abstain_n else None, "abstention_false_positives": abstain_n - abstain_hits, "abstention_false_positive_denominator": abstain_n, "coincident_negative_false_positives": len(overlap_false_positives), "coincident_negative_false_positive_denominator": len(COINCIDENT_NEGATIVES), "latency_ms_p50": round(statistics.median(latencies), 2), "latency_ms_p95": round(percentile(latencies, .95), 2), "latency_denominator_including_challenges": len(latencies)},
        "checks": {"document_switch_no_leakage": switch_ok, "textless_pdf_abstains": blank_ok},
        "coincident_negative_failures": overlap_false_positives,
        "failures": failures,
        "case_results": rows,
        "semantic_comparison": "pendente: não há baseline semântico local no escopo; implementação disponível é lexical.",
    }
    output = ROOT / "report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures or overlap_false_positives else 0


if __name__ == "__main__":
    raise SystemExit(main())
