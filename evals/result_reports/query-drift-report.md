# Query Distribution Drift Report (PSI & Kolmogorov-Smirnov Test)

Baseline dataset: `gold_dataset.json` (`56` queries). Thresholds: `PSI >= 0.25` or `KS p-value < 0.05`.

## 1. In-Distribution Curated Eval Batch
- **Drift Detected**: `True`
- **Drifted Features**: `char_length, word_count, oov_rate`

| Feature | PSI | KS D | KS p-value | Baseline Mean | Incoming Mean | Flagged |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| char_length | 2.9841 | 0.6250 | 0.000051 | 85.93 | 132.00 | True |
| word_count | 1.9954 | 0.5893 | 0.000166 | 13.04 | 20.81 | True |
| constraint_signal_count | 0.2108 | 0.3036 | 0.164990 | 1.11 | 1.50 | False |
| oov_rate | 2.0168 | 0.6696 | 0.000011 | 0.42 | 0.17 | True |

## 2. Out-of-Distribution / Shifted Batch (Verification)
- **Drift Detected**: `True`
- **Drifted Features**: `char_length, word_count, constraint_signal_count, oov_rate`

| Feature | PSI | KS D | KS p-value | Baseline Mean | Incoming Mean | Flagged |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| char_length | 3.8610 | 0.6607 | 0.002054 | 85.93 | 133.88 | True |
| word_count | 3.3303 | 0.5179 | 0.029191 | 13.04 | 17.38 | True |
| constraint_signal_count | 5.6961 | 0.6964 | 0.000957 | 1.11 | 3.88 | True |
| oov_rate | 4.4700 | 0.8036 | 0.000076 | 0.42 | 0.74 | True |
