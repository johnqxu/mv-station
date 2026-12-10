"""Tests for audio intelligence analyzer and LRC/SRT/plain lyrics parsers."""

from pathlib import Path
import numpy as np

from mv_studio.core.audio_analyzer import (
    _estimate_lrc_instrumental_gap_start,
    _find_effective_audio_end,
    _insert_instrumental_interlude_splits,
    _label_sections,
    _segment_sections,
    _snap_boundaries_to_lyrics,
    analyze_audio,
    parse_lyrics,
)
from mv_studio.schemas import LyricLine, MusicSection


def test_analyze_synthetic_audio_and_lrc(synthetic_song_wav: Path):
    lrc = """
    [00:01.00]前奏灯光慢慢亮起
    [00:08.50][00:13.50]副歌鼓点落下霓虹闪烁
    """
    structure = analyze_audio(synthetic_song_wav, "audio/test_song_120bpm.wav", lyrics_text=lrc)

    assert 23.5 <= structure.duration_s <= 24.5
    # 120 BPM (or half/double harmonic 60/240 depending on beat tracker) should be detected cleanly
    assert 55.0 <= structure.bpm <= 245.0
    assert len(structure.beats) >= 10
    assert len(structure.downbeats) >= 2
    assert len(structure.energy_curve) > 40
    assert len(structure.sections) >= 2
    assert len(structure.waveform_peaks) > 50
    assert structure.lyrics_alignment_source == "lrc"
    assert len(structure.lyrics) == 3
    assert structure.lyrics[1].text == "副歌鼓点落下霓虹闪烁"


def test_parse_srt_and_plain_lyrics():
    sections = [
        MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=4.0, avg_energy=0.2, peak_energy=0.3),
        MusicSection(id="sec_2", label="chorus_1", start_s=4.0, end_s=18.0, avg_energy=0.8, peak_energy=1.0),
        MusicSection(id="sec_3", label="outro", start_s=18.0, end_s=22.0, avg_energy=0.2, peak_energy=0.3),
    ]
    srt = """1
00:00:04,200 --> 00:00:08,500
第一句字幕

2
00:00:09,000 --> 00:00:14,000
第二句字幕
"""
    srt_lines, src = parse_lyrics(srt, duration_s=22.0, sections=sections)
    assert src == "srt"
    assert len(srt_lines) == 2
    assert srt_lines[0].start_s == 4.2

    plain = "第一行歌词\n第二行歌词\n第三行歌词"
    plain_lines, src_plain = parse_lyrics(plain, duration_s=22.0, sections=sections)
    assert src_plain == "plain_estimated"
    assert len(plain_lines) == 3
    assert plain_lines[0].start_s >= 4.0
    assert plain_lines[-1].end_s <= 18.0


def test_segment_sections_handles_positive_first_downbeat_and_tail_transition():
    sr = 22050
    duration_s = 30.0
    t = np.linspace(0.0, duration_s, int(sr * duration_s), endpoint=False)
    # Construct three contrasting spectral zones so labels change near the end too
    y = np.zeros_like(t, dtype=np.float32)
    m1 = t < 10.0
    m2 = (t >= 10.0) & (t < 22.0)
    m3 = t >= 22.0
    y[m1] = 0.2 * np.sin(2 * np.pi * 220.0 * t[m1])
    y[m2] = 0.7 * np.sin(2 * np.pi * 440.0 * t[m2]) + 0.3 * np.sin(2 * np.pi * 880.0 * t[m2])
    y[m3] = 0.25 * np.sin(2 * np.pi * 660.0 * t[m3])

    # First downbeat strictly > 0 so fix_frames pads an extra leading boundary
    downbeats = [round(1.0 + 2.0 * i, 2) for i in range(14)]
    rms_times = np.linspace(0.0, duration_s, 120)
    norm_rms = np.where((rms_times >= 10.0) & (rms_times < 22.0), 0.9, 0.25)

    sections = _segment_sections(y, sr, duration_s, downbeats, rms_times, norm_rms)
    assert len(sections) >= 2
    assert sections[0].start_s == 0.0
    assert sections[-1].end_s == duration_s
    for idx in range(1, len(sections)):
        assert sections[idx].start_s == sections[idx - 1].end_s


def test_label_sections_merges_march_chorus_and_detects_interlude():
    # Simulate strong-army-song style high-energy segments (median ~0.60, spread ~0.23)
    raw = [
        (0.0, 18.2, 0.527, 1.0),
        (18.2, 32.7, 0.451, 0.91),
        (32.7, 38.9, 0.59, 1.0),
        (38.9, 45.1, 0.609, 0.985),
        (45.1, 51.3, 0.677, 1.0),
        (51.3, 62.0, 0.44, 0.88),   # 10.7s instrumental interlude (no lyrics start here)
        (62.0, 72.0, 0.47, 0.92),   # verse_2
        (72.0, 82.0, 0.62, 1.0),
        (82.0, 94.0, 0.65, 1.0),
        (94.0, 114.0, 0.44, 0.95),  # outro
    ]
    lyrics = [
        LyricLine(start_s=18.5, end_s=25.0, text="主歌一"),
        LyricLine(start_s=33.0, end_s=48.0, text="副歌一"),
        LyricLine(start_s=62.5, end_s=70.0, text="主歌二"),
        LyricLine(start_s=72.5, end_s=92.0, text="副歌二"),
    ]
    sections = _label_sections(raw, 114.0, timed_lyrics=lyrics)
    labels = [s.label for s in sections]
    assert labels == ["intro", "verse_1", "chorus_1", "interlude_1", "verse_2", "chorus_2", "outro"]


def test_snap_boundaries_to_lyrics_interlude_and_no_silent_outro():
    lyrics = [
        LyricLine(start_s=17.60, end_s=22.20, text="第一句"),
        LyricLine(start_s=30.50, end_s=34.70, text="战旗上写满铁血荣光"),
        LyricLine(start_s=34.70, end_s=38.80, text="将士们 听党指挥"),
        LyricLine(start_s=47.10, end_s=55.30, text="为祖国 决胜疆场"),
        LyricLine(start_s=55.30, end_s=59.00, text="听吧 新征程号角吹响"),
        LyricLine(start_s=98.80, end_s=114.29, text="为祖国 决胜疆场"),
    ]
    snapped = _snap_boundaries_to_lyrics([0.0, 18.18, 32.69, 51.29, 100.94, 114.29], lyrics, 114.29)
    assert snapped == [0.0, 17.6, 34.7, 51.29, 98.8, 114.29]

    with_interlude = _insert_instrumental_interlude_splits(snapped, lyrics, 114.29)
    assert with_interlude == [0.0, 17.6, 34.7, 51.29, 55.3, 98.8, 114.29]

    rms_times = np.linspace(0.0, 114.29, 458)
    norm_rms = np.where(rms_times <= 108.8, 0.72, 0.01)
    eff_end = _find_effective_audio_end(rms_times, norm_rms, 114.29)
    assert 108.5 <= eff_end <= 109.5

    raw = [
        (0.0, 17.6, 0.45, 0.9),
        (17.6, 34.7, 0.43, 0.88),
        (34.7, 51.29, 0.65, 1.0),
        (51.29, 55.3, 0.50, 0.85),   # 4.01s instrumental turnaround -> interlude_1
        (55.3, 98.8, 0.46, 0.90),
        (98.8, 114.29, 0.68, 1.0),
    ]
    sections = _label_sections(
        raw,
        114.29,
        timed_lyrics=lyrics,
        effective_audio_end=eff_end,
        rms_times=rms_times,
        norm_rms=norm_rms,
        is_lrc=True,
    )
    labels = [s.label for s in sections]
    assert labels == ["intro", "verse_1", "chorus_1", "interlude_1", "verse_2", "chorus_2"]
    assert "outro" not in labels


def test_lrc_long_final_vocal_line_inserts_estimated_sung_tail_boundary():
    lyrics = [
        LyricLine(start_s=70.93, end_s=74.14, text="副歌第一句"),
        LyricLine(start_s=74.14, end_s=78.32, text="副歌第二句"),
        LyricLine(start_s=78.32, end_s=84.56, text="副歌第三句"),
        LyricLine(start_s=84.56, end_s=92.43, text="副歌第四句"),
        LyricLine(start_s=92.43, end_s=128.21, text="副歌末句拖音后进入长间奏"),
        LyricLine(start_s=128.21, end_s=135.30, text="下一段主歌"),
    ]
    splits = _insert_instrumental_interlude_splits(
        [0.0, 70.93, 95.388, 128.21, 156.36],
        lyrics,
        156.36,
        downbeats=[97.388],
        is_lrc=True,
    )

    assert splits == [0.0, 70.93, 95.388, 97.388, 128.21, 156.36]


def test_lrc_gap_estimate_resists_short_metadata_and_refrain_lines():
    spans = [
        2.83, 2.84, 2.84, 2.84, 2.84, 2.86, 3.13, 3.21, 3.28,
        4.18, 4.24, 4.38, 4.48, 6.24, 6.38, 6.41, 6.45,
        35.78,  # 副歌末句 + 长间奏
        6.50,
    ]
    lyrics = []
    start = 23.0
    for idx, span in enumerate(spans):
        end = round(start + span, 3)
        lyrics.append(LyricLine(start_s=round(start, 3), end_s=end, text=f"第{idx + 1}句"))
        start = end

    estimated = _estimate_lrc_instrumental_gap_start(
        lyrics,
        17,
        downbeats=[95.388, 97.036, 98.778],
    )

    assert estimated is not None
    assert estimated[0] == 97.036
    assert estimated[1] > 4.0
