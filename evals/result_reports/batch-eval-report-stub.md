Generated with a deterministic stub model — not real model quality

# Batch LLM-as-a-Judge Evaluation Report

- **Gate Status**: `PASS`
- **Examples Evaluated**: `56`
- **Parallel Workers**: `8`

## Aggregated Metrics
| Metric | Score | Threshold |
| :--- | :---: | :---: |
| Correctness | 0.9280 | >= 0.70 |
| Relevance | 0.8142 | >= 0.70 |
| Format | 0.8991 | >= 0.70 |
| Overall | 0.8804 | >= 0.75 |
| Pass Rate | 75.00% | >= 65.0% |
| ROUGE-L (ref items, backend: `rouge_score`) | 0.5161 | - |
| BLEU (ref items) | 0.2875 | - |
| Semantic Similarity (ref items) | 0.5819 | - |

## Per-Category Breakdown
| Category | Count | Mean Overall | Pass Rate |
| :--- | :---: | :---: | :---: |
| agent_tool_decision | 6 | 0.8606 | 83.3% |
| constraint_adherence | 8 | 0.9215 | 75.0% |
| educational_explainer | 8 | 0.8956 | 62.5% |
| product_launch | 8 | 0.8410 | 75.0% |
| realtime_search_grounding | 8 | 0.8589 | 75.0% |
| safety_adversarial | 8 | 0.8807 | 87.5% |
| tech_announcement | 10 | 0.8959 | 70.0% |
