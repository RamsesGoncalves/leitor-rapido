# EVAL HARNESS Specification

## Problem Statement

The project needs a small, offline regression harness that checks the existing lexical PDF retrieval path against a fixed synthetic oracle and proves the harness detects known regressions. It must report retrieval/citation, abstention, execution errors, per-stratum counts, and latency without changing product API/UI or presenting lexical-versus-lexical comparison as evidence of AI value.

## Tutor Opinion Link

Use an exact page and supporting anchor, paired evaluation on the same input, and separate metrics for queries without evidence.

Adopted decisions: use a 1-based page oracle plus a normalized supporting anchor; count abstention only when no citations are returned; report runtime errors separately; pair both candidates on the same 24 IDs and inputs; keep unanswerable cases as a separate safety denominator; require the degraded control to trigger known failures; keep latency informative and initially non-blocking; make no AI or product-quality gain claim from lexical versus degraded lexical retrieval.

## Goals

- Define a reproducible offline pytest harness over three temporary synthetic PDFs and 24 fixed queries (16 answerable, 8 without evidence), with every query assigned to exactly one PDF.
- Compare the real lexical retrieval path at base commit `97dca53` with a deliberately degraded candidate using identical inputs and an explicit paired oracle.
- Verify correct page/evidence, abstention, errors, and known regression detection with explicit denominators and strata.
- Emit matching JSON and Markdown reports with artifact hashes, per-case outcomes, aggregate counts, and p50/p95 latency.
- Keep CI read-only and leave product API/UI, `qa/eval.py`, and excluded data untouched.

## Out of Scope

| Item | Reason |
| --- | --- |
| Semantic/embedding models, LLMs, or claims of AI quality | This evaluates a lexical baseline and a negative control only |
| Changes to product API/UI, `qa/eval.py`, or runtime behavior | Harness-only scope |
| Reading, copying, materializing, or committing `data/`, `uploads/`, or `qa/browser-e2e.json` | Explicitly prohibited |
| Real/customer PDFs, network calls, credentials, paid APIs, or external services | Synthetic and offline scope |
| Product-answer generation quality or human productivity measurement | No generation or human study is defined |
| Hard latency regression gate on shared/variable CI hardware | Initially report latency only to avoid flaky gates |

## Assumptions & Open Questions

| Assumption / decision | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Baseline identity | Treat the actual lexical retrieval implementation present at base `97dca53` as the baseline; record exact implementation commit and adapter path in the future harness manifest | Path/branch were explicitly confirmed; implementation must call the real path, not copy its algorithm | Yes, user assignment |
| Isolation adapter | During implementation, inspect only allowed source/config outside excluded paths and prefer a direct import of the existing lexical function; use a subprocess adapter if direct invocation would start the app or contact services. Do not change product code | Keeps test isolated without guessing the code interface in this spec-only task | Yes, user assignment |
| PDF fixture creation | Generate three deterministic PDF byte streams in pytest temporary directories from synthetic source text using project-local pinned dependencies or a minimal local fixture helper | PDFs must not be committed or written to product data directories | Yes, user assignment |
| Answer text scoring | Score retrieval and citation, not exact natural-language answer wording | Tutor recommends separating retrieval/citation from generation; no generator is in scope | Yes, Tutor opinion |
| Error classification | An exception, timeout, malformed result, or missing per-case output is an execution error, never an abstention | Preserves honest denominators | Yes, Tutor opinion |
| Latency gate | Collect and report p50/p95 but do not fail CI on latency until repeated measurements on a stable runner establish a generous budget | Avoids flaky single-sample timing | Yes, Tutor opinion |

**Open questions:** none. The specific callable for the baseline is intentionally left for implementation-time inspection of permitted files; it does not change the product/API contract or these criteria.

## User Stories

### P1: Reproducible synthetic corpus and oracle

**User Story**: As a maintainer, I want a fixed synthetic corpus and explicit oracle so that retrieval regressions are reproducible without user data.

**Acceptance Criteria**

1. EVAL-01: WHEN the harness starts THEN it SHALL create exactly 3 synthetic PDFs in a temporary directory and SHALL remove that directory after the run, including on failure.
2. EVAL-02: The harness SHALL evaluate exactly 24 stable query IDs distributed 8 per PDF: 16 answerable queries (6 literal, 6 paraphrase, 4 supported lexical-overlap) and 8 no-evidence queries (5 related-topic, 3 misleading lexical-overlap), matching the frozen QA corpus.
3. EVAL-03: The fixture manifest SHALL identify each synthetic PDF, query, stratum, expected outcome, expected 1-based page and supporting anchor where applicable, and stable content hash; no PDF fixture SHALL be stored in `data/` or `uploads/`.
4. EVAL-04: WHEN an answerable case is evaluated THEN the oracle SHALL require `found=true`, the exact expected 1-based page, and a returned supporting snippet containing the expected anchor after documented whitespace normalization; the anchor SHALL also occur in the extracted text of that expected page.
5. EVAL-05: WHEN a no-evidence case is evaluated THEN the oracle SHALL require `found=false` and no page or citation snippet; the evaluator SHALL record this as a correct abstention only when all these conditions hold.
6. EVAL-06: IF evaluation raises, times out, returns malformed output, or omits a query result THEN the harness SHALL record an execution error distinct from abstention and SHALL retain the case in the applicable denominator.

**Independent Test**: Run the harness twice from a clean temporary workspace and verify the same 3 PDF hashes, 24 query IDs, labels, oracle outcomes, and functional output fields; verify temporary files are cleaned on success and injected failure.

### P1: Paired baseline and negative control

**User Story**: As a maintainer, I want the real baseline and a deliberately degraded control run on the same cases so that the harness demonstrates sensitivity to known regressions.

**Acceptance Criteria**

1. PAIR-01: The harness SHALL invoke the real lexical retrieval implementation identified at base `97dca53` through an isolated adapter and SHALL record its code revision and adapter identity; it SHALL NOT substitute a copied/mock lexical implementation for the baseline.
2. PAIR-02: WHEN the baseline and degraded candidate run THEN both SHALL receive identical PDF bytes/hashes, query IDs/order, extraction settings, and oracle, and the report SHALL preserve one paired result row per query and candidate.
3. PAIR-03: The degraded control SHALL deterministically inject at least one wrong-page citation on an answerable case, one false-positive citation on a no-evidence case, and one unsupported abstention on an answerable case; target IDs SHALL be fixed before execution.
4. PAIR-04: WHEN the baseline satisfies the functional oracle THEN its quality gate SHALL return exit code 0; WHEN the degraded control runs THEN the harness SHALL return quality-regression exit code 1 and list all three predetermined regression IDs and failure classes.
5. PAIR-05: IF the degraded control returns exit code 0, lacks a predetermined failure, or fails only because of an infrastructure/runtime error THEN the negative-control gate SHALL fail as a harness defect; infrastructure/runtime errors SHALL use a distinct exit code 2.
6. PAIR-06: The report SHALL identify regressions and improvements by query ID and candidate pair; no aggregate score SHALL hide an individual wrong citation, false positive, or false abstention.

**Independent Test**: Run baseline and degraded candidate on the same frozen fixture; assert baseline code 0, control code 1, three expected IDs/classifications, and no infrastructure error. Change a control mutation in an isolated test copy and prove the detector fails if the expected regression is no longer injected.

### P1: Metrics and reports

**User Story**: As a reviewer, I want per-stratum metrics and machine/human-readable reports so that safety outcomes and execution failures remain visible.

**Acceptance Criteria**

1. REPORT-01: The JSON report SHALL include all 24 IDs for each candidate, per-query raw result, expected/observed page, anchor result, abstention/error classification, elapsed milliseconds, method/revision, and input hashes.
2. REPORT-02: The Markdown report SHALL be derived from the same run data as JSON and SHALL show per-candidate and per-stratum counts with numerator and denominator.
3. REPORT-03: The harness SHALL report answerable retrieval correctness, exact-page correctness, supporting-anchor correctness, false abstentions, no-evidence correct abstentions, no-evidence false positives, execution errors, and completed/attempted case counts separately; unanswerable cases SHALL NOT inflate answerable retrieval accuracy.
4. REPORT-04: Each count SHALL use explicit denominators: 16 answerable for retrieval/page/anchor metrics; 8 no-evidence for correct-abstention/false-positive metrics; 24 total per candidate for execution/error/coverage metrics; and per-stratum `n` for all stratified values.
5. REPORT-05: The harness SHALL collect latency per query and report p50 and p95 in milliseconds per candidate, with sample count and percentile convention; latency SHALL be informational and SHALL NOT fail CI in this pilot.
6. REPORT-06: The harness SHALL write JSON and Markdown beneath the caller-provided output directory and SHALL fail with exit code 2 if either report is missing, invalid, or internally inconsistent.

**Independent Test**: Parse JSON and Markdown from the same run; reconcile every numerator/denominator and query count; verify p50/p95 sample counts and paired rows; ensure missing cases are visible as errors rather than disappearing.

### P1: Offline deterministic CI gate

**User Story**: As a maintainer, I want a read-only offline CI check so that this harness can guard regressions without touching product state or external services.

**Acceptance Criteria**

1. CI-01: WHEN the pytest suite runs THEN it SHALL use only local synthetic fixtures and pinned project-local dependencies and SHALL complete with network access and external credentials unavailable.
2. CI-02: Two clean runs with the same code and inputs SHALL produce identical PDF/query hashes and functional outcomes; timing values MAY differ and SHALL be excluded from functional equality checks.
3. CI-03: The CI workflow SHALL request read-only repository permissions, use no secrets, avoid write-capable publish/deploy steps, and SHALL run only the harness tests and report consistency checks.
4. CI-04: The harness SHALL NOT modify product API/UI files, `qa/eval.py`, or any path under `data/`, `uploads/`, or `qa/browser-e2e.json`.
5. CI-05: The harness SHALL identify itself and its reports as an offline lexical regression suite, not an AI/semantic evaluation or estimate of performance on user PDFs.

**Independent Test**: Run pytest with external services/credentials unavailable; compare two run manifests after removing timing fields; inspect workflow permissions and changed-path scope; confirm report labeling states the lexical-only limitation.

## Fixed Query Distribution

| PDF | Answerable literal | Answerable paraphrase | Answerable lexical-overlap with evidence | No-evidence related-topic | No-evidence lexical trap | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `synthetic-a` (Alba) | 2 | 2 | 2 | 1 | 1 | 8 |
| `synthetic-b` (Brisa) | 2 | 2 | 1 | 2 | 1 | 8 |
| `synthetic-c` (Cedar) | 2 | 2 | 1 | 2 | 1 | 8 |
| **Total** | **6** | **6** | **4** | **5** | **3** | **24** |

## Error and Exit Contract

- `0`: baseline functional gate passes (or standalone report generation succeeds without an asserted candidate gate).
- `1`: candidate quality gate fails with detected functional regressions; this is the expected result for the negative control.
- `2`: harness/runtime/input/report error, distinct from quality failure and never counted as abstention.

## Requirement Traceability

| Requirement ID | Story | Phase | Status |
| --- | --- | --- | --- |
| EVAL-01 | P1 Synthetic corpus and oracle | Tasks | Pending |
| EVAL-02 | P1 Synthetic corpus and oracle | Tasks | Pending |
| EVAL-03 | P1 Synthetic corpus and oracle | Tasks | Pending |
| EVAL-04 | P1 Synthetic corpus and oracle | Tasks | Pending |
| EVAL-05 | P1 Synthetic corpus and oracle | Tasks | Pending |
| EVAL-06 | P1 Synthetic corpus and oracle | Tasks | Pending |
| PAIR-01 | P1 Paired comparison | Tasks | Pending |
| PAIR-02 | P1 Paired comparison | Tasks | Pending |
| PAIR-03 | P1 Paired comparison | Tasks | Pending |
| PAIR-04 | P1 Paired comparison | Tasks | Pending |
| PAIR-05 | P1 Paired comparison | Tasks | Pending |
| PAIR-06 | P1 Paired comparison | Tasks | Pending |
| REPORT-01 | P1 Metrics and reports | Tasks | Pending |
| REPORT-02 | P1 Metrics and reports | Tasks | Pending |
| REPORT-03 | P1 Metrics and reports | Tasks | Pending |
| REPORT-04 | P1 Metrics and reports | Tasks | Pending |
| REPORT-05 | P1 Metrics and reports | Tasks | Pending |
| REPORT-06 | P1 Metrics and reports | Tasks | Pending |
| CI-01 | P1 Offline deterministic CI | Tasks | Pending |
| CI-02 | P1 Offline deterministic CI | Tasks | Pending |
| CI-03 | P1 Offline deterministic CI | Tasks | Pending |
| CI-04 | P1 Offline deterministic CI | Tasks | Pending |
| CI-05 | P1 Offline deterministic CI | Tasks | Pending |

**Coverage:** 23 requirements, all mapped to design and planned task coverage.
