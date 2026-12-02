---
title: Testing (tests/, worker/tests/, backend/tests/)
type: code
sources: [code]
updated: 2026-12-02
---

# Testing

The platform has unit tests for the worker and backend, an API suite that runs real
jobs through an isolated copy of the stack, and a 12-user browser simulation of the
whole website. How to run each is in [TESTING.md](../../TESTING.md).

## Unit tests

| Suite | Runs in | Covers |
|---|---|---|
| [worker/tests/test_pipeline.py](../../worker/tests/test_pipeline.py) (30 tests) | worker image, via [tests/run_unit_tests.sh](../../tests/run_unit_tests.sh) | sample count, SNP overlap with real PLINK, allele harmonization classes, ID-labeling detection, position-based relabel and monomorphic-allele fill, results table and consensus, job log, missing rates, `run_infer` against a fake `infer.sh` (arguments, quality-check stop, missing outputs, thread cap) |
| [backend/tests/](../../backend/tests/) | backend image, via [tests/run_backend_unit_tests.sh](../../tests/run_backend_unit_tests.sh) | AES-256 zip opens only with the right password; the worker's table mirror only uses columns the backend model has |

Both run in Docker because the host's `python3` is 3.9 and the code needs 3.10+.

## API suite: `tests/run_all.sh`

Own compose project (`dietnet-test`, backend :18000, MailHog :18025, data in
`tests/.volumes-test/`; `TEST_PROJECT`/`TEST_API_PORT`/`TEST_MAIL_PORT` override),
so it never touches the `dietnetwork` stack.

| Check | What it proves |
|---|---|
| stack-startup, unit tests | images build, migrations apply, backend healthy; both unit suites |
| preflight positive | 2,504-sample 1KGP control passes the quality check and runs all 15 models, overlap 229,986/229,986 |
| 2a / 2b / 2e | low overlap rejected; swapped alleles rejected; rsID-labelled IDs relabelled and run |
| result-outputs | encrypted zip, results table columns and vote counts against the per-model predictions, plots, no scratch, job log |
| 2c / 2d | sample cap and upload size cap (limits lowered temporarily) |
| usage-stats | `sample_count` and [usage statistics](usage-statistics.md), including after the 30-day purge; runs last |

## Browser simulation: `tests/e2e/run.sh`

12 users in headless Chromium through Caddy + TLS; 18 jobs (user1 submits 3; user4, user8,
user11 and user12 submit 2, each as soon as the previous one ends). Formats: PLINK
(picked together, dropped, one by one), VCF, VCF.gz, bgen; user6 has numeric sample IDs;
user12 is rejected for low overlap. Checked per job: browser flow, Postgres rows,
exact MailHog email counts, at most 9 jobs at once in first-come-first-served order,
each zip (own 50 samples, 4 plots), dashboards, usage report. Simulated users log in
again if the session ends. Report: `tests/e2e/.work/out/report.md`.

## Latest results

| Date | Suite | Result |
|---|---|---|
| 2026-12-01 | Browser simulation, real 1KGP partition, numeric-ID user | 181/181 |
| 2026-11-24 | Browser simulation, real 1KGP partition | 181/181 |

## See also
- [Worker pipeline](worker-pipeline.md)
- [Usage statistics](usage-statistics.md)
- [Deployment](deployment.md)
