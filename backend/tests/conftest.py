"""Pytest fixtures for isolated workspace and synthetic 120 BPM audio generation."""

from pathlib import Path
import numpy as np
import pytest
import soundfile as sf

from mv_studio.config import Settings
from mv_studio.core.workspace import WorkspaceManager


@pytest.fixture
def tmp_workspace(tmp_path: Path) -> tuple[Settings, WorkspaceManager]:
    repo_root = Path(__file__).resolve().parents[2]
    settings = Settings(repo_root=repo_root, workspace_dir=tmp_path)
    ws = WorkspaceManager(settings)
    ws.ensure_initialized()
    return settings, ws


@pytest.fixture
def synthetic_song_wav(tmp_path: Path) -> Path:
    """Generate a 24-second 120 BPM WAV with soft intro, energetic beat chorus, and soft outro."""
    sr = 22050
    duration_s = 24.0
    t = np.linspace(0, duration_s, int(sr * duration_s), endpoint=False)

    # Base harmonic pad
    y = 0.08 * np.sin(2 * np.pi * 220.0 * t) + 0.04 * np.sin(2 * np.pi * 330.0 * t)

    # Add 120 BPM click/kick impulses every 0.5s; stronger during chorus (8s..18s)
    beat_times = np.arange(0.5, duration_s, 0.5)
    for bt in beat_times:
        idx = int(bt * sr)
        pulse_len = min(int(0.08 * sr), len(y) - idx)
        if pulse_len <= 0:
            continue
        local_t = np.arange(pulse_len) / sr
        amp = 0.75 if 8.0 <= bt <= 18.0 else 0.25
        kick = amp * np.exp(-local_t * 35.0) * np.sin(2 * np.pi * 110.0 * local_t)
        y[idx : idx + pulse_len] += kick

    # Boost chorus harmonic richness
    chorus_mask = (t >= 8.0) & (t <= 18.0)
    y[chorus_mask] += 0.22 * np.sin(2 * np.pi * 440.0 * t[chorus_mask])

    y = np.clip(y, -0.95, 0.95).astype(np.float32)
    wav_path = tmp_path / "test_song_120bpm.wav"
    sf.write(str(wav_path), y, sr)
    return wav_path
