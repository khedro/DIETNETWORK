---
title: Repository docs (README, DEPLOYMENT, TESTING, DATABASE)
type: source
sources: [code]
updated: 2026-12-02
---

# Repository docs

Four prose documents in the repo. Useful context, but code and paper win when
they disagree; see [paper vs code](../analysis/paper-vs-code.md).

## [README.md](../../README.md)
- Describes the model (24 1KGP populations, 15-model ensemble, Zenodo record 16943452).
- Installation: Python 3.11.5, `Dietnet_inference/dietnet_infer_python3115_requirements.txt`, PLINK 1.9.
- Inference input: PLINK .bed/.bim/.fam on GRCh38, ideally with >10%-missing SNPs removed.
- Documents `infer.sh`'s 7-argument usage, the `1KGP/` reference it needs, the
  quality check and the output files ([inference pipeline](../code/inference-pipeline.md)).
- Documents the training preparation CLIs: `create_dataset.py`, `partition_data.py`,
  `compute_input_features_statistics.py`, `generate_embedding.py`
  ([training pipeline](../code/training-pipeline.md)).
- Ends with a "Web platform" section: the containers, which folder does what, one job
  start to finish, and how to run and test it ([web platform](../code/web-platform.md)).
- **Still open:** it links the bioRxiv preprint rather than the AJHG paper, also
  inherited from upstream. See [paper vs code](../analysis/paper-vs-code.md#docs-vs-code).

## [DEPLOYMENT.md](../../DEPLOYMENT.md)
Operator guide for what was built: the layout (`backend/`, `worker/`, `frontend/`,
`infra/`, `ops/`), the three compose modes (dev, local-test/ICM, Arbutus),
how the platform calls `infer.sh`, the Pulumi config/secrets table, concurrency and
restarts, and open items for the PI. The original design brief (`deployPlan.md`) was
removed on 2026-12-02; the governance rules it set (PIPEDA / Quebec Law 25, 30-day
deletion, REB sign-off) are in DEPLOYMENT.md's open items and the
[web platform](../code/web-platform.md#security-and-governance) page.
See [web platform](../code/web-platform.md) and [deployment](../code/deployment.md).

## [TESTING.md](../../TESTING.md)
How to run the four test entry points (worker and backend unit tests, the API suite
`tests/run_all.sh`, the 12-user browser simulation `tests/e2e/run.sh`) and what each
checks. Rewritten 2026-12-02 ([testing](../code/testing.md)).

## [DATABASE.md](../../DATABASE.md)
How `backend/app/models.py` (async), `worker/worker/db.py` (a hand-kept sync mirror)
and Alembic migrations relate, plus the full schema. Ingested 2026-10-30. Key points:
`alembic upgrade head` runs on every backend boot; the worker's mirror must be
updated by hand when `users` or `jobs` change (two past incidents came from drift; a
unit test now catches a missing column);
the `jobs` table now documents `sample_count` and points at
[usage statistics](../code/usage-statistics.md).

## See also
- [Publication](publication.md)
- [Overview](../overview.md)
