# Validation record — v0.3

- `python -m unittest discover -s tests -v`: 46 tests passed.
- Demonstration: one issue, six participant turns across two cycles, revision and fresh review; 17 simulated calls.
- Regression checks cover variable-length exchanges, returning speakers' own positions, complete transcripts in review/revision, reopening the same issue, duplicate review issues, repetition protection, configurable stall patience, missing user input, malformed JSON/references and mid-discussion limits.
- Existing tests cover provider request/response fixtures, routing, cost admission, partial failures, output files and CLI configuration overrides.
- No live paid API calls or empirical answer-quality evaluation were performed.
