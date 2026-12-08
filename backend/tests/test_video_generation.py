"""Unit, streaming SSE, FFmpeg alignment, and API lifecycle tests for Step 4 H3 Video."""

import asyncio
import base64
import json
import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from mv_studio.api.app import create_app
from mv_studio.core.workspace import utc_now_iso
from mv_studio.providers.base import VideoGenRequest, VideoGenResult, VideoProgressCallback
from mv_studio.providers.upscaler import _find_binary
from mv_studio.providers.video_h3 import (
    H3VideoProvider,
    align_video_to_duration,
    encode_rgb24_to_mp4,
    pick_h3_num_frames,
    resolve_video_dimensions,
)
from mv_studio.schemas import (
    KeyframeItem,
    KeyframeStrategy,
    MusicSection,
    MusicStructure,
    Shot,
    StoryboardDocument,
)


def _ffprobe_stream(mp4_path: Path) -> dict[str, object]:
    ffprobe = _find_binary("ffprobe")
    assert ffprobe, "ffprobe binary is required for video tests"
    out = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=codec_name,width,height,nb_frames,duration",
            "-of",
            "json",
            str(mp4_path),
        ],
        text=True,
    )
    return json.loads(out)["streams"][0]


def test_h3_frame_ladder_and_32_aligned_dimensions():
    assert pick_h3_num_frames(0.8, "turbo_preview") == 22
    assert pick_h3_num_frames(3.6, "turbo_preview") == 90
    assert pick_h3_num_frames(12.0, "turbo_preview") == 90
    assert pick_h3_num_frames(6.5, "standard") == 158
    assert pick_h3_num_frames(9.5, "cinema") == 226

    for aspect in ("16:9", "9:16", "1:1"):
        for tier in ("turbo_preview", "standard", "cinema"):
            w, h = resolve_video_dimensions(aspect, tier)  # type: ignore[arg-type]
            assert w % 32 == 0 and h % 32 == 0
            assert 256 <= w <= 1280 and 256 <= h <= 1280


@pytest.mark.asyncio
async def test_ffmpeg_duration_alignment_preserves_fl2v_tail(tmp_path: Path):
    w, h, frames, fps = 256, 256, 24, 24
    rgb_path = tmp_path / "sample.rgb"
    frame_bytes = w * h * 3
    # First 23 dark frames, final frame bright red to confirm end frame survives FL2V scaling
    dark = b"\x08\x08\x10" * (w * h)
    bright_red = b"\xf8\x10\x10" * (w * h)
    rgb_path.write_bytes(dark * (frames - 1) + bright_red)
    assert rgb_path.stat().st_size == frame_bytes * frames

    raw_mp4 = tmp_path / "raw.mp4"
    await encode_rgb24_to_mp4(rgb_path, raw_mp4, width=w, height=h, fps=fps)
    raw_info = _ffprobe_stream(raw_mp4)
    assert raw_info["codec_name"] == "h264"
    assert abs(float(raw_info["duration"]) - 1.0) < 0.08

    # FL2V: stretch 1.0s -> 2.4s using setpts (must NOT trim closing frame)
    fl2v_mp4 = tmp_path / "fl2v_aligned.mp4"
    _path, factor = await align_video_to_duration(
        raw_mp4=raw_mp4,
        aligned_mp4=fl2v_mp4,
        actual_duration_s=1.0,
        target_duration_s=2.4,
        mode="fl2v",
        fps=fps,
    )
    assert factor == pytest.approx(1.0 / 2.4, abs=0.01)
    fl2v_info = _ffprobe_stream(fl2v_mp4)
    assert abs(float(fl2v_info["duration"]) - 2.4) < 0.12

    # I2V: slight excess tail (1.5s -> 1.1s) should trim cleanly with speed_factor=1.0
    rgb_36 = tmp_path / "sample36.rgb"
    rgb_36.write_bytes(dark * 36)
    raw_36 = tmp_path / "raw36.mp4"
    await encode_rgb24_to_mp4(rgb_36, raw_36, width=w, height=h, fps=fps)
    i2v_mp4 = tmp_path / "i2v_aligned.mp4"
    _path2, i2v_factor = await align_video_to_duration(
        raw_mp4=raw_36,
        aligned_mp4=i2v_mp4,
        actual_duration_s=1.5,
        target_duration_s=1.1,
        mode="i2v",
        fps=fps,
    )
    assert i2v_factor == 1.0
    i2v_info = _ffprobe_stream(i2v_mp4)
    assert abs(float(i2v_info["duration"]) - 1.1) < 0.1


@pytest.mark.asyncio
async def test_h3_streaming_sse_decoder_mixed_chunks_and_large_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    w, h, frames = 256, 256, 2
    rgb_payload = (b"\x14\x64\xc8" * (w * h)) * frames
    assert len(rgb_payload) == 393216  # > 384 KB raw -> > 524 KB base64 (> 262 KB threshold)
    b64_data = base64.b64encode(rgb_payload).decode("ascii")

    # Force Chunk 1 to contain both a progress SSE event AND the opening prefix of complete
    sse_bytes = (
        b'data: {"type":"progress","stage":"Encoding prompt","step":0,"total":4}\n\n'
        + f'data: {{"type":"complete","width":{w},"height":{h},"frames":{frames},"fps":24,"format":"rgb8","data":"{b64_data}","audio_data":"QUJDRA==","done":true}}\n\n'.encode("utf-8")
    )

    class _ChunkedByteStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            # Split arbitrarily at odd byte sizes across progress/complete/tail boundaries
            yield sse_bytes[:140]
            step = 70000
            for pos in range(140, len(sse_bytes), step):
                yield sse_bytes[pos : pos + step]

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            status_code=200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkedByteStream(),
        )
    )
    orig_async_client = httpx.AsyncClient

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr("mv_studio.providers.video_h3.httpx.AsyncClient", _patched_client)

    img_path = tmp_path / "kf1.png"
    img_path.write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")
    out_mp4 = tmp_path / "streamed.mp4"

    progress_events: list[tuple[str, int, int]] = []

    def _on_progress(stage: str, step: int, total: int) -> None:
        progress_events.append((stage, step, total))

    provider = H3VideoProvider(base_url="http://127.0.0.1:11234")
    res = await provider.generate(
        VideoGenRequest(
            mode="i2v",
            prompt="测试流式视频",
            duration_s=1.0,
            width=w,
            height=h,
            first_frame_path=str(img_path),
            quality_preset="turbo_preview",
            seed=7,
            output_mp4_path=str(out_mp4),
        ),
        on_progress=_on_progress,
    )

    assert any(st == "Encoding prompt" and s == 0 and t == 4 for st, s, t in progress_events)
    assert out_mp4.is_file()
    info = _ffprobe_stream(out_mp4)
    assert info["codec_name"] == "h264"
    assert int(info["width"]) == w
    assert int(info["height"]) == h
    assert res.frames == frames


class _FakeVideoProvider:
    supported_modes = {"t2v", "i2v", "fl2v"}
    fps = 24

    def __init__(self, delay_s: float = 0.02) -> None:
        self.delay_s = delay_s
        self.calls: list[VideoGenRequest] = []

    async def generate(
        self,
        req: VideoGenRequest,
        on_progress: VideoProgressCallback | None = None,
    ) -> VideoGenResult:
        self.calls.append(req)
        if on_progress:
            on_progress("Generating", 1, 2)
        await asyncio.sleep(self.delay_s)
        if on_progress:
            on_progress("Decoding video", 2, 2)

        w, h, frames = 256, 256, 12
        out_path = Path(req.output_mp4_path)
        rgb_path = out_path.with_suffix(".rgb")
        rgb_path.write_bytes((b"\x20\x90\x60" * (w * h)) * frames)
        try:
            await encode_rgb24_to_mp4(rgb_path, out_path, width=w, height=h, fps=self.fps)
        finally:
            rgb_path.unlink(missing_ok=True)
        return VideoGenResult(
            mp4_path=str(out_path),
            actual_duration_s=frames / self.fps,
            fps=self.fps,
            frames=frames,
        )


def _poll_until_idle(client: TestClient, slug: str, timeout_s: float = 8.0) -> list[dict]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        res = client.get(f"/api/projects/{slug}/video-jobs")
        assert res.status_code == 200
        jobs = res.json()["jobs"]
        if jobs and all(j["status"] in {"completed", "failed", "cancelled"} for j in jobs):
            return jobs
        time.sleep(0.08)
    raise AssertionError("Timed out waiting for background video jobs to finish")


def test_video_api_lifecycle_errors_takes_batch_and_cancel(tmp_workspace, synthetic_song_wav):
    settings, ws = tmp_workspace
    app = create_app(settings)
    fake_provider = _FakeVideoProvider(delay_s=0.03)
    app.state.video_provider = fake_provider

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Video Step4 Test", "mode": "narrative_mv", "aspect_ratio": "16:9"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]
        pdir = ws.project_dir(slug)

        ws.save_music_structure(
            slug,
            MusicStructure(
                audio_path=str(synthetic_song_wav),
                duration_s=9.0,
                bpm=120.0,
                beats=[0.5, 1.0, 2.0, 4.0, 6.0, 8.0],
                sections=[
                    MusicSection(
                        id="verse_1",
                        label="verse_1",
                        start_s=0.0,
                        end_s=6.0,
                        avg_energy=0.4,
                        peak_energy=0.6,
                        mood="温暖怀旧",
                    ),
                    MusicSection(
                        id="chorus_1",
                        label="chorus_1",
                        start_s=6.0,
                        end_s=9.0,
                        avg_energy=0.8,
                        peak_energy=0.95,
                        mood="激昂",
                    ),
                ],
            ),
        )

        # shot_001: 1_frame_i2v without image initially -> 400
        # shot_002: 2_frame_fl2v with only 1 image -> 400
        # shot_003: 0_frame_t2v -> ready with 0 keyframes
        (pdir / "keyframes").mkdir(parents=True, exist_ok=True)
        (pdir / "keyframes/shot_002_kf_1.png").write_bytes(b"\x89PNG\r\n\x1a\nKF21")

        doc = StoryboardDocument(
            variant_id="v1",
            created_at=utc_now_iso(),
            generator="manual_edit",
            approved=True,
            shots=[
                Shot(
                    id="shot_001",
                    index=1,
                    section_id="verse_1",
                    start_s=0.0,
                    end_s=2.0,
                    lyric="第一句歌词",
                    visual_desc="晨雾港口少年推门走出",
                    keyframe_strategy=KeyframeStrategy(count=1, video_mode="i2v"),
                    keyframes=[KeyframeItem(id="shot_001_kf_1", role="first_frame", desc="推门首帧")],
                ),
                Shot(
                    id="shot_002",
                    index=2,
                    section_id="verse_1",
                    start_s=2.0,
                    end_s=5.0,
                    lyric="第二句歌词",
                    visual_desc="甲板远景推向近景特写",
                    keyframe_strategy=KeyframeStrategy(count=2, video_mode="fl2v"),
                    keyframes=[
                        KeyframeItem(
                            id="shot_002_kf_1",
                            role="first_frame",
                            desc="甲板远景",
                            selected_keyframe="keyframes/shot_002_kf_1.png",
                        ),
                        KeyframeItem(id="shot_002_kf_2", role="last_frame", desc="面部特写"),
                    ],
                ),
                Shot(
                    id="shot_003",
                    index=3,
                    section_id="chorus_1",
                    start_s=5.0,
                    end_s=7.5,
                    lyric="副歌爆发",
                    visual_desc="金色浪花翻涌航拍",
                    keyframe_strategy=KeyframeStrategy(count=1, video_mode="t2v"),
                    keyframes=[],
                ),
            ],
        )
        ws.save_variant(slug, doc, activate=True)

        # 1. Missing required keyframe guards return 400
        bad_i2v = client.post(f"/api/projects/{slug}/shots/shot_001/video/generate", json={})
        assert bad_i2v.status_code == 400
        assert "关键帧" in bad_i2v.json()["detail"]

        bad_fl2v = client.post(f"/api/projects/{slug}/shots/shot_002/video/generate", json={})
        assert bad_fl2v.status_code == 400
        assert "2 张关键帧" in bad_fl2v.json()["detail"]

        # 2. Provide keyframe image for shot_001, generate take #1 -> L3
        (pdir / "keyframes/shot_001_kf_1.png").write_bytes(b"\x89PNG\r\n\x1a\nKF11")
        sb_doc = ws.load_active_storyboard(slug)
        assert sb_doc is not None
        sb_doc.shots[0].keyframes[0].selected_keyframe = "keyframes/shot_001_kf_1.png"
        sb_doc.shots[0].keyframes[0].status = "ready"
        ws.save_variant(slug, sb_doc, activate=True)

        gen_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/generate",
            json={"quality_preset": "turbo_preview", "seed": 11},
        )
        assert gen_res.status_code == 200
        job_data = gen_res.json()["job"]
        assert job_data["mode"] == "i2v"

        finished_jobs = _poll_until_idle(client, slug)
        assert finished_jobs[0]["status"] == "completed"

        sb1 = client.get(f"/api/projects/{slug}/storyboard").json()
        shot1 = sb1["resolved_shots"][0]
        assert shot1["media_level"] == "L3"
        assert shot1["preview_video_url"].endswith(".mp4")
        assert len(shot1["video"]["generated_candidates"]) == 1
        take_1 = shot1["video"]["aligned_mp4"]

        media_res = client.get(shot1["preview_video_url"])
        assert media_res.status_code == 200
        assert len(media_res.content) > 500

        # 3. Generate take #2 and switch back to take #1 + transition
        gen_res2 = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/generate",
            json={"prompt": "镜头更缓慢推近主体", "quality_preset": "standard", "seed": 22},
        )
        assert gen_res2.status_code == 200
        _poll_until_idle(client, slug)

        sb2 = client.get(f"/api/projects/{slug}/storyboard").json()
        shot1_v2 = sb2["resolved_shots"][0]
        assert len(shot1_v2["video"]["generated_candidates"]) == 2
        take_2 = shot1_v2["video"]["aligned_mp4"]
        assert take_2 != take_1

        upd = client.put(
            f"/api/projects/{slug}/shots/shot_001/video",
            json={
                "selected_aligned_mp4": take_1,
                "transition_in": "crossfade",
                "transition_duration_s": 0.6,
            },
        )
        assert upd.status_code == 200
        upd_shot = upd.json()["resolved_shots"][0]
        assert upd_shot["video"]["aligned_mp4"] == take_1
        assert upd_shot["transition_in"]["type"] == "crossfade"
        assert upd_shot["transition_in"]["duration_s"] == pytest.approx(0.6)

        # 4. Delete video drops shot cleanly back to L2
        del_res = client.delete(f"/api/projects/{slug}/shots/shot_001/video")
        assert del_res.status_code == 200
        assert del_res.json()["resolved_shots"][0]["media_level"] == "L2"

        # 5. Batch generate (skips incomplete shot_002, queues shot_001 & shot_003), cancel shot_003 while queued
        fake_provider.delay_s = 0.25
        batch_res = client.post(
            f"/api/projects/{slug}/videos/generate-batch",
            json={"quality_preset": "turbo_preview", "overwrite": True},
        )
        assert batch_res.status_code == 200
        batch_json = batch_res.json()
        assert batch_json["queued_count"] == 2
        assert len(batch_json["skipped"]) == 1
        assert batch_json["skipped"][0]["shot_id"] == "shot_002"

        shot3_job = next(j for j in batch_json["jobs"] if j["shot_id"] == "shot_003")
        cancel_res = client.post(f"/api/projects/{slug}/video-jobs/{shot3_job['job_id']}/cancel")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["job"]["status"] == "cancelled"

        final_jobs = _poll_until_idle(client, slug, timeout_s=10.0)
        by_shot = {j["shot_id"]: j["status"] for j in final_jobs}
        assert by_shot["shot_003"] == "cancelled"
        assert by_shot["shot_001"] == "completed"


class _FakeImageProvider:
    supports_multi_reference = True
    max_references = 16

    async def generate(self, req):
        out = Path(req.output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x01" * 48)
        return str(out)


class _RecordingVideoPromptLLM:
    default_model = "fake-qwen4-video-vl"

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
        self.calls.append(
            {
                "schema": schema.__name__,
                "images": list(images) if images else [],
                "user_prompt": user_prompt,
                "system_prompt": system_prompt,
            }
        )
        if schema.__name__ == "VideoPromptCoCreateLLMOutput":
            if "空patch救援" in user_prompt:
                return schema.model_validate(
                    {
                        "reply": "已为你放慢首尾推进速度并加强雾效流动感。",
                        "prompt_patch": {},
                        "quick_replies": ["再加强一点光照"],
                    }
                )
            return schema.model_validate(
                {
                    "reply": "已结合首尾帧画面微调慢推节奏与晨曦渐变。",
                    "prompt_patch": {
                        "video_prompt": "缓慢稳步前推运镜，从清晨薄雾营房平滑过渡至逆光旗杆与迷彩越野车特写，光影丝滑渐变。",
                        "motion_notes": "前段稳态，中后段匀速前推",
                    },
                    "quick_replies": ["结尾再稳一点", "增加晨雾漂浮"],
                }
            )
        if schema.__name__ == "VideoPromptPatch":
            return schema.model_validate(
                {
                    "video_prompt": "自动救援同步：极缓慢推进镜头并柔和展现晨雾与光线渐变。",
                    "motion_notes": "救援合并同步",
                }
            )
        return schema.model_validate({})


def test_keyframe_confirmation_disk_history_and_step4_confirmation_guard(
    tmp_workspace, synthetic_song_wav
):
    settings, ws = tmp_workspace
    app = create_app(settings)
    fake_video = _FakeVideoProvider(delay_s=0.02)
    app.state.video_provider = fake_video
    app.state.image_provider = _FakeImageProvider()

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Confirm Lock Test", "mode": "narrative_mv"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]
        pdir = ws.project_dir(slug)

        ws.save_music_structure(
            slug,
            MusicStructure(
                audio_path=str(synthetic_song_wav),
                duration_s=6.0,
                bpm=120.0,
                beats=[0.5, 1.0, 2.0, 4.0],
                sections=[
                    MusicSection(
                        id="verse_1",
                        label="verse_1",
                        start_s=0.0,
                        end_s=6.0,
                        avg_energy=0.5,
                        peak_energy=0.7,
                        mood="破晓",
                    )
                ],
            ),
        )

        # Put an earlier orphan history PNG on disk that isn't listed in active JSON yet
        (pdir / "keyframes").mkdir(parents=True, exist_ok=True)
        old_kf1 = pdir / "keyframes/shot_001_kf_1_v1_1244250351.png"
        old_kf1.write_bytes(b"\x89PNG\r\n\x1a\nOLDHIST1")
        tail_kf2 = pdir / "keyframes/shot_001_kf_2_v1_888.png"
        tail_kf2.write_bytes(b"\x89PNG\r\n\x1a\nTAILKF2")

        ws.save_variant(
            slug,
            StoryboardDocument(
                variant_id="v1",
                created_at=utc_now_iso(),
                generator="manual_edit",
                approved=True,
                shots=[
                    Shot(
                        id="shot_001",
                        index=1,
                        section_id="verse_1",
                        start_s=0.0,
                        end_s=3.0,
                        lyric="晨光",
                        visual_desc="晨雾营区推进",
                        keyframe_strategy=KeyframeStrategy(count=2, video_mode="fl2v"),
                        keyframes=[
                            KeyframeItem(
                                id="shot_001_kf_1",
                                role="first_frame",
                                desc="首帧远景",
                                image_prompt="首帧生图提示词",
                                desc_confirmed=True,
                                prompt_confirmed=True,
                            ),
                            KeyframeItem(
                                id="shot_001_kf_2",
                                role="last_frame",
                                desc="尾帧近景",
                                selected_keyframe="keyframes/shot_001_kf_2_v1_888.png",
                                generated_candidates=["keyframes/shot_001_kf_2_v1_888.png"],
                                status="ready",
                                image_confirmed=False,
                            ),
                        ],
                    )
                ],
            ),
            activate=True,
        )

        # Generating a new image sets image_confirmed=False & surfaces BOTH old disk file + new file
        gen_img = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/generate-image",
            json={"use_reference": False},
        )
        assert gen_img.status_code == 200
        kf1_data = gen_img.json()["keyframe"]
        assert kf1_data["image_confirmed"] is False
        assert "keyframes/shot_001_kf_1_v1_1244250351.png" in kf1_data["generated_candidates"]
        assert len(kf1_data["generated_candidates"]) == 2
        assert "keyframes/shot_001_kf_1_v1_1244250351.png" in gen_img.json()["resolved_shots"][0]["history_keyframe_images"]

        # Unconfirmed keyframes are rejected when require_confirmed_keyframes=True
        rej_both = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/generate",
            json={"require_confirmed_keyframes": True},
        )
        assert rej_both.status_code == 400
        assert "尚未确认锁定" in rej_both.json()["detail"]

        # Batch generate also skips unconfirmed shots cleanly
        batch_skip = client.post(
            f"/api/projects/{slug}/videos/generate-batch",
            json={"require_confirmed_keyframes": True},
        )
        assert batch_skip.status_code == 200
        assert batch_skip.json()["queued_count"] == 0
        assert len(batch_skip.json()["skipped"]) == 1

        # Path traversal guard rejects reading outside keyframes/
        bad_sel = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/select-image",
            json={"selected_keyframe": "../project.json", "confirm": True},
        )
        assert bad_sel.status_code == 400

        # Director picks the OLD historical image on disk and locks it for first_frame
        sel1 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/select-image",
            json={
                "selected_keyframe": "keyframes/shot_001_kf_1_v1_1244250351.png",
                "confirm": True,
            },
        )
        assert sel1.status_code == 200
        assert sel1.json()["keyframe"]["selected_keyframe"] == "keyframes/shot_001_kf_1_v1_1244250351.png"
        assert sel1.json()["keyframe"]["image_confirmed"] is True

        # Now generation still rejects specifically because last_frame isn't confirmed yet
        rej_tail = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/generate",
            json={"require_confirmed_keyframes": True},
        )
        assert rej_tail.status_code == 400
        assert "尾帧" in rej_tail.json()["detail"]

        # Confirm tail frame -> generation starts and uses the EXACT historical selected image!
        sel2 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_2/select-image",
            json={"confirm": True},
        )
        assert sel2.status_code == 200
        assert sel2.json()["keyframe"]["image_confirmed"] is True

        ok_gen = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/generate",
            json={"require_confirmed_keyframes": True, "seed": 9},
        )
        assert ok_gen.status_code == 200
        jobs = _poll_until_idle(client, slug)
        assert jobs[0]["status"] == "completed"
        assert fake_video.calls[-1].first_frame_path.endswith("shot_001_kf_1_v1_1244250351.png")
        assert fake_video.calls[-1].last_frame_path.endswith("shot_001_kf_2_v1_888.png")


def test_video_motion_prompt_cocreate_multimodal_and_rescue(
    tmp_workspace, synthetic_song_wav
):
    settings, ws = tmp_workspace
    app = create_app(settings)
    llm = _RecordingVideoPromptLLM()
    app.state.llm_provider = llm

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Video CoCreate Test", "mode": "narrative_mv"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        slug = create_res.json()["project"]["slug"]
        pdir = ws.project_dir(slug)
        (pdir / "keyframes").mkdir(parents=True, exist_ok=True)
        (pdir / "keyframes/kf1.png").write_bytes(b"\x89PNG\r\n\x1a\nKF1")
        (pdir / "keyframes/kf2.png").write_bytes(b"\x89PNG\r\n\x1a\nKF2")

        ws.save_music_structure(
            slug,
            MusicStructure(
                audio_path=str(synthetic_song_wav),
                duration_s=6.0,
                bpm=120.0,
                beats=[0.5, 1.0, 2.0, 4.0],
                sections=[
                    MusicSection(
                        id="verse_1",
                        label="verse_1",
                        start_s=0.0,
                        end_s=6.0,
                        avg_energy=0.5,
                        peak_energy=0.7,
                        mood="温暖怀旧",
                    )
                ],
            ),
        )
        ws.save_variant(
            slug,
            StoryboardDocument(
                variant_id="v1",
                created_at=utc_now_iso(),
                generator="manual_edit",
                approved=True,
                shots=[
                    Shot(
                        id="shot_001",
                        index=1,
                        section_id="verse_1",
                        start_s=0.0,
                        end_s=4.0,
                        lyric="晨光",
                        visual_desc="晨雾营区缓推镜头",
                        camera_move="slow_push_in",
                        keyframe_strategy=KeyframeStrategy(count=2, video_mode="fl2v"),
                        keyframes=[
                            KeyframeItem(
                                id="shot_001_kf_1",
                                role="first_frame",
                                desc="远景营房",
                                selected_keyframe="keyframes/kf1.png",
                                image_confirmed=True,
                            ),
                            KeyframeItem(
                                id="shot_001_kf_2",
                                role="last_frame",
                                desc="近景旗杆与军车",
                                selected_keyframe="keyframes/kf2.png",
                                image_confirmed=True,
                            ),
                        ],
                    )
                ],
            ),
            activate=True,
        )

        # GET initializes default motion prompt draft
        get_res = client.get(f"/api/projects/{slug}/shots/shot_001/video/prompt-cocreate")
        assert get_res.status_code == 200
        assert "缓缓" in get_res.json()["draft_video_prompt"]
        assert "远景营房" in get_res.json()["draft_video_prompt"]
        assert "近景旗杆与军车" in get_res.json()["draft_video_prompt"]

        # POST sends both bound keyframes to VLM and updates session + persists on disk
        t1 = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/prompt-cocreate",
            json={"message": "请结合首尾帧图片，让推镜更稳更自然"},
        )
        assert t1.status_code == 200
        body1 = t1.json()
        assert "video_prompt" in body1["updated_fields"]
        assert "缓慢稳步前推运镜" in body1["draft_video_prompt"]
        assert len(llm.calls[-1]["images"]) == 2
        assert (pdir / "videos" / "prompt_chats" / "shot_001.json").is_file()

        # Empty patch triggers fallback extraction pass cleanly
        t2 = client.post(
            f"/api/projects/{slug}/shots/shot_001/video/prompt-cocreate",
            json={"message": "空patch救援：帮我改慢推进节奏"},
        )
        assert t2.status_code == 200
        body2 = t2.json()
        assert "video_prompt" in body2["updated_fields"]
        assert "自动救援同步" in body2["draft_video_prompt"]

        # DELETE clears saved chat history cleanly
        del_res = client.delete(f"/api/projects/{slug}/shots/shot_001/video/prompt-cocreate")
        assert del_res.status_code == 200
        assert del_res.json()["messages"] == []
        assert not (pdir / "videos" / "prompt_chats" / "shot_001.json").is_file()

