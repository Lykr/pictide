# Candidate smoke checks

[简体中文](../../../docs/zh-CN/tests/candidate/README.md)

[Test groups](../../../docs/dev/testing.md) · [Corpus tools](../../../docs/dev/corpus.md#verification-and-historical-records)

The focused candidate cases cover general/rating and frequency filtering, PMI and support thresholds, bounded continuous changes, offline import, library management (`test_candidate_libraries.py`), read queries (`test_candidate_read_queries.py`), blocked keywords (`test_blocked_keywords_http.py`), tag types (`test_tag_types.py`), and high-anchor quorum relaxation (`test_high_anchor_richness.py`). They use temporary SQLite databases and neutral tags; integration uses a simulated image service rather than real GPU work.

From the repository root, run the relevant module:

```shell
python -m unittest tests.backend.candidate.test_cooccurrence -v
python -m unittest tests.backend.candidate.test_cooccurrence_integration -v
```

Offline processing checks need the [corpus environment](../../../docs/dev/corpus.md#files-and-preparation). Keep browser and full-dataset verification material under `dev/verification/`, and distinguish simulated results from real image-generation evidence.
