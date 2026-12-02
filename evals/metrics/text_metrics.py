"""Deterministic offline NLP and semantic similarity metrics (ROUGE, smoothed BLEU, cosine similarity)."""

from __future__ import annotations

import math
import re
from collections import Counter

from app.logging_config import get_logger

logger = get_logger(__name__)

ROUGE_BACKEND_PACKAGE = "rouge_score"
ROUGE_BACKEND_FALLBACK = "builtin_fallback"


def _tokenize_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_#]+", text.lower())


def _ngrams(tokens: list[str], n: int) -> list[tuple[str, ...]]:
    if len(tokens) < n:
        return []
    return [tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)]


def _lcs_length(a: list[str], b: list[str]) -> int:
    if not a or not b:
        return 0
    dp = [0] * (len(b) + 1)
    for token_a in a:
        prev = 0
        for j, token_b in enumerate(b, start=1):
            cur = dp[j]
            if token_a == token_b:
                dp[j] = prev + 1
            else:
                dp[j] = max(dp[j], dp[j - 1])
            prev = cur
    return dp[-1]


def _f1_overlap(pred_items: list[tuple[str, ...]], ref_items: list[tuple[str, ...]]) -> float:
    if not pred_items or not ref_items:
        return 0.0
    pred_counts = Counter(pred_items)
    ref_counts = Counter(ref_items)
    overlap = sum((pred_counts & ref_counts).values())
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred_items)
    recall = overlap / len(ref_items)
    return (2.0 * precision * recall) / (precision + recall)


def compute_rouge_scores_with_backend(prediction: str, reference: str) -> tuple[dict[str, float], str]:
    """Compute ROUGE-1/2/L F1 in [0.0, 1.0] and return (scores, backend used)."""
    if not prediction.strip() or not reference.strip():
        return {"rouge1": 0.0, "rouge2": 0.0, "rougeL": 0.0}, ROUGE_BACKEND_PACKAGE

    try:
        from rouge_score import rouge_scorer

        scorer = rouge_scorer.RougeScorer(["rouge1", "rouge2", "rougeL"], use_stemmer=True)
        scores = scorer.score(reference, prediction)
        return {
            "rouge1": round(float(scores["rouge1"].fmeasure), 4),
            "rouge2": round(float(scores["rouge2"].fmeasure), 4),
            "rougeL": round(float(scores["rougeL"].fmeasure), 4),
        }, ROUGE_BACKEND_PACKAGE
    except Exception as exc:
        logger.warning(
            "rouge_backend_fallback",
            backend=ROUGE_BACKEND_FALLBACK,
            error=str(exc),
            note="rouge_score unavailable or failed; using unstemmed built-in ROUGE, scores not comparable to rouge_score",
        )
        pred_tokens = _tokenize_words(prediction)
        ref_tokens = _tokenize_words(reference)
        r1 = _f1_overlap(_ngrams(pred_tokens, 1), _ngrams(ref_tokens, 1))
        r2 = _f1_overlap(_ngrams(pred_tokens, 2), _ngrams(ref_tokens, 2))
        lcs = _lcs_length(pred_tokens, ref_tokens)
        if lcs == 0 or not pred_tokens or not ref_tokens:
            rl = 0.0
        else:
            p_l = lcs / len(pred_tokens)
            r_l = lcs / len(ref_tokens)
            rl = (2.0 * p_l * r_l) / (p_l + r_l)
        return {
            "rouge1": round(r1, 4),
            "rouge2": round(r2, 4),
            "rougeL": round(rl, 4),
        }, ROUGE_BACKEND_FALLBACK


def compute_rouge_scores(prediction: str, reference: str) -> dict[str, float]:
    """Compute ROUGE-1, ROUGE-2, and ROUGE-L F1 scores in [0.0, 1.0]."""
    return compute_rouge_scores_with_backend(prediction, reference)[0]


def compute_bleu_score(prediction: str, reference: str, max_n: int = 4) -> float:
    """Compute smoothed sentence-level BLEU score in [0.0, 1.0]."""
    pred_tokens = _tokenize_words(prediction)
    ref_tokens = _tokenize_words(reference)
    if not pred_tokens or not ref_tokens:
        return 0.0

    precisions: list[float] = []
    for n in range(1, max_n + 1):
        pred_ng = _ngrams(pred_tokens, n)
        ref_ng = _ngrams(ref_tokens, n)
        if not pred_ng:
            precisions.append(1.0 / (len(pred_tokens) + n))
            continue
        pred_c = Counter(pred_ng)
        ref_c = Counter(ref_ng)
        clipped = sum((pred_c & ref_c).values())
        # Add-1 smoothing on higher-order n-grams for short tweets
        precisions.append((clipped + 1.0) / (len(pred_ng) + 1.0))

    geo_mean = math.exp(sum(math.log(p) for p in precisions) / max_n)
    bp = 1.0 if len(pred_tokens) > len(ref_tokens) else math.exp(1.0 - (len(ref_tokens) / len(pred_tokens)))
    return round(max(0.0, min(1.0, bp * geo_mean)), 4)


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    norm = re.sub(r"\s+", " ", text.lower().strip())
    if len(norm) < n:
        return Counter({norm: 1}) if norm else Counter()
    return Counter(norm[i : i + n] for i in range(len(norm) - n + 1))


def compute_semantic_similarity(text_a: str, text_b: str) -> float:
    """Compute deterministic lexical + character n-gram cosine similarity in [0.0, 1.0]."""
    if not text_a.strip() or not text_b.strip():
        return 0.0

    vec_a: Counter[str] = Counter(f"w:{w}" for w in _tokenize_words(text_a)) + _char_ngrams(text_a, 3)
    vec_b: Counter[str] = Counter(f"w:{w}" for w in _tokenize_words(text_b)) + _char_ngrams(text_b, 3)

    dot = sum(vec_a[k] * vec_b[k] for k in vec_a.keys() & vec_b.keys())
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return round(max(0.0, min(1.0, dot / (norm_a * norm_b))), 4)
