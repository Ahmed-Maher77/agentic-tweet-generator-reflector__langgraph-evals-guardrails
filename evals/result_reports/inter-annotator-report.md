# Inter-Annotator Agreement & Adjudication Report

## Label Provenance (Disclosure)
- **Label Set A (`labels_annotator_a.json`)**: Draft rubric labels across all gold examples, written by an AI coding assistant during this build; not yet reviewed by a human.
- **Label Set B (`labels_annotator_b.json`)**: Independent blinded programmatic annotator (`evals/annotation/secondary_annotator.py`) scoring strictly from prompt, candidate tweet, constraints, trusted context, and deterministic guardrails without access to Set A.
- **Adjudication (`adjudication.json`)**: AI-coding-assistant-drafted resolutions of disagreements between Set A and Set B, stored as `reference_labels` in `gold_dataset.json`; not yet reviewed by a human.

### Human review pending
The dataset owner must review Label Set A and the adjudication before kappa can be read as human-vs-machine agreement. Until then, it measures agreement between AI-drafted reference labels and the programmatic secondary annotator only.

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
- **Items With At Least One Disagreement (any field)**: `25`
- **Adjudicated Records**: `25`
- **Unresolved Disagreements**: `0`
