"""Musical structure schemas extracted from audio and lyrics."""

import re
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator

SectionRole = Literal["intro", "verse", "pre_chorus", "chorus", "interlude", "bridge", "outro"]

_ROLE_ALIAS_MAP: dict[str, str] = {
    "intro": "intro",
    "前奏": "intro",
    "序曲": "intro",
    "verse": "verse",
    "主歌": "verse",
    "pre_chorus": "pre_chorus",
    "prechorus": "pre_chorus",
    "buildup": "pre_chorus",
    "build_up": "pre_chorus",
    "预副歌": "pre_chorus",
    "导歌": "pre_chorus",
    "chorus": "chorus",
    "副歌": "chorus",
    "高潮": "chorus",
    "drop": "chorus",
    "interlude": "interlude",
    "instrumental": "interlude",
    "solo": "interlude",
    "turnaround": "interlude",
    "间奏": "interlude",
    "过门": "interlude",
    "bridge": "bridge",
    "桥段": "bridge",
    "outro": "outro",
    "ending": "outro",
    "尾奏": "outro",
    "尾声": "outro",
}


def normalize_section_role(raw: Any) -> str:
    """Normalize arbitrary LLM role strings (including numbered labels or Chinese aliases) into SectionRole."""
    text = str(raw or "").strip().lower()
    text = re.sub(r"[\s-]+", "_", text)
    # Strip trailing numeric index such as verse_1, chorus_2
    stripped = re.sub(r"_[0-9]+$", "", text)
    for candidate in (text, stripped):
        if candidate in _ROLE_ALIAS_MAP:
            return _ROLE_ALIAS_MAP[candidate]
    for prefix, mapped in _ROLE_ALIAS_MAP.items():
        if stripped.startswith(prefix):
            return mapped
    return text


class EnergyPoint(BaseModel):
    """Normalized RMS energy sample at timestamp t."""

    t: float
    rms: float


class MusicSection(BaseModel):
    """Detected musical section aligned to downbeats."""

    id: str
    label: str
    start_s: float
    end_s: float
    avg_energy: float
    peak_energy: float
    mood: str = ""


class LyricLine(BaseModel):
    """Timed lyric line."""

    start_s: float
    end_s: float
    text: str


class SectionSnapshot(BaseModel):
    """Versioned snapshot of musical sections for undo/rollback."""

    version_id: str
    created_at: str
    source: Literal["auto_analyze", "llm_refine", "manual_edit"] = "auto_analyze"
    note: str = ""
    sections: list[MusicSection] = Field(default_factory=list)


class RefinedSectionItem(BaseModel):
    """Single refined musical section item returned by LLM semantic refinement."""

    role: SectionRole
    start_s: float
    end_s: float
    reason: str = ""

    @field_validator("role", mode="before")
    @classmethod
    def _normalize_role(cls, value: Any) -> str:
        return normalize_section_role(value)


class RefinedSectionsPlan(BaseModel):
    """Complete LLM semantic verification and refinement output for song sections."""

    summary: str = ""
    sections: list[RefinedSectionItem] = Field(default_factory=list)


class SectionReasonItem(BaseModel):
    """Alignment reasoning tied to a concrete MusicSection ID and label."""

    id: str
    label: str
    reason: str = ""


class SectionHistory(BaseModel):
    """History of musical section versions for a project."""

    active_version_id: str | None = None
    snapshots: list[SectionSnapshot] = Field(default_factory=list)


class MusicStructure(BaseModel):
    """Complete musical analysis skeleton persisted as analysis/music_structure.json."""

    schema_version: str = "1.0"
    audio_path: str
    duration_s: float
    sample_rate: int = 22050
    bpm: float
    beats: list[float] = Field(default_factory=list)
    downbeats: list[float] = Field(default_factory=list)
    energy_curve: list[EnergyPoint] = Field(default_factory=list)
    peaks: list[float] = Field(default_factory=list)
    sections: list[MusicSection] = Field(default_factory=list)
    lyrics: list[LyricLine] = Field(default_factory=list)
    lyrics_alignment_source: Literal["lrc", "srt", "plain_estimated", "none"] = "none"
    waveform_peaks: list[float] = Field(default_factory=list)
