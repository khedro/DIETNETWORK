---
title: 15-model ensemble
type: concept
sources: [paper, code]
updated: 2026-12-02
---

# 15-model ensemble

Released predictions come from 15 models: 5 cross-validation folds × 3 repeats
with different random seeds (Paper p.1463, 1466). There is no averaging of
probabilities. Each model votes, and the output lists all 15 labels plus a tally.

## Why 15 labels instead of one

The paper uses disagreement between models as a rough uncertainty signal, since the
model has no built-in confidence estimate (Paper p.1473). Figures 1C/D, 2A/B and 3A
plot all 15 labels per individual. Mixed votes flag admixed individuals or people
from unrepresented populations.

## Files

- Weights: `DN_MODELS/weights_model{fold}_{rep}.pt` (15 files).
- Per fold: `snps_emb_model{fold}.npz` and `norm_stats_model{fold}.npz` (5 each).
  The 3 repeats of a fold share an embedding and normalization stats.
- Loop: [infer.sh:183-196](../../Dietnet_inference/infer.sh#L183-L196), sequential.
- Combine: [compile_user_results.py](../../Dietnet_inference/compile_user_results.py)
  maps class indices to labels, writes the 15 labels per sample (`model1..model15`),
  the vote counts (e.g. `CEUGBR(12),IBS(3)`), and a most-voted label: population when
  at least 12 of 15 agree, continent when at least 14 of 15 agree, else `None`.

## On the web platform

The platform keeps all 15 votes rather than one label, in line with the paper. Its
results table counts the votes per population and per continent, and gives a
consensus label only when at least `CONSENSUS_THRESHOLD` = 12 of 15 models agree,
`NA` otherwise ([worker pipeline](../code/worker-pipeline.md), step 8). The 12/15
cut-off comes from the team spec ([spec status](../analysis/spec-status.md)), not
from the paper. `infer.sh`'s own `*_predictions.txt`, also in the results zip, uses
14/15 for the continent, so the two files can disagree for a sample with 12–13 votes.

## Class index order

`ACB ASW BEB CDX CEUGBR CHB CHS CLM ESN FIN GIH GWD IBS JPT KHV LWK MSL MXL PEL PJL PUR STUITU TSI YRI`
([population_config.py:6-10](../../Dietnet_inference/population_config.py#L6-L10)).
This must match the label encoding used at training time. See [populations](../entities/populations.md).

## See also
- [Inference pipeline](../code/inference-pipeline.md)
- [Latent representations](latent-representations.md)
