# EVAL HARNESS Design

**Spec**: `.specs/features/eval-harness/spec.md`
**Status**: Draft; specification-only assignment.

## Architecture Overview

A pytest-owned temporary fixture builder creates three synthetic PDFs and a stable 24-query manifest. A read-only adapter calls the actual lexical retrieval path from base `97dca53`; a separate deterministic mutation wrapper creates the known degraded candidate. Both receive the same document bytes, queries, extraction configuration, and oracle. The evaluator classifies each case, records timings and errors, then derives JSON and Markdown from a single canonical report object.

```mermaid
graph LR
  F[Temporary synthetic PDFs + 24-query manifest] --> A[Real lexical adapter]
  F --> D[Degraded candidate wrapper]
  A --> O[Shared citation/abstention oracle]
  D --> O
  O --> M[Paired per-case metrics]
  M --> J[JSON report]
  M --> R[Markdown report]
  T[Read-only pytest CI] --> F
```

## Components and Contracts

### Synthetic fixture builder

- **Purpose**: Copy the frozen synthetic PDFs and load query/oracle records into a pytest temporary directory.
- **Future location**: `qa/eval_harness/fixtures.py` plus `qa/eval_harness/fixtures/{queries,oracle,manifest}.json` and `qa/eval_harness/fixtures/pdfs/*.pdf`.
- **Contract**: 3 documents, 24 unique stable IDs, 8 questions per PDF; 16 answerable and 8 absent, with the exact distribution table in the spec. The QA-created files are a synthetic regression corpus and oracle, not a hidden quality holdout. Store stable hashes and expected pages/anchors in the synthetic fixture package. No fixture PDF persists in product data directories.
- **Lifecycle**: Frozen source PDFs/records are versioned under the harness package. Each run copies the three PDFs to pytest temporary storage and removes that directory after success or failure.

### Baseline adapter

- **Purpose**: Invoke the actual lexical retrieval implementation from exact source revision `97dca53` in a process isolated from live app/services.
- **Future location**: `qa/eval_harness/baseline_adapter.py`.
- **Contract**: Execute the unchanged `app.main._find_evidence` and `app.processing.extract_pages` definitions from base revision `97dca53` in a constrained in-memory namespace; do not import the app package, whose module initialization creates product storage directories. Accept a synthetic PDF/query pair and return a normalized result envelope with `found`, 1-based `page`, returned `snippet`, and raw/normalized error state. Record adapter identity, source revision, and pinned source hashes. It must call the real retrieval/extraction definitions; it must not clone or mock their logic.
- **Isolation**: The CI checkout is sparse and contains only `app/main.py`, `app/processing.py`, and the harness package. Verify those two checked-out source files against the frozen SHA-256 hashes of their `97dca53` Git blobs, parse and execute only the relevant lexical/extraction definitions with their required standard/pdfplumber dependencies, and do not fetch full Git history, materialize excluded paths, create app storage, or start the API.

### Degraded candidate

- **Purpose**: Apply deterministic post-baseline mutations to known case IDs as a negative control for the evaluator.
- **Future location**: `qa/eval_harness/degraded.py`.
- **Contract**: At minimum force one wrong page for an answerable case, one false-positive citation for an absent case, and one false abstention for an answerable case. Keep mutation IDs/classes fixed before execution and expose them in the report.

### Oracle and evaluator

- **Purpose**: Compare observed outputs to fixed expected cases and classify success, abstention, and error separately.
- **Future location**: `qa/eval_harness/oracle.py` and `qa/eval_harness/runner.py`.
- **Contract**: For answerable cases require found, exact expected 1-based page, and whitespace-normalized anchor in both returned snippet and extracted expected-page text. For absent cases require no found result and no page/snippet/citation. Exceptions, timeout, malformed output, and omitted IDs are errors, never abstentions. Pair by stable query ID.

### Metrics and reporters

- **Purpose**: Compute per-stratum counts and latency once, then render consistent JSON/Markdown.
- **Future location**: `qa/eval_harness/report.py`.
- **Contract**: Denominators fixed to 16 answerable, 8 absent, 24 total, with each stratum `n`; retain all failed/errored cases. Record elapsed time by query and report p50/p95 in ms with sample count and percentile method. Exclude timing from functional determinism comparison and keep latency non-blocking in initial CI.

### CI workflow

- **Purpose**: Run only the offline harness with minimal permissions.
- **Future location**: a new workflow file under `.github/workflows/` (implementation task must not alter product API/UI or prohibited paths).
- **Contract**: repository permissions read-only, no secrets, no write/publish/deploy action, dependency versions pinned, and test phase completes without network or external services. No CI step writes to tracked product data.

## Error Handling and Exit Codes

| Condition | Classification | Exit code |
| --- | --- | ---: |
| Baseline passes quality oracle | Successful baseline gate | 0 |
| Degraded candidate contains expected detected regressions | Expected negative-control result | 1 |
| Unexpected baseline quality regression | Quality failure | 1 |
| Missing/malformed input, runtime exception, timeout, invalid report, or negative control failing to mutate | Harness/runtime defect | 2 |

The negative-control test itself passes only when its subprocess returns exit code 1 and reports the predetermined regression IDs/classes. Exit code 2 is never accepted as proof that the quality detector works.

## Risks & Concerns

| Concern | Impact | Mitigation |
| --- | --- | --- |
| Existing lexical retrieval may require live application state | Tests could accidentally start services or use a non-isolated path | Resolve adapter from allowed source before coding; prefer pure function or subprocess; fail closed if external service is required |
| PDF extraction can vary by library/version | Anchor/page results may be unstable | Pin project-local dependencies; generate simple fixed text PDFs; record versions/hashes; normalize whitespace only |
| Small synthetic suite can overstate quality | Results could be misrepresented as general PDF quality | Label reports as regression-only; show exact synthetic denominators; no AI/product-quality claim |
| Timing on CI is noisy | p95 can fluctuate | Warm up each candidate, retain per-query timings, report p50/p95 only, no initial latency gate |
| Negative control may create a false appearance of sensitivity | A generic exception could look like detected regression | Require exit code 1 plus explicit fixed IDs and failure classes; reject infrastructure exit code 2 |
| Workflow permission drift | CI may gain write access accidentally | Assert/read review workflow permissions and include only test execution with `contents: read` |

## Technical Decisions

| Decision | Choice | Rationale |
| --- | --- | --- |
| Oracle | Retrieval/citation only; no exact natural-language answer comparison | Avoids grading generation that is out of scope |
| Pairing | Stable query ID and identical hashes/config for both candidates | Prevents comparisons across different inputs |
| Negative cases | Separate denominator and safety counts | Prevents negatives from inflating answerable accuracy |
| Negative control | Deterministic known wrong page, false positive, false abstention | Proves functional defect sensitivity rather than infrastructure failure |
| Latency | Warm-up and repeated complete suite; report p50/p95, initially non-blocking | Informative under variable CI while preserving stability |
| Network | No network/API use during test phase; no secrets | Offline reproducibility and privacy boundary |
