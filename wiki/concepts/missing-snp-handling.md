---
title: Missing-SNP handling (mean imputation, standardization, rescaling)
type: concept
sources: [paper, code]
updated: 2026-12-02
---

# Missing-SNP handling

A query dataset rarely has all 229,986 training SNPs. The pipeline makes absent
SNPs look like "no information" and boosts the ones that are present, so the
network sees inputs on roughly the same scale as in training (Paper p.1464, Methods S4.4).

## Steps

1. **Fill to the full SNP set.** `infer.sh` merges the query with a one-sample dummy
   PLINK file holding every training SNP (`--merge-mode 5`), then drops the dummy.
   Absent SNPs become missing ([infer.sh:125-148](../../Dietnet_inference/infer.sh#L125-L148)).
2. **Encode missing as -1** in the HDF5 ([create_user_hdf5.py:79-81](../../Dietnet_inference/create_user_hdf5.py#L79-L81)).
3. **Mean-impute.** Replace -1 with the training-fold mean of that SNP
   ([inference.py:266-269](../../Dietnet_inference/inference.py#L266-L269);
   training: [dataset_utils.py:184-191](../../Dietnet_train_and_evaluate/helpers/dataset_utils.py#L184-L191)).
4. **Standardize** with training-fold mean and SD. Imputed values become exactly 0.
5. **Rescale** all values by `scale = n_training_snps / n_overlapping_snps`
   ([infer.sh:151](../../Dietnet_inference/infer.sh#L151),
   [inference.py:275](../../Dietnet_inference/inference.py#L275)). Zeros stay zero, so
   only observed SNPs are boosted. This keeps the fat-layer pre-activation at a similar
   magnitude, the same way dropout's 1/(1-p) rescaling does in training.

## Evidence it works

| Dataset | Missing SNPs | Outcome |
|---|---|---|
| AoU | 25,319 (~11%) | Continental ancestry preserved (Paper p.1467) |
| CaG Omni | 59,448 (~26%) | FC profiles match complete-data GSA results (Fig. 2B) |
| CaG Axiom | 174,736 (~76%) | Same as above |
| Simulated | up to 99% | Changes stay within continent until ~99% (Fig. 2C, S5) |

Admixed groups (Haitians, MHIB Africans) and populations without a close 1KGP match
(French Canadians) are the least stable (Paper p.1467).

## Failure mode: drift toward PUR

When nearly everything is missing, the input approaches the all-zero "genotype
average" vector, and the models tend to predict **PUR**, which behaves as a default
class under ambiguity (Paper p.1473, Figs. S5, S12). See [F_ST](fst.md) for why.

## Platform guardrail

The web worker refuses jobs with fewer than 1,000 overlapping SNPs
([worker pipeline](../code/worker-pipeline.md)). `infer.sh` then checks the overlap
directly: it scores the 15 models on the 1KGP samples they never trained on, with the
same missing-SNP handling applied to the SNPs the query lacks, and stops below 95 %
mean continent accuracy ([inference pipeline](../code/inference-pipeline.md), stage 4).

## See also
- [Input dropout](input-dropout.md)
- [Harmonized SNP set](harmonized-snp-set.md)
- [Inference pipeline](../code/inference-pipeline.md)
