# Query Distribution Drift Report (PSI & Kolmogorov-Smirnov Test)

Baseline dataset: `gold_dataset.json` (`56` queries). Thresholds: `PSI >= 0.25` or `KS p-value < 0.05`.

> Caveats: the `oov_rate` PSI always uses the degenerate-baseline branch (the baseline OOV rate is constant 0 by construction), so it is not a binned PSI. Section 1 is a bootstrap resample of the baseline itself and is only a plumbing check that the detector reports no drift on identical distributions.

## 1. In-Distribution Gold Bootstrap Sample
- **Drift Detected**: `False`
- **Drifted Features**: `none`

| Feature | PSI | KS D | KS p-value | Baseline Mean | Incoming Mean | Flagged |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| char_length | 0.0067 | 0.0357 | 1.000000 | 85.93 | 85.54 | False |
| word_count | 0.0291 | 0.0357 | 1.000000 | 13.04 | 13.09 | False |
| constraint_signal_count | 0.0677 | 0.1071 | 0.887144 | 1.11 | 1.38 | False |
| oov_rate | 0.0000 | 0.0000 | 1.000000 | 0.00 | 0.00 | False |

## 2. Out-of-Distribution / Shifted Batch (Verification)
- **Drift Detected**: `True`
- **Drifted Features**: `char_length, word_count, constraint_signal_count, oov_rate`

| Feature | PSI | KS D | KS p-value | Baseline Mean | Incoming Mean | Flagged |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| char_length | 3.8610 | 0.6607 | 0.002054 | 85.93 | 133.88 | True |
| word_count | 3.3303 | 0.5179 | 0.029191 | 13.04 | 17.38 | True |
| constraint_signal_count | 5.6961 | 0.6964 | 0.000957 | 1.11 | 3.88 | True |
| oov_rate | 2.0000 | 1.0000 | 0.000000 | 0.00 | 0.74 | True |
