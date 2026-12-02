Generated with a deterministic stub model — not real model quality

# Judge Drift Check Report (Judge vs Gold Reference Labels)

- **Examples Compared**: `56`
- **Drift Detected**: `False`
- **Binary Pass/Fail Agreement**: `96.43%`
- **Binary Cohen's Kappa**: `0.9000` (min `0.40`)

## Per-Criterion Alignment
| Criterion | MAE | Signed Bias (Judge - Human) | Pearson r | Spearman rho |
| :--- | :---: | :---: | :---: | :---: |
| Correctness | 0.0423 | +0.0423 | 0.8825 | 0.7704 |
| Relevance | 0.1331 | -0.1144 | 0.7678 | 0.5049 |
| Format | 0.0223 | +0.0134 | 0.9753 | 0.9091 |
