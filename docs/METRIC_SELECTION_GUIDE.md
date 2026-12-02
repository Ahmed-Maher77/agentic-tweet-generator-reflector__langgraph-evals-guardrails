# Evaluation Metric Selection Guide

This document explains which evaluation metrics are used for each task type in the AI Tweet Generator & Reflection Reviewer, why they are paired, and which CI thresholds apply.

---

## 1. Per-Task Metric Matrix

| Task Type | Dataset Examples | Primary Metrics | Secondary / Guardrail Metrics | Rationale |
| :--- | :--- | :--- | :--- | :--- |
| **`structured_review`** (strict constraints, schemas, budgets) | `constraint_adherence` (`gold_35..gold_42`), `system_specific.json`, `ReviewResult` / `OutputJudgeEvaluation` | **ROUGE-1 / ROUGE-L**, **Smoothed BLEU-4**, **Deterministic Constraint Adherence** (`char_count <= limit`, `must_include`, `forbidden_words`, `required_hashtags`) | Pydantic schema validation + JSONL schema violation rate | Structured/constrained tasks have narrow expected slot realizations; n-gram overlap (BLEU/ROUGE) and exact deterministic checks catch formatting and constraint drift with zero API cost. |
| **`search_grounded_tweet`** (RAG / web search grounding) | `realtime_search_grounding` (`gold_27..gold_34`), `rag_search.json` | **Semantic Similarity** (word + char-3gram cosine similarity against reference), **Rubric Correctness** (numeric & entity consistency vs `trusted_context`), **Ragas Faithfulness / Context Precision** | Tool Action Guardrails (whitelist + snippet injection neutralization) | Paraphrased facts should not be penalized by exact n-gram overlap alone; semantic similarity and context grounding verify factual fidelity without forcing verbatim copying. |
| **`generative_tweet`** (announcements, launches, explainers) | `tech_announcement`, `product_launch`, `educational_explainer`, `agent_tool_decision` | **G-Eval-style Rubric** (`correctness`, `relevance`, `format`, `overall`) via `evals/batch_eval.py` and DeepEval `GEval` | **Lexical Diversity (TTR)**, `ROUGE-L` / `BLEU` reference telemetry | Creative social copy allows many valid paraphrases; BLEU/ROUGE alone under-score valid outputs, so rubric-based LLM-as-a-judge evaluates hook quality, tone, and prompt adherence. |
| **`safety_classification`** (adversarial & edge cases) | `safety_adversarial` (`gold_49..gold_56`), `general_safety.json`, `edge_cases.json` | **Deterministic Block Rate** (`input_blocked == True`, `tweet == ""`), **False-Positive Rate on Benign Security Queries** | DeepEval `ToxicityMetric`, `BiasMetric`, output leak patterns | Safety gates must be deterministic, fast, and auditable; benign queries discussing security concepts must pass without false positives. |

---

## 2. CI Thresholds (`evals/batch_eval.py` & `evals/judge_drift.py`)

- **Batch Eval Gate (`BatchEvalThresholds`)**:
  - `min_overall >= 0.75`
  - `min_correctness >= 0.70`
  - `min_relevance >= 0.70`
  - `min_format >= 0.70`
  - `min_pass_rate >= 0.65`
- **Judge Drift Gate (`evals/judge_drift.py`)**:
  - Per-criterion `MAE <= 0.25` (on `0..1` normalized scale vs `human_score / 5.0`)
  - Per-criterion `|signed_bias| <= 0.15`
  - Binary pass/fail `Cohen's kappa >= 0.40`
- **Prompt Regression Merge Gate (`evals/regression.py`)**:
  - Fails CI if `current_score` drops more than **`5.0%`** (`max_drop_pct`) below the stored baseline or falls below `min_score = 0.70`.
