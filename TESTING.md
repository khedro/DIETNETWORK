# Testing the web platform

Four test entry points, from fastest to most complete. All Docker runs use
their own compose project and ports, so they never touch a running deployment.
Test data comes from the 1000 Genomes trio in `dataTest/` (not in git).

| Command | What it runs | Time |
|---|---|---|
| `tests/run_unit_tests.sh [image]` | `worker/tests/` in the worker image: pre-flight checks (sample count, SNP overlap, allele harmonization, SNP ID relabeling), results table and job log, missing rates, `run_infer` against a fake `infer.sh` (arguments, quality-check stop, missing outputs, thread cap) | seconds |
| `tests/run_backend_unit_tests.sh [image]` | `backend/tests/` in the backend image: the encrypted results zip, and that the worker's table mirror matches the backend models | seconds |
| `tests/run_all.sh [--keep]` | API checks on an isolated stack (project `dietnet-test`, ports 18000/18025) | ~15 min |
| `tests/e2e/run.sh [--keep]` | 12 simulated users in headless Chromium through the real website (Caddy + TLS) | ~10–30 min |

`run_all.sh` takes `TEST_PROJECT`, `TEST_API_PORT` and `TEST_MAIL_PORT`, and
`tests/e2e/run.sh` takes `E2E_PROJECT`, to run a second copy next to an
existing one.

## `tests/run_all.sh`: API checks

Generates fixtures from `dataTest/` (`tests/fixtures/generate_fixtures.py`),
builds the images, runs both unit-test suites, then drives the API directly
(sign-up, email link from MailHog, login, upload, poll, download):

| Check | Expect |
|---|---|
| Positive control (2,504 samples, full panel) | job `done`, overlap 229,986/229,986 |
| 2a: 400 SNPs | rejected: "Only 400 of 229986 … SNPs were found" |
| 2b: every A1/A2 swapped | rejected: allele coding doesn't match the panel |
| 2c: `MAX_SAMPLES` lowered to 2000 | rejected: too many samples |
| 2d: `MAX_UPLOAD_MB` lowered to 5 | upload refused with `413` |
| 2e: rsID SNP names | relabeled by position, job `done` |
| Admin API (`admin_check.py`) | admin login and logout, admin and researcher sessions kept apart, dashboard numbers match the tables, filters and search, hidden columns never sent, unknown table/sort/filter refused, logins in `audit_log` |
| Result outputs (`results_outputs_check.py`) | zip is AES-256, wrong password refused; results table columns and vote counts match the per-model predictions; plots are PNGs; no scratch files |
| Usage statistics (`usage_stats_check.sh`) | `sample_count` recorded and kept after the 30-day purge; `ops/usage_stats.sql` totals match direct counts |

## `tests/e2e/run.sh`: browser simulation

`make_data.py` builds one 50-sample upload per user (PLINK picked together,
dropped, or one by one; VCF; VCF.gz; bgen; user6 with numeric sample IDs;
user12 with too few SNPs). `simulate.cjs` runs the 12 users at once; five of
them upload again as soon as their previous job ends (18 jobs in all).
`analyze.py` checks, per job:

- the browser flow, the job outcome, and the "job in progress" refusal (409);
- Postgres: users verified, job rows, timestamps, sample counts, raw upload deleted;
- MailHog: exactly one verification email, plus one started and one final email per job;
- queueing: at most 9 jobs at once, first come first served, queued jobs start as soon as a slot frees;
- each zip: AES-256, exactly the user's own 50 samples, the 4 plots, no scratch;
- dashboards, and the usage report totals.

The report is written to `tests/e2e/.work/out/report.md`.
