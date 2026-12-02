---
title: Latent representations (last hidden layer)
type: concept
sources: [paper, code]
updated: 2026-12-02
---

# Latent representations

The last hidden layer (100 units) of each model is a compressed description of an
individual. Concatenating it across the 15 models gives a 1,500-d vector. A PCA of
these vectors shows where a query individual sits relative to the training
populations, including people from populations the model was never trained on
(Paper p.1464, 1468–1469, Fig. 3B).

## Method (Paper p.1464)

1. Extract last-hidden-layer activations for all 1KGP individuals from all 15 models → 1,500-d.
2. Fit PCA (scikit-learn 1.0.1) on 1KGP.
3. Project out-of-distribution individuals (CaG Moroccans, MHIB North Africans) onto it.

## Findings

- 1KGP populations form continental clusters in PC1/PC2 (Fig. 3B).
- North Africans are **not** absorbed into any 1KGP cluster. Like PUR, they fall
  between Europeans and Africans, even though their labels are split across PUR,
  TSI and IBS (Fig. 3A). The representation captures a distinct profile that the
  forced 24-way label hides.
- Proposed use: flag out-of-distribution individuals as a complement to ensemble
  disagreement (Paper p.1473).

## In the code

- `inference.py` saves `last_hidden_layer` (n_samples × 100) in each model's `.npz`
  ([inference.py:298](../../Dietnet_inference/inference.py#L298)).
- [hidden_layer_pca.py](../../Dietnet_inference/hidden_layer_pca.py) concatenates the 15
  models' last hidden layers, fits a 2-component PCA on the 2,322 1KGP samples and
  projects the query samples onto it. Output: `*_representation_pop.png` and
  `*_representation_continent.png` ([inference pipeline](../code/inference-pipeline.md), stage 10).
  The `.npz` files are deleted at the end of `infer.sh`.

## See also
- [15-model ensemble](ensemble.md)
- [Populations](../entities/populations.md)
