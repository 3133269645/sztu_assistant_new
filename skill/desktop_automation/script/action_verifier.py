# -*- coding: utf-8 -*-
"""Action verification helpers for desktop automation."""

from __future__ import annotations

import time
from typing import Any

from .app_control import list_windows
from .runtime_state import get_config
from .text_matching import (
    DEFAULT_HIGH_CONFIDENCE_SCORE_THRESHOLD,
    evaluate_candidate_confidence,
    rank_candidates,
)


def verify_window_target(target_name: str, timeout_ms: int = 2500, poll_interval_ms: int = 200) -> dict[str, Any]:
    deadline = time.time() + max(int(timeout_ms), 100) / 1000.0
    observations: list[dict[str, Any]] = []
    config = get_config()
    effective_threshold = float(config.get("target_match_threshold") or 0.3)
    ambiguity_gap_threshold = float(config.get("target_ambiguity_gap_threshold") or 0.08)
    verification_threshold = float(config.get("verification_match_threshold") or DEFAULT_HIGH_CONFIDENCE_SCORE_THRESHOLD)
    last_reason = "window_verification_timeout"
    while time.time() < deadline:
        windows_result = list_windows(limit=20)
        windows = windows_result.get("windows") or []
        ranked = rank_candidates(target_name, [{**item, "candidate_type": "application", "name": item.get("title")} for item in windows], limit=5)
        confidence = evaluate_candidate_confidence(
            ranked,
            effective_score_threshold=effective_threshold,
            ambiguity_gap_threshold=ambiguity_gap_threshold,
        )
        observation = {
            "ranked_candidates": ranked,
            "effective_candidates": confidence.get("effective_candidates") or [],
            "noise_candidates": confidence.get("noise_candidates") or [],
            "ambiguous": confidence.get("ambiguous"),
            "low_confidence": confidence.get("low_confidence"),
            "reason": confidence.get("reason"),
            "top_score": confidence.get("top_score"),
            "effective_score_threshold": confidence.get("effective_score_threshold"),
            "verification_match_threshold": verification_threshold,
            "filtered_out_count": confidence.get("filtered_out_count"),
        }
        observations.append(observation)
        matched = confidence.get("matched")
        if matched and float(matched.get("match_score") or 0.0) >= verification_threshold:
            return {
                "ok": True,
                "verified": True,
                "matched_target": matched,
                "observations": observations,
                "reason": "verified_window_target",
                "top_score": confidence.get("top_score"),
                "effective_score_threshold": confidence.get("effective_score_threshold"),
                "verification_match_threshold": verification_threshold,
            }
        if confidence.get("reason") == "no_effective_candidate":
            last_reason = "no_effective_window_candidate"
        elif confidence.get("reason") == "ambiguous_candidates":
            last_reason = "ambiguous_window_candidates"
        else:
            last_reason = "low_confidence_window_candidate"
        time.sleep(max(int(poll_interval_ms), 50) / 1000.0)
    return {
        "ok": False,
        "verified": False,
        "reason": last_reason,
        "observations": observations,
        "top_score": observations[-1].get("top_score") if observations else 0.0,
        "effective_score_threshold": effective_threshold,
        "verification_match_threshold": verification_threshold,
    }
