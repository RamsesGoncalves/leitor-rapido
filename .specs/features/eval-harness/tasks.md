# EVAL HARNESS Tasks

## Execution Protocol

This is a planning artifact only; implementation is not authorized by this file. On later implementation, follow `tlc-spec-driven` task gates and make one local atomic commit per task. Never access `data/`, `uploads/`, or `qa/browser-e2e.json`; do not modify product API/UI or `qa/eval.py`.

**Design**: `.specs/features/eval-harness/design.md`
**Status**: Draft

## Test Coverage Matrix

| Code Layer | Required Test Type | Coverage Expectation | Location Pattern | Run Command |
| --- | --- | --- | --- | --- |
| Fixture builder/oracle | unit | Every count, distribution, page, anchor, abstention, error, and cleanup rule in EVAL-01..06 | `qa/eval_harness/tests/test_fixtures_oracle.py` | `python -m pytest -q qa/eval_harness/tests/test_fixtures_oracle.py` |
| Baseline adapter and degraded control | integration | All 24 pairs, same inputs, exact known mutations, exit code 1 distinct from error code 2 | `qa/eval_harness/tests/test_pairing.py` | `python -m pytest -q qa/eval_harness/tests/test_pairing.py` |
| Metrics/reporting | unit + integration | Per-case retention, denominators/strata, p50/p95 sample counts, JSON/Markdown agreement | `qa/eval_harness/tests/test_reports.py` | `python -m pytest -q qa/eval_harness/tests/test_reports.py` |
| CLI and offline CI contract | integration | Repeated deterministic outputs and offline execution; read-only workflow review | `qa/eval_harness/tests/test_cli_offline.py` | `python -m pytest -q qa/eval_harness/tests` |

## Gate Check Commands

| Gate Level | When to Use | Command |
| --- | --- | --- |
| Quick | Oracle, fixture, or report unit task | `python -m pytest -q qa/eval_harness/tests/test_fixtures_oracle.py qa/eval_harness/tests/test_reports.py` |
| Full | Baseline adapter, negative control, CLI/offline integration | `python -m pytest -q qa/eval_harness/tests` |
| Build | Complete harness/workflow | `python -m pytest -q qa/eval_harness/tests` plus workflow permission review; no product build required |

## Execution Plan

### Phase 1: Synthetic cases and oracle

T1 → T2

### Phase 2: Baseline/control and evaluation

T3 → T4 → T5

### Phase 3: Reports and CI

T6 → T7

## Task Breakdown

### T1: Commit the QA-frozen synthetic corpus and oracle

**What**: Version the QA-created three-PDF corpus, 24 stable query records, oracle, manifest, and hashes as fixed harness inputs.
**Where**: `qa/eval_harness/fixtures/`
**Depends on**: None
**Requirement**: EVAL-02, EVAL-03, EVAL-04, EVAL-05
**Done when**: Counts/distribution match spec exactly; QA-reviewed answer anchors and no-citation negatives are frozen; source hashes validate; oracle remains labeled synthetic regression data, not a hidden holdout.
**Tests**: unit
**Gate**: `python -m pytest -q qa/eval_harness/tests/test_fixtures_oracle.py`

### T2: Build temporary PDFs and oracle validation

**What**: Copy the 3 frozen synthetic PDFs to pytest temporary storage and implement result/error classification against the frozen oracle.
**Where**: `qa/eval_harness/fixtures.py`
**Depends on**: T1
**Requirement**: EVAL-01, EVAL-04, EVAL-05, EVAL-06
**Done when**: 3 PDFs/24 query records are verified; expected 1-based page and normalized anchor checks pass; no-evidence abstention requires no citation; exceptions/timeout/malformed/missing output are errors; temp files clean up on pass and failure.
**Tests**: unit
**Gate**: `python -m pytest -q qa/eval_harness/tests/test_fixtures_oracle.py`

### T3: Connect isolated real lexical baseline

**What**: Add a read-only adapter that calls the actual lexical retrieval code at the frozen project revision without changing product code or starting external services.
**Where**: `qa/eval_harness/baseline_adapter.py`
**Depends on**: T2
**Requirement**: PAIR-01, PAIR-02
**Done when**: Adapter identity/revision are recorded; all 24 cases invoke the real implementation; output envelope is normalized; fixture hashes and query order are identical across repetitions; no network/credentials are used.
**Tests**: integration
**Gate**: `python -m pytest -q qa/eval_harness/tests/test_pairing.py`

### T4: Add deterministic degraded candidate

**What**: Add fixed mutations for a wrong page, a false-positive citation, and an unsupported abstention on predetermined IDs.
**Where**: `qa/eval_harness/degraded.py`
**Depends on**: T3
**Requirement**: PAIR-03, PAIR-04, PAIR-05
**Done when**: Baseline quality gate returns 0; degraded gate returns 1 with all three expected IDs/classes; malformed execution returns 2 and cannot satisfy negative-control proof.
**Tests**: integration
**Gate**: `python -m pytest -q qa/eval_harness/tests/test_pairing.py`

### T5: Add paired per-case comparison and error accounting

**What**: Pair baseline and degraded outcomes by stable query ID and emit complete case-level regression classifications.
**Where**: `qa/eval_harness/runner.py`
**Depends on**: T3, T4
**Requirement**: PAIR-02, PAIR-06, REPORT-01, REPORT-03, REPORT-04
**Done when**: Each candidate has 24 rows; missing/error rows remain in denominators; answerable and no-evidence metrics are separate; each per-stratum count names `n`.
**Tests**: integration
**Gate**: `python -m pytest -q qa/eval_harness/tests/test_pairing.py`

### T6: Produce JSON/Markdown metrics and latency

**What**: Build JSON and Markdown outputs from a shared report model with per-case detail, metrics, hashes, and p50/p95 latency.
**Where**: `qa/eval_harness/report.py`
**Depends on**: T5
**Requirement**: REPORT-01, REPORT-02, REPORT-03, REPORT-04, REPORT-05, REPORT-06
**Done when**: Both reports reconcile for all candidates/strata; p50/p95 use documented method and show sample count; errors/missing cases are visible; latency is informational; invalid/missing report returns 2.
**Tests**: unit + integration
**Gate**: `python -m pytest -q qa/eval_harness/tests/test_reports.py`

### T7: Add reproducible CLI and read-only offline CI workflow

**What**: Provide a reproducible pytest/CLI entry and minimal read-only CI workflow that runs only the harness suite.
**Where**: `.github/workflows/eval-harness.yml`
**Depends on**: T6
**Requirement**: CI-01, CI-02, CI-03, CI-04, CI-05
**Done when**: Two clean runs match functional outputs and hashes; tests run without network/external credentials; workflow uses read-only repository permissions and no secrets or write steps; no prohibited/product paths are modified; reports state lexical-only scope.
**Tests**: integration
**Gate**: `python -m pytest -q qa/eval_harness/tests` plus workflow permission review

## Phase Execution Map

```text
T1 -> T2
T2 -> T3 -> T4
T3 -> T5
T4 -> T5
T5 -> T6 -> T7
```

## Dependency Cross-Check

| Task | Depends on | Diagram | Result |
| --- | --- | --- | --- |
| T1 | None | None | Match |
| T2 | T1 | T1→T2 | Match |
| T3 | T2 | T2→T3 | Match |
| T4 | T3 | T3→T4 | Match |
| T5 | T3,T4 | T3→T5 and T4→T5 | Match |
| T6 | T5 | T5→T6 | Match |
| T7 | T6 | T6→T7 | Match |

## Test Co-location Check

| Task | Layer | Matrix requires | Task tests | Result |
| --- | --- | --- | --- | --- |
| T1 | Case manifest/oracle | unit | unit | Match |
| T2 | Fixture builder/oracle | unit | unit | Match |
| T3 | Baseline adapter | integration | integration | Match |
| T4 | Degraded candidate | integration | integration | Match |
| T5 | Paired runner/accounting | integration | integration | Match |
| T6 | Metrics/reporting | unit + integration | unit + integration | Match |
| T7 | CLI/offline workflow | integration | integration | Match |
