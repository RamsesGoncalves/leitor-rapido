# Leitor Rápido offline eval harness

This package runs a synthetic-only regression check for the **real lexical retrieval and PDF text extraction code** from commit `97dca53`. It compares that baseline with a deterministic degraded control. This is not semantic/AI evaluation and does not estimate quality on user PDFs.

The fixed corpus under `fixtures/` contains three two-page PDFs and 24 query/oracle pairs (16 answerable, 8 without evidence). PDFs are copied to an OS temporary directory for each evaluation and removed on exit. No API server, database, `data/`, `uploads/`, user files, credentials, model, or network calls are used. The adapter reads only `app/main.py` and `app/processing.py` from the sparse checkout, verifies each file against the SHA-256 of its `97dca53` blob, then executes the actual pure lexical/extraction function definitions without importing app modules or needing Git history.

## Local setup

Use a project-local virtual environment; dependency versions are pinned in `requirements.txt`.

```sh
python3.14 -m venv qa/eval_harness/.venv
qa/eval_harness/.venv/bin/python -m pip install -r qa/eval_harness/requirements.txt
qa/eval_harness/.venv/bin/python -m pytest -q qa/eval_harness/tests
```

Dependency installation is separate from evaluation. CI installs pinned packages from PyPI before tests; the pytest and CLI evaluation steps themselves run with package-index access disabled and require no API, model, or secrets.

## Run and outputs

```sh
qa/eval_harness/.venv/bin/python -m qa.eval_harness --candidate both --rounds 2 --output /tmp/leitor-rapido-eval-report
```

The requested output directory receives `report.json` and `report.md`, both generated from one report object. `--candidate baseline` and `--candidate degraded` run the same paired evaluation but return that candidate's quality code. `both` returns the baseline quality code; `0` means 24/24 satisfy the oracle, `1` means the baseline has a functional miss, and `2` means infrastructure/input/report failure. In the report, `degraded_exit_code: 1` and `negative_control_proven: true` are the expected control result. Errors remain errors, never abstentions. A known lexical miss on this synthetic set does not disappear just because the control test itself is working.

The harness uses a warm-up call followed by two complete rounds. Functional signatures/hashes must match across rounds. Per-query latency measures lexical lookup after one-time PDF extraction and reports nearest-rank p50/p95 with `n=24`; it is informative and not a CI threshold.

## Oracle and metrics

An answerable case passes only when the lexical result has `found=true`, the exact 1-based page, and its returned snippet/citation contain the frozen literal anchor after Unicode whitespace collapsing; the anchor must also be present on the expected extracted PDF page. A no-evidence case passes only with `found=false` and null page/snippet/citation. Errors, malformed results, and omitted records are not abstentions. Reports keep the 16-answerable, 8-negative, 24-total, and per-stratum denominators separate.

The degraded control mutates fixed IDs: `A-LIT-02` gets the wrong page, `C-LIT-01` is made to abstain, and `A-NEG-LEX-01` gets a false-positive citation. The runner proves each mutation changes a baseline-correct case; an expected control failure is distinct from an infrastructure failure.

## CI

`.github/workflows/eval-harness.yml` requests only `contents: read`. It runs tests and writes the comparison reports under the runner's temporary directory. The report check tolerates baseline quality exit code 0 or 1 but rejects code 2, any execution errors, or a negative control that is not proven. This lets CI verify harness integrity while exposing current lexical misses as explicit metrics; it does not turn known misses into passes or claim semantic improvement. The workflow has no secrets, artifact upload, publishing, or deployment.

## Tutor review and limits

The evaluation rules are: exact page plus supporting anchor, separate negative-case safety metrics, paired IDs/inputs, errors separate from abstentions, latency informational, and lexical-vs-degraded is only a regression sensitivity check—not evidence of AI value. The corpus is a small synthetic regression set, not a statistically representative evaluation.
