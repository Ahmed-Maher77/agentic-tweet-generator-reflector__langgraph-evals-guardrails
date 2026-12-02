# Inter-Annotator Agreement & Adjudication Report

## Label Provenance (Disclosure)
- **Label Set A (`labels_annotator_a.json`)**: Author-curated primary rubric labels across all 56 gold examples.
- **Label Set B (`labels_annotator_b.json`)**: Independent blinded programmatic annotator (`evals/annotation/secondary_annotator.py`) scoring strictly from prompt, candidate tweet, constraints, trusted context, and deterministic guardrails without access to Set A.
- **Adjudication (`adjudication.json`)**: Resolves every disagreement between Set A and Set B into the final `human_labels` stored in `gold_dataset.json`.

## Overall Pass/Fail Agreement
- **Total Examples**: `56`
- **Percent Agreement**: `85.71%`
- **Cohen's Kappa (unweighted)**: `0.6410`
- **Binary Disagreements**: `8`

### Confusion Matrix (Set A vs Set B)
| Set A \ Set B | Pass | Fail |
| :--- | :---: | :---: |
| **Pass** | 37 | 7 |
| **Fail** | 1 | 11 |

## Per-Criterion Agreement (1-5 Rubric)
| Criterion | Exact Agreement | Quadratic Weighted Kappa | Unweighted Kappa |
| :--- | :---: | :---: | :---: |
| Correctness | 76.79% | 0.7247 | 0.3259 |
| Relevance | 58.93% | 0.4284 | 0.1043 |
| Format | 85.71% | 0.8889 | 0.5098 |

## Adjudication Coverage
- **Total Field-Level Disagreements**: `25`
- **Adjudicated Records**: `25`
- **Unresolved Disagreements**: `0`
