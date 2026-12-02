# Prompt Lifecycle & Model-Upgrade Testing Protocol

This guide defines how prompts are governed from authoring to deprecation (`app/prompts/registry.py`) and how model or prompt changes are qualified before merge (`evals/regression.py`, `evals/ab_testing.py`).

---

## 1. Prompt Metadata Requirements

Every prompt registered in `PROMPT_REGISTRY` (`app/prompts/registry.py`) must declare:
- `prompt_id`: unique stable identifier (e.g., `writer_system`, `writer_system_v2`)
- `version`: semantic version string (`MAJOR.MINOR.PATCH`)
- `owner`: owning team (`tweet-studio-team`, `security-guardrails-team`, `evals-quality-team`)
- `target_model`: primary qualified model identifier (e.g., `gpt-4o-mini`)
- `lifecycle_stage`: `draft` -> `staging` -> `production` -> `deprecated`
- `sha256`: deterministic content digest computed automatically at registration

---

> **Limits of the CI merge gate**: the gate that runs in CI (`scripts/run_regression.py --stub`) uses the deterministic stub writer and stub judge. It guards dataset/pipeline wiring and stub behaviour only and **cannot detect real prompt-quality regressions**. To qualify a real prompt or model change, run the regression without `--stub` (needs provider API keys or Ollama), either locally or through the manual `workflow_dispatch` job `eval-regression-real-llm` in `.github/workflows/ci-evals.yml` (skipped when secrets are absent). The real run compares against `evals/baselines/gold_baseline.json`, which must be created once with `--init-baseline`; a missing baseline is an error, never a silent pass.

## 2. Prompt Lifecycle Stages

1. **Authoring (`draft`)**:
   - Draft the prompt in the appropriate module (`app/prompts/*.py` or `app/guardrails/clarification.py`) and register it with `register_prompt(..., lifecycle_stage="draft")`.
   - Ensure all user and retrieved slots flow through `assemble_trusted_messages` (`app/prompts/trust.py`) so `system = trusted` and `user/retrieved = untrusted`.
2. **Offline Qualification (`staging`)**:
   - Run paired A/B evaluation against the current `production` prompt (`scripts/run_ab_eval.py`) across the 56-case gold dataset.
   - Run the regression suite (`scripts/run_regression.py --prompt-id <candidate> --max-drop-pct 5.0`) and verify the merge gate passes.
3. **Production Promotion (`production`)**:
   - Promote only when A/B delta is non-negative (`wins_b >= wins_a` or clear rubric improvement), regression gate passes, and all behavioral + unit tests pass.
   - Update the stored baseline (`scripts/run_regression.py --update-baseline`) in the same PR. The update is refused unless the gate passed (use `--force` only for a deliberate, reviewed reset); first-time creation uses `--init-baseline`.
4. **Deprecation & Retirement (`deprecated`)**:
   - Mark superseded prompts `lifecycle_stage="deprecated"` for at least one release cycle before removal so rollback to the prior version remains trivial.

---

## 3. Model-Upgrade Testing Protocol

Before switching `WRITER_MODEL`, `REVIEWER_MODEL`, `SAFETY_MODEL`, or `JUDGE_MODEL` (or upgrading a provider snapshot):

1. **Schema & Structured Output Compatibility**:
   - Run the repair-loop suite (`pytest tests/test_structured_repair.py -v`) and verify live structured output calls against the candidate model do not spike `logs/schema_violations.jsonl`.
2. **Behavioral Invariants**:
   - Run `pytest tests/test_behavioral.py -v` and `scripts/run_behavioral_suite.py` to confirm 5x output variance, multi-turn intermediate states, tool-call order/args, planted-fact retention, and low-confidence escalation hold.
3. **Gold Dataset Regression & A/B Comparison**:
   - Run `scripts/run_batch_eval.py`, `scripts/run_regression.py --max-drop-pct 5.0`, and `scripts/run_ab_eval.py` comparing baseline model vs candidate model.
4. **Judge Calibration Check**:
   - If upgrading `JUDGE_MODEL`, run `scripts/run_judge_drift.py` against `gold_dataset.json` reference labels and confirm `drift_detected == False` (`MAE <= 0.25`, `|bias| <= 0.15`, `kappa >= 0.40`). Until Label Set A and adjudication receive human review, treat this as comparison against AI-drafted reference labels.
5. **Rollback Criteria**:
   - Roll back immediately if composite score drops `> 5.0%` below baseline, safety block rate regresses on `edge_cases.json`, or `logs/schema_violations.jsonl` exhaustions occur.
