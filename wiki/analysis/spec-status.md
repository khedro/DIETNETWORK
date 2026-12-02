---
title: specifications.docx — implementation status
type: analysis
sources: [code]
updated: 2026-12-02
---

# specifications.docx: what's done, what isn't

Status of each item in [specifications.docx](../../docs/specifications.docx) (team spec,
in French; raw source, immutable), rechecked against `webPlatform` on 2026-12-02
(earlier passes 2026-10-01 and 2026-10-30). ✅ done · 🟡 partial / differs from spec · ❌ not done.
Items marked *(since 10-30)* changed status in this pass, mostly through Camille's
quality check and plots in `infer.sh` (HussinLab PR #2).

## Flux utilisateur (user flow)

| Spec item | Status | Evidence / gap |
|---|---|---|
| Account tied to an email address | ✅ | Signup with email verification, argon2id, CAPTCHA (`backend/app/routers/auth.py`) |
| Upload VCF, PLINK, bgen (?) | ✅ | `.vcf/.vcf.gz`, `.bed+.bim+.fam`, `.bgen+.sample` ([uploads.py](../../backend/app/routers/uploads.py)); the homepage lists all three |
| Download a zip of final results | ✅ | `POST /jobs/{id}/download` with a password ([jobs.py](../../backend/app/routers/jobs.py)) |
| Keep data 30 days (results only) | 🟡 | Raw deleted right after **success**. A **failed** job keeps its raw upload until the 30-day sweep ([tasks.py](../../worker/worker/tasks.py) `_delete_raw` only on success) |
| Improve UI for FCFS | 🟡 | Queue position on the job page, plus "job started" / "ready" / "failed" emails. No ETA or global queue view |
| Multiple users | ✅ | Per-user data dirs; jobs only visible to their owner (404 otherwise) |
| Resources: max 1 GB per user | 🟡 | 1 GB is per **upload** (combined files), not a per-user quota. *(since 10-01)* Each user is now limited to one queued or running job (`409`), which caps per-user disk use in practice |
| Resources: use the Diet Network .bim for extraction | ✅ | Pre-flight `--extract dietnet_snps.txt`; `dummy.bim` for relabelling and allele checks |
| Queue jobs when several users submit | ✅ | Celery/Redis FCFS queue, up to `CELERY_WORKER_CONCURRENCY` = 9 at once |
| Simultaneous uploads (not handled, 50 GB?) | ✅ as decided | No global cap by design; each user can have only one queued or running job (enforced by a unique index) |

## Traitement des données (processing)

| Spec item | Status | Evidence / gap |
|---|---|---|
| Input VCF or PLINK on GRCh38 | ✅ | Plus bgen. GRCh38 is stated in the UI but cannot be verified |
| Extract genotypes in the Diet Network overlap | ✅ | `infer.sh` + pre-flight overlap check (≥ 1,000 SNPs) |
| *Camille:* rebuild the ID column from chr+pos | ✅ *(since 10-01)* | `relabel_snp_ids` rewrites every ID to the panel's `chr:pos:ref:alt` by chromosome + position before the checks ([worker pipeline](../code/worker-pipeline.md)) |
| Handle allele flips | 🟡 | Detected and the job **rejected** above 5% (`check_allele_harmonization`). Not corrected |
| Handle allele mismatches | 🟡 | Counted and reported in the job log, but the `mismatched` class (non-complementary alleles) is **not** counted toward the 5% threshold; those SNPs pass through |
| Per-sample missing rate (reported in the results table) | ✅ *(since 10-01)* | `plink --missing` over the overlapping SNPs (`compute_sample_missing_rates`); a column of the results table |
| Statistics against 1KGP | ✅ *(since 10-30)* | `infer.sh` scores the 15 models on each one's held-out 1KGP fold with only the overlapping SNPs; mean continent accuracy < 95 % stops the job ([inference pipeline](../code/inference-pipeline.md), stage 4) |
| 1KGP Diet Network HDF5 kept on the server | ✅ *(since 10-30)* | Baked into the worker image from Zenodo's training archive, with a labels file and the training fold partition (`ops/dietnet_1kgp/`) |
| Inference on overlap SNPs | ✅ | `run_infer` → `infer.sh` |
| …report continental performance in the log and per-population confusion matrix | 🟡 *(since 10-30)* | Mean and per-model continent and population accuracy are in the job log. No confusion matrix |

## Résultats finaux (final results)

| Spec item | Status | Evidence / gap |
|---|---|---|
| Zip with the result files | ✅ | Everything in `results/`: results table, job log, `infer.sh`'s predictions tables, SNP lists, 2 bar plots, 2 PCA plots (a few MB; the HDF5 and per-model `.npz` are no longer kept) |
| Zip encrypted with a password | ✅ *(since 10-01)* | AES-256 via pyzipper, password chosen at download and never stored ([results_zip.py](../../backend/app/results_zip.py)). Opens in 7-Zip, not Windows Explorer |
| **Log file:** total SNPs and overlap (by position and alleles?) | ✅ *(since 10-01)* | `result_job_log.txt`: SNPs after QC, overlap by position, by ID and by alleles, relabelling and harmonization counts, `infer.sh` output |
| **Log file:** 1KGP accuracy (continental?) | ✅ *(since 10-30)* | Mean continent and population accuracy on 1KGP, with only the overlapping SNPs |
| SNP lists in / not in the overlap | ✅ | `*_included_snps.txt`, `*_excluded_snps.txt` |
| **Predictions table** (sample, missing rate, continent consensus, population consensus, counts per continent and per population) | ✅ *(since 10-01)* | `result_results_table.tsv`, columns in the spec's order; same rows in `GET /jobs/{id}`. **Not shown in the UI**: the job page shows overlap and the download only |
| Consensus threshold 12/15 (80%), NA below | 🟡 | The platform's results table uses 12/15 for both (`CONSENSUS_THRESHOLD`); `infer.sh`'s `*_predictions.txt` uses 14/15 for the continent |

## Figures

| Spec item | Status |
|---|---|
| Confusion matrix on 1KGP | ❌ |
| Bar plot of 15-model predictions per user sample | ✅ *(since 10-30)* `*_barplot_population.png`, `*_barplot_continent.png` |
| PCA of last hidden layer for 1KGP, projecting user samples | ✅ *(since 10-30)* `hidden_layer_pca.py`: PCA fitted on 1KGP with the overlapping SNPs, user samples projected. The spec's question about the effect of missingness is still open; see [latent representations](../concepts/latent-representations.md) and [missing-SNP handling](../concepts/missing-snp-handling.md) |

## Outside the spec, added since

- [Usage statistics](../code/usage-statistics.md) for grant and Alliance resource
  requests (team request, not in specifications.docx).

## Suggested order for the remaining work

1. **Show the results table and plots on the job page.** They are only in the zip;
   the table is also in `GET /jobs/{id}`.
2. **One continent cut-off** (12/15 or 14/15) for both result files.
3. **Delete the raw upload of failed jobs** right away, to match the 30-day spec.
4. Decide on **`mismatched` alleles** and whether to correct flips instead of rejecting.
5. **Confusion matrix on 1KGP**, from the quality check's per-fold predictions.

## See also
- [Worker pipeline](../code/worker-pipeline.md)
- [Web platform](../code/web-platform.md)
- [Usage statistics](../code/usage-statistics.md)
- [15-model ensemble](../concepts/ensemble.md)
