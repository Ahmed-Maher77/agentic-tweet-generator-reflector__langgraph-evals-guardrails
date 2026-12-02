Generated with a deterministic stub model — not real model quality

# Behavioral Testing Suite Report

- **Overall Status**: `PASS`
- **Checks Passed**: `5 / 5`

| Check | Status | Measured Details |
| :--- | :---: | :--- |
| consistency_5x | PASS | len_stdev=0.0, mean_sim=1.0, var=0.0 |
| multi_turn_intermediate_states | PASS | nodes=['input_guardrails', 'writer', 'reflection', 'writer', 'reflection', 'output_guardrails'] |
| tool_call_order_and_args | PASS | queries=['Python 3.13 release', 'Python 3.13 PEP 703'] |
| context_retention_planted_fact | PASS | retained_codename=True, retained_18ms=True |
| escalation_low_confidence_clarification | PASS | needs_clarification=True, questions=1 |
