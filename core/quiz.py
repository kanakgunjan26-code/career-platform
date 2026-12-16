"""Exploratory career quiz: scoring and report building.

Important: this is NOT a validated psychometric instrument. It only orders career
clusters to explore. It always returns several clusters, never a single answer.
"""
from __future__ import annotations


def parse_weights(spec: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for part in spec.split(","):
        k, v = part.strip().split(":")
        out[k] = out.get(k, 0) + int(v)
    return out


def question_set(quiz: dict, stage: str) -> list[dict]:
    set_name = quiz["stage_map"].get(stage, "senior")
    return quiz["sets"][set_name]


def score(quiz: dict, stage: str, answers: list[int]) -> dict[str, int]:
    """answers[i] is the chosen option index for question i. Missing answers are skipped."""
    qs = question_set(quiz, stage)
    totals: dict[str, int] = {}
    for i, choice in enumerate(answers[: len(qs)]):
        opts = qs[i]["o"]
        if not 0 <= choice < len(opts):
            continue
        for k, v in parse_weights(opts[choice][1]).items():
            totals[k] = totals.get(k, 0) + v
    return totals


def top_clusters(totals: dict[str, int], n: int = 3) -> list[tuple[str, int]]:
    """Return up to n clusters. Ties are broken by id so output is stable.
    Always returns at least 2 clusters when any score exists, to avoid a single label."""
    ranked = sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    ranked = [kv for kv in ranked if kv[1] > 0]
    return ranked[: max(2, n)] if len(ranked) >= 2 else ranked
