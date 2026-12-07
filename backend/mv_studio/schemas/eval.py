"""Validation, dual-variant comparison, and director evaluation log schemas."""

from typing import Literal
from pydantic import BaseModel, Field


class ValidationIssue(BaseModel):
    """Single validation finding against a storyboard."""

    severity: Literal["error", "warning"]
    shot_id: str | None = None
    code: str
    message: str


class ValidationReport(BaseModel):
    """Summary of storyboard timeline, beat alignment, and mode compliance checks."""

    valid: bool
    error_count: int = 0
    warning_count: int = 0
    beat_alignment_ratio: float = 0.0
    issues: list[ValidationIssue] = Field(default_factory=list)


class VariantMetrics(BaseModel):
    """Aggregate pacing and strategy metrics for one storyboard variant."""

    variant_id: str
    source_model: str
    shot_count: int = 0
    total_duration_s: float = 0.0
    avg_shot_duration_s: float = 0.0
    min_shot_duration_s: float = 0.0
    max_shot_duration_s: float = 0.0
    chorus_avg_duration_s: float | None = None
    beat_alignment_ratio: float = 0.0
    fl2v_ratio: float = 0.0
    avg_keyframes_per_shot: float = 0.0
    transition_distribution: dict[str, int] = Field(default_factory=dict)


class ShotDiffItem(BaseModel):
    """Aligned comparison row between variant A and variant B."""

    time_range: str
    shot_a_id: str | None = None
    shot_b_id: str | None = None
    shot_a_summary: str = ""
    shot_b_summary: str = ""
    differences: list[str] = Field(default_factory=list)


class DiffReport(BaseModel):
    """Full comparison report between two storyboard variants."""

    variant_a: str
    variant_b: str
    metrics_a: VariantMetrics
    metrics_b: VariantMetrics
    shot_diffs: list[ShotDiffItem] = Field(default_factory=list)


class EvalLogEntry(BaseModel):
    """Director critique log entry saved to eval/diff_log.jsonl."""

    timestamp: str
    variant_a: str
    variant_b: str | None = None
    critique: str
    tags: list[str] = Field(default_factory=list)
    metrics_snapshot: dict[str, VariantMetrics] = Field(default_factory=dict)
