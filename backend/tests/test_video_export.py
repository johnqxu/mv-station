"""End-to-end FFmpeg full-MV assembly, transitions, zero-drift, SRT, and Autopilot Step 5 tests."""

import asyncio
import json
import struct
import subprocess
import time
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

from mv_studio.api.app import create_app
from mv_studio.providers.upscaler import _find_binary
from mv_studio.providers.video_h3 import encode_rgb24_to_mp4
from mv_studio.schemas import (
    KeyframeItem,
    LyricLine,
    MusicSection,
    MusicStructure,
    Shot,
    StoryboardDocument,
    TransitionSpec,
)
from tests.test_stage_locks_and_autopilot import (
    _FakeAutopilotGallery,
    _FakeAutopilotLLM,
    _FakeImageProvider,
    _FakeVideoProvider,
)


def _write_png(path: Path, width: int = 320, height: int = 180, rgb: tuple[int, int, int] = (200, 90, 40)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    compressed = zlib.compress(raw, level=1)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png_bytes = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")
    path.write_bytes(png_bytes)


def _ffprobe_info(mp4_path: Path) -> dict:
    ffprobe = _find_binary("ffprobe")
    assert ffprobe, "ffprobe is required for export tests"
    out = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(mp4_path),
        ],
        text=True,
    )
    return json.loads(out)


def test_full_mv_export_transitions_zero_drift_srt_rough_cut_and_crud(
    tmp_workspace,
    synthetic_song_wav: Path,
):
    settings, ws = tmp_workspace
    app = create_app(settings)

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            res = client.post(
                "/api/projects",
                data={"title": "Full Export MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert res.status_code == 200
        slug = res.json()["project"]["slug"]

        pdir = ws.project_dir(slug)

        # Create 3 aligned MP4 clips (total 7.5s with mixed transitions) + 1 L2 image fallback (shot 4)
        async def _make_clips():
            w, h, fps = 320, 180, 24
            for fname, dur_s, rgb in (
                ("videos/shot_001_v1_1.mp4", 2.5, b"\x90\x20\x20"),
                ("videos/shot_002_v1_2.mp4", 2.5, b"\x20\x90\x30"),
                ("videos/shot_003_v1_3.mp4", 2.0, b"\x20\x40\xa0"),
            ):
                frames = int(round(dur_s * fps))
                rgb_file = pdir / f".{Path(fname).stem}.rgb"
                rgb_file.parent.mkdir(parents=True, exist_ok=True)
                rgb_file.write_bytes((rgb * (w * h)) * frames)
                await encode_rgb24_to_mp4(rgb_file, pdir / fname, width=w, height=h, fps=fps)
                rgb_file.unlink(missing_ok=True)

        asyncio.run(_make_clips())
        _write_png(pdir / "keyframes" / "shot_004_kf_1_v1_4.png", width=320, height=180)

        music = MusicStructure(
            audio_path="audio/song.wav",
            duration_s=9.0,
            bpm=120.0,
            beats=[round(i * 0.5, 2) for i in range(19)],
            sections=[MusicSection(id="sec_1", label="verse", start_s=0.0, end_s=9.0, avg_energy=0.6, peak_energy=0.8)],
            lyrics=[
                LyricLine(start_s=0.5, end_s=4.0, text="第一句雄壮歌词"),
                LyricLine(start_s=4.5, end_s=8.5, text="第二句副歌高潮"),
            ],
        )
        ws.save_music_structure(slug, music)

        doc = StoryboardDocument(
            project_slug=slug,
            variant_id="v1",
            shots=[
                Shot(
                    id="shot_001",
                    index=1,
                    section_id="sec_1",
                    start_s=0.0,
                    end_s=2.5,
                    visual_desc="第一镜",
                    transition_in=TransitionSpec(type="fade_black", duration_s=0.3),
                    transition_out=TransitionSpec(type="flash_white", duration_s=0.4),
                    video={"aligned_mp4": "videos/shot_001_v1_1.mp4", "width": 320, "height": 180, "status": "ready"},
                ),
                Shot(
                    id="shot_002",
                    index=2,
                    section_id="sec_1",
                    start_s=2.5,
                    end_s=5.0,
                    visual_desc="第二镜",
                    transition_in=TransitionSpec(type="flash_white", duration_s=0.4),
                    transition_out=TransitionSpec(type="whip_blur", duration_s=0.4),
                    video={"aligned_mp4": "videos/shot_002_v1_2.mp4", "width": 320, "height": 180, "status": "ready"},
                ),
                Shot(
                    id="shot_003",
                    index=3,
                    section_id="sec_1",
                    start_s=5.0,
                    end_s=7.0,
                    visual_desc="第三镜",
                    transition_in=TransitionSpec(type="whip_blur", duration_s=0.4),
                    transition_out=TransitionSpec(type="crossfade", duration_s=0.4),
                    video={"aligned_mp4": "videos/shot_003_v1_3.mp4", "width": 320, "height": 180, "status": "ready"},
                ),
                Shot(
                    id="shot_004",
                    index=4,
                    section_id="sec_1",
                    start_s=7.0,
                    end_s=9.0,
                    visual_desc="第四镜（关键帧垫片粗剪）",
                    transition_in=TransitionSpec(type="crossfade", duration_s=0.4),
                    transition_out=TransitionSpec(type="fade_black", duration_s=0.3),
                    keyframes=[
                        KeyframeItem(
                            id="shot_004_kf_1",
                            role="first_frame",
                            desc="垫片关键帧",
                            selected_keyframe="keyframes/shot_004_kf_1_v1_4.png",
                            image_confirmed=True,
                        )
                    ],
                ),
            ],
        )
        ws.save_variant(slug, doc, activate=True)

        # Strict mode (allow_rough_cut=False) must reject shot_004
        r_strict = client.post(
            f"/api/projects/{slug}/exports/render",
            json={"allow_rough_cut": False},
        )
        assert r_strict.status_code == 400
        assert "#04" in r_strict.json()["detail"]

        # Rough-cut export with 720p + transitions + SRT
        r_start = client.post(
            f"/api/projects/{slug}/exports/render",
            json={
                "resolution": "720p",
                "apply_transitions": True,
                "allow_rough_cut": True,
                "export_srt": True,
                "filename_stem": "rough_cut_test",
            },
        )
        assert r_start.status_code == 200
        assert r_start.json()["already_running"] is False

        deadline = time.time() + 25.0
        done_status = None
        while time.time() < deadline:
            cur = client.get(f"/api/projects/{slug}/exports/status").json()
            job = cur.get("job")
            if job and job["status"] != "running":
                done_status = cur
                break
            time.sleep(0.15)

        assert done_status is not None
        job = done_status["job"]
        assert job["status"] == "completed", f"Export failed: {job}"
        rec = job["record"]
        assert rec["filename"] == "rough_cut_test.mp4"
        assert rec["l3_count"] == 3
        assert rec["fallback_count"] == 1
        assert rec["width"] == 1280 and rec["height"] == 720

        out_mp4 = pdir / rec["rel_path"]
        out_srt = pdir / rec["srt_rel_path"]
        assert out_mp4.is_file()
        assert out_srt.is_file()
        assert "第一句雄壮歌词" in out_srt.read_text(encoding="utf-8")

        probe = _ffprobe_info(out_mp4)
        codecs = {s["codec_type"]: s["codec_name"] for s in probe["streams"]}
        assert codecs.get("video") == "h264"
        assert codecs.get("audio") == "aac"
        exported_dur = float(probe["format"]["duration"])
        # Zero cumulative xfade drift verification (target is 9.0s, tolerance < 0.2s)
        assert abs(exported_dur - 9.0) < 0.2, f"Unexpected exported duration {exported_dur} vs 9.0s"

        # Download & list & delete endpoints
        dl_res = client.get(f"/api/projects/{slug}/exports/{rec['filename']}/download")
        assert dl_res.status_code == 200
        assert "attachment;" in dl_res.headers.get("content-disposition", "")
        assert len(dl_res.content) == out_mp4.stat().st_size

        list_res = client.get(f"/api/projects/{slug}/exports").json()
        assert len(list_res["exports"]) == 1

        del_res = client.delete(f"/api/projects/{slug}/exports/{rec['filename']}")
        assert del_res.status_code == 200
        assert del_res.json()["exports"] == []
        assert not out_mp4.exists()
        assert not out_srt.exists()


def test_autopilot_stop_after_step_5_produces_export(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _FakeAutopilotLLM()
    app.state.image_provider = _FakeImageProvider()
    fake_video = _FakeVideoProvider(delay_s=0.01)
    app.state.video_provider = fake_video
    app.state.video_jobs.provider = fake_video
    app.state.gallery_provider = _FakeAutopilotGallery(tmp_path / "missing_gal")

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            res = client.post(
                "/api/projects",
                data={"title": "Autopilot To Step5", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        slug = res.json()["project"]["slug"]

        r_auto = client.post(
            f"/api/projects/{slug}/autopilot/start",
            json={
                "stop_after_step": 5,
                "use_ref_gallery": False,
                "export_resolution": "source",
            },
        )
        assert r_auto.status_code == 200

        deadline = time.time() + 25.0
        final_job = None
        while time.time() < deadline:
            cur = client.get(f"/api/projects/{slug}/autopilot/status").json()["job"]
            if cur and cur["status"] != "running":
                final_job = cur
                break
            time.sleep(0.1)

        assert final_job is not None
        assert final_job["status"] == "completed", f"Autopilot step 5 failed: {final_job}"
        assert final_job["export_rel_path"]
        exps = client.get(f"/api/projects/{slug}/exports").json()["exports"]
        assert len(exps) == 1
        assert exps[0]["rel_path"] == final_job["export_rel_path"]
