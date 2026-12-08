# Synthetic PDF evaluation fixtures v1

All PDFs and questions here were created for this harness; none are user documents. The PDFs each have two pages and are frozen with the questions and oracle before implementation. The case input file contains no expected pages, anchors, or factual answer strings. Expected outcomes are isolated in `oracle.json` (mode 0600; ignored by Git). Unix mode is an accidental-disclosure guard, not strong isolation when authors share the same account. Do not expose oracle entries until methods/configuration are frozen.

## Contents

- `pdfs/alba.pdf`, `pdfs/brisa.pdf`, `pdfs/cedar.pdf`: three synthetic PDFs.
- `queries.json`: 24 inputs, eight per document, with IDs and public strata.
- `oracle.json`: per-ID expected found/citation or abstention, including a literal supporting anchor for each answerable case.
- `manifest.json`: versions, counts, distribution, strata, contract/normalization and hashes.
- `SHA256SUMS`: integrity checks for each artifact.

## Frozen design

16 answerable cases (6 literal, 6 paraphrase, 4 supported lexical-overlap) and 8 no-evidence cases (5 related-topic, 3 misleading lexical-overlap). Distribution is Alba 6/2, Brisa 5/3, Cedar 5/3. Every positive has a 1-based page and an exact anchor present in the canonical synthetic page text used to generate the PDF. Negative expected citations are null; expected abstention is the contract literal. Runtime errors are not abstentions. Whitespace runs may be collapsed before literal anchor comparison; do not fuzzy-match anchors.

The fixture tests recovery/citation/abstention only. Do not score answer paraphrase quality from exact answer-string equality. Negative controls are safety checks and must not be mixed into positive retrieval accuracy. Hashes detect fixture drift; changes require a new version and review before implementation/tuning.
