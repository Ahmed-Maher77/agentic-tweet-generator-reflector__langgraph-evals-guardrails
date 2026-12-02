"""Query distribution drift detection using Population Stability Index (PSI) and KS test (S23-P3)."""

from __future__ import annotations

import math
import re
from typing import Any


def compute_psi(expected: list[float], actual: list[float], bins: int = 5) -> float:
    """Compute Population Stability Index (PSI) using quantile bins anchored on expected."""
    if not expected or not actual:
        return 0.0

    min_v = min(expected)
    max_v = max(expected)
    if abs(max_v - min_v) < 1e-12:
        # Degenerate constant baseline: check whether actual shifts away
        shifted = sum(1 for v in actual if abs(v - min_v) > 1e-9) / len(actual)
        return round(shifted * 2.0, 4)

    sorted_exp = sorted(expected)
    raw_edges = [sorted_exp[int(i * (len(sorted_exp) - 1) / bins)] for i in range(bins + 1)]
    # Deduplicate non-increasing edges for discrete features
    edges: list[float] = [raw_edges[0]]
    for edge in raw_edges[1:]:
        if edge > edges[-1]:
            edges.append(edge)
    if len(edges) < 2:
        edges = [min_v, max_v]

    n_bins = len(edges) - 1

    def _hist(values: list[float]) -> list[float]:
        counts = [0] * n_bins
        for val in values:
            placed = False
            for idx in range(n_bins):
                if idx == n_bins - 1 or val <= edges[idx + 1]:
                    counts[idx] += 1
                    placed = True
                    break
            if not placed:
                counts[-1] += 1
        n = len(values)
        eps = 1e-3
        return [max(eps, c / n) for c in counts]

    exp_dist = _hist(expected)
    act_dist = _hist(actual)
    psi = sum((a - e) * math.log(a / e) for e, a in zip(exp_dist, act_dist, strict=True))
    return round(max(0.0, psi), 4)


def compute_ks_test(sample_a: list[float], sample_b: list[float]) -> tuple[float, float]:
    """Compute two-sample Kolmogorov-Smirnov D statistic and asymptotic two-sided p-value."""
    n1 = len(sample_a)
    n2 = len(sample_b)
    if n1 == 0 or n2 == 0:
        return 0.0, 1.0

    a_sorted = sorted(sample_a)
    b_sorted = sorted(sample_b)
    all_vals = sorted(set(a_sorted) | set(b_sorted))

    i = 0
    j = 0
    max_d = 0.0
    for val in all_vals:
        while i < n1 and a_sorted[i] <= val:
            i += 1
        while j < n2 and b_sorted[j] <= val:
            j += 1
        d = abs((i / n1) - (j / n2))
        if d > max_d:
            max_d = d

    en = math.sqrt((n1 * n2) / (n1 + n2))
    lam = (en + 0.12 + 0.11 / en) * max_d
    if lam <= 0.0:
        return round(max_d, 4), 1.0

    # Asymptotic Kolmogorov distribution tail sum
    p_val = 0.0
    for k in range(1, 101):
        term = 2.0 * ((-1) ** (k - 1)) * math.exp(-2.0 * (k * k) * (lam * lam))
        p_val += term
        if abs(term) < 1e-10:
            break
    p_val = max(0.0, min(1.0, p_val))
    return round(max_d, 4), round(p_val, 6)


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_#]+", text.lower())


def extract_query_features(
    queries: list[str],
    baseline_doc_freq: dict[str, int] | None = None,
    *,
    is_baseline: bool = False,
) -> dict[str, list[float]]:
    """Extract numeric query feature distributions for drift checks."""
    doc_freq = baseline_doc_freq or {}
    char_lengths: list[float] = []
    word_counts: list[float] = []
    constraint_signals: list[float] = []
    oov_rates: list[float] = []

    for q in queries:
        tokens = _tokenize(q)
        char_lengths.append(float(len(q)))
        word_counts.append(float(len(tokens)))
        signals = len(re.findall(r"(#\w+|under\s+\d+|without|must\s+include|\d+)", q.lower()))
        constraint_signals.append(float(signals))
        if doc_freq and tokens:
            if is_baseline:
                # Leave-one-out: token is OOV wrt remaining baseline queries if doc_freq <= 1
                oov = sum(1 for t in tokens if doc_freq.get(t, 0) <= 1) / len(tokens)
            else:
                oov = sum(1 for t in tokens if doc_freq.get(t, 0) == 0) / len(tokens)
            oov_rates.append(float(oov))
        else:
            oov_rates.append(0.0)

    return {
        "char_length": char_lengths,
        "word_count": word_counts,
        "constraint_signal_count": constraint_signals,
        "oov_rate": oov_rates,
    }


def detect_query_drift(
    baseline_queries: list[str],
    incoming_queries: list[str],
    *,
    psi_threshold: float = 0.25,
    ks_alpha: float = 0.05,
) -> dict[str, Any]:
    """Compare incoming queries against baseline query distribution using PSI and KS test."""
    doc_freq: dict[str, int] = {}
    for q in baseline_queries:
        for tok in set(_tokenize(q)):
            doc_freq[tok] = doc_freq.get(tok, 0) + 1

    base_feats = extract_query_features(baseline_queries, baseline_doc_freq=doc_freq, is_baseline=True)
    inc_feats = extract_query_features(incoming_queries, baseline_doc_freq=doc_freq, is_baseline=False)

    features_report: dict[str, dict[str, Any]] = {}
    drifted_features: list[str] = []

    for feat_name, base_vals in base_feats.items():
        inc_vals = inc_feats[feat_name]
        psi = compute_psi(base_vals, inc_vals, bins=5)
        ks_d, ks_p = compute_ks_test(base_vals, inc_vals)
        is_drifted = (psi >= psi_threshold) or (ks_p < ks_alpha)
        if is_drifted:
            drifted_features.append(feat_name)
        features_report[feat_name] = {
            "psi": psi,
            "ks_statistic": ks_d,
            "ks_p_value": ks_p,
            "baseline_mean": round(sum(base_vals) / max(1, len(base_vals)), 3),
            "incoming_mean": round(sum(inc_vals) / max(1, len(inc_vals)), 3),
            "drift_flagged": is_drifted,
        }

    return {
        "baseline_count": len(baseline_queries),
        "incoming_count": len(incoming_queries),
        "psi_threshold": psi_threshold,
        "ks_alpha": ks_alpha,
        "drift_detected": len(drifted_features) > 0,
        "drifted_features": drifted_features,
        "features": features_report,
    }
