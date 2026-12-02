---
title: Inference pipeline (Dietnet_inference/)
type: code
sources: [code, paper]
updated: 2026-12-02
---

# Inference pipeline

[Dietnet_inference/](../../Dietnet_inference/) turns a GRCh38 PLINK dataset into
15 ancestry predictions per sample. Before predicting, it checks on 1000 Genomes
that the SNPs the dataset shares with the models are enough for accurate
predictions, and stops if they are not. It is a bash driver around PLINK 1.9 and
seven Python scripts. Python 3.11.5, pinned in `dietnet_infer_python3115_requirements.txt`
(plus `scikit-learn` for the PCA, which that file does not list).

## Invocation

```
bash infer.sh <plink_path> <dietnet_code_path> <dietnet_files_path> \
              <plink_user_files_prefix> <output_name> <nb_folds> <nb_reps>
```

From the script's own header ([infer.sh:15-17](../../Dietnet_inference/infer.sh#L15-L17)).
The released models need `5 3` (15 models). `dietnet_files_path` holds `DN_SNPS/` and
`DN_MODELS/` (Zenodo inference archive) and `1KGP/`: the 1KGP genotypes hdf5 (Zenodo
training archive), a labels file (`sample`, `label`) and the training fold partition
([ops/dietnet_1kgp/](../../ops/dietnet_1kgp/)).

## Stages

| # | Stage | Where | Output |
|---|---|---|---|
| 1 | Rewrite the query's SNP IDs to `chr:pos:A2:A1` from its `.bim` alleles; keep the original as `<prefix>_original.bim` | [infer.sh:35-52](../../Dietnet_inference/infer.sh#L35-L52) | |
| 2 | Extract training SNPs; exit if none | [infer.sh:54-66](../../Dietnet_inference/infer.sh#L54-L66) | |
| 3 | List found / not-found SNPs | [infer.sh:68-72](../../Dietnet_inference/infer.sh#L68-L72) | `*_included_snps.txt`, `*_excluded_snps.txt` |
| 4 | **Quality check:** 1KGP hdf5 with the missing SNPs set to -1 ([create_1kgp_hdf5.py](../../Dietnet_inference/create_1kgp_hdf5.py)); each model predicts its own test fold; mean continent accuracy < 95 % → exit 1 ([compute_1kgp_accuracy.py](../../Dietnet_inference/compute_1kgp_accuracy.py)) | [infer.sh:75-117](../../Dietnet_inference/infer.sh#L75-L117) | stdout |
| 5 | Fill absent SNPs as missing (merge with `DN_SNPS/dummy`), per-sample missingness, additive recode | [infer.sh:123-148](../../Dietnet_inference/infer.sh#L123-L148) | `.raw`, `.imiss` |
| 6 | Scale = total SNPs / found SNPs | [infer.sh:150-152](../../Dietnet_inference/infer.sh#L150-L152) | |
| 7 | `.raw` → HDF5 | [create_user_hdf5.py](../../Dietnet_inference/create_user_hdf5.py) | `<out>.hdf5` |
| 8 | 15 × `inference.py` on the query | [infer.sh:173-196](../../Dietnet_inference/infer.sh#L173-L196) | one `.npz` per model |
| 9 | Compile votes: most-voted labels (population ≥ 12/15, continent ≥ 14/15), per-model tables, bar plots | [compile_user_results.py](../../Dietnet_inference/compile_user_results.py) | `*_predictions.txt`, `*_predictions_bymodel_{population,continent}.txt`, `*_barplot_{population,continent}.png` |
| 10 | 15 × `inference.py` on all 2,322 1KGP samples, then PCA of the last hidden layer | [infer.sh:209-238](../../Dietnet_inference/infer.sh#L209-L238), [hidden_layer_pca.py](../../Dietnet_inference/hidden_layer_pca.py) | `*_representation_{pop,continent}.png` |
| 11 | Delete intermediates (hdf5, `.npz` folders, PLINK files) | [infer.sh:240-250](../../Dietnet_inference/infer.sh#L240-L250) | |

Labels and plot colours are shared in [population_config.py](../../Dietnet_inference/population_config.py).

## inference.py in one paragraph

Loads the fold's SNP embedding, normalizes it, runs the auxiliary net once to get the
fat-layer weights, and builds a plain MLP from the checkpoint. Then, per batch:
mean-impute missing values, standardize with `norm_stats` (`mean`, `std`), multiply
by `scale`, forward pass. Saves `preds` (argmax), `scores` (softmax, 24), and
`last_hidden_layer` (100) per sample. With `--partition` and `--fold` it predicts only
that fold's test samples (used by the quality check). `NB_POP = 24` is hard-coded.
Runs on CPU if CUDA is absent.

## Gotchas

- **Silent failures.** `infer.sh` never checks the Python steps' exit codes, except the
  quality check. It can exit 0 with missing outputs; the platform checks the outputs
  itself ([worker pipeline](worker-pipeline.md)).
- **Two consensus cut-offs.** `compile_user_results.py` uses 12/15 for population and
  14/15 for continent; the platform's results table uses 12/15 for both.
- **About 45 model passes per job**, most over the 2,322 1KGP samples (stages 4 and 10),
  so a job is CPU-heavy. The platform caps each job's threads.
- **Writes into the working directory**: `1KGP_RESULTS/`, `<out>_RESULTS/`,
  `sample_order.txt`. Parallel runs in the same directory would collide.
- **`--real-ref-alleles`** everywhere: allele order must already match the panel
  ([harmonized SNP set](../concepts/harmonized-snp-set.md)). Because stage 1 builds IDs
  from the alleles, a SNP whose A1/A2 are swapped gets a different ID and drops out.

## See also
- [Worker pipeline](worker-pipeline.md)
- [Missing-SNP handling](../concepts/missing-snp-handling.md)
- [15-model ensemble](../concepts/ensemble.md)
- [Diet Network architecture](../concepts/diet-network-architecture.md)
