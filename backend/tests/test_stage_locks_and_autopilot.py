"""Tests for stage confirmation/lock gating, batch keyframe confirmation, and AI Autopilot."""

import asyncio
import json
import re
import struct
import time
import zlib
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from mv_studio.api.app import create_app
from mv_studio.providers.base import ImageGenRequest, VideoGenRequest, VideoGenResult, VideoProgressCallback
from mv_studio.providers.llm_openai import OpenAICompatibleLLMProvider
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.ref_recommender import recommend_project_references
from mv_studio.providers.video_h3 import encode_rgb24_to_mp4
from mv_studio.schemas import KeyframeItem, MusicSection, MusicStructure, Shot, StoryboardDocument


def _write_solid_png(path: Path, width: int = 512, height: int = 288, rgb: tuple[int, int, int] = (24, 96, 160)) -> None:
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


class _FakeAutopilotLLM:
    default_model = "fake-qwen4-autopilot"

    def __init__(self) -> None:
        self._shot_counter = 0

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
        name = schema.__name__
        if name == "RefinedSectionsPlan":
            m = re.search(r"### 音乐数据、带时间戳歌词与 DSP 初版乐段\s*(\{.*\})", user_prompt, flags=re.S)
            if not m:
                raise AssertionError(f"Unexpected refine prompt format: {user_prompt[:200]}")
            ctx = json.loads(m.group(1).splitlines()[0])
            secs = ctx.get("dsp_sections") or ctx.get("sections") or []
            return schema.model_validate(
                {
                    "summary": "已校准主副歌边界",
                    "sections": [
                        {
                            "role": s.get("role") or "verse",
                            "start_s": s["start_s"],
                            "end_s": s["end_s"],
                            "reason": "保持节奏边界",
                        }
                        for s in secs
                    ],
                }
            )
        if name == "StoryboardChunkOutput":
            m_span = re.search(r"必须只覆盖 ([0-9.]+)s 到 ([0-9.]+)s", user_prompt)
            s0 = float(m_span.group(1)) if m_span else 0.0
            s1 = float(m_span.group(2)) if m_span else 8.0
            mid = round((s0 + s1) / 2.0, 3)
            sec_id = "sec_1"
            m_sec = re.search(r'"sections":\s*\[\{"id":\s*"([^"]+)"', user_prompt)
            if m_sec:
                sec_id = m_sec.group(1)
            self._shot_counter += 1
            idx1 = self._shot_counter
            self._shot_counter += 1
            idx2 = self._shot_counter
            return schema.model_validate(
                {
                    "notes": "分镜段落规划",
                    "shots": [
                        {
                            "id": f"shot_{idx1:03d}",
                            "index": idx1,
                            "section_id": sec_id,
                            "start_s": s0,
                            "end_s": mid,
                            "visual_desc": "全景 055 驱逐舰破浪前行，镜头稳步推进",
                            "lyric": "",
                            "shot_size": "wide",
                            "camera_move": "slow_push_in",
                            "keyframe_strategy": {"count": 1, "video_mode": "i2v", "rationale": "单图驱动"},
                            "keyframes": [],
                        },
                        {
                            "id": f"shot_{idx2:03d}",
                            "index": idx2,
                            "section_id": sec_id,
                            "start_s": mid,
                            "end_s": s1,
                            "visual_desc": "中景沙漠潜伏狙击阵地全景对比",
                            "lyric": "",
                            "shot_size": "medium",
                            "camera_move": "tracking_follow",
                            "keyframe_strategy": {"count": 1, "video_mode": "i2v", "rationale": "单图驱动"},
                            "keyframes": [],
                        },
                    ],
                }
            )
        if name == "ShotRefPlanChunkOutput":
            return schema.model_validate(
                {
                    "summary": "推荐 055 驱逐舰与沙漠阵地参考",
                    "items": [
                        {
                            "shot_id": "shot_001",
                            "label": "055驱逐舰",
                            "role": "subject",
                            "reason": "第1镜主舰参考",
                            "query_zh": "055驱逐舰 海上破浪",
                            "search_keywords": ["Type 055 destroyer"],
                            "keep_keywords": ["055"],
                            "suggested_branch": "海军",
                            "suggested_out_dir": "01-装备/海军/055驱逐舰",
                        },
                        {
                            "shot_id": "shot_002",
                            "label": "沙漠狙击阵地",
                            "role": "scene",
                            "reason": "第2镜缺失场景需外网补下载",
                            "query_zh": "沙漠沙丘 狙击阵地",
                            "search_keywords": ["desert sniper ambush"],
                            "keep_keywords": ["desert"],
                            "suggested_branch": "陆军",
                            "suggested_out_dir": "03-场景/荒漠作战",
                        },
                    ],
                }
            )
        if name == "KeyframeRecommendationOutput":
            idx_json = user_prompt.find("{")
            ctx = json.loads(user_prompt[idx_json:]) if idx_json >= 0 else {"shot": {"visual_desc": "镜头画面"}}
            return schema.model_validate(
                {
                    "summary": "单帧起手定场",
                    "keyframe_strategy": {"count": 1, "video_mode": "i2v", "rationale": "单图动态驱动"},
                    "keyframes": [
                        {
                            "role": "first_frame",
                            "desc": f"{ctx['shot']['visual_desc']} 首帧定场构图",
                            "search_queries": ["海上破浪构图"],
                            "use_character_anchor": False,
                        }
                    ],
                }
            )
        if name == "GeneratedImagePromptOutput":
            return schema.model_validate(
                {
                    "image_prompt": "冷冽海面晨光，写实电影摄影质感，高清金属舰体破浪",
                    "negative_prompt": "模糊, 水印",
                    "prompt_notes": "保持高对比冷色调",
                }
            )
        raise AssertionError(f"Unexpected schema in test: {name}")


class _FakeImageProvider:
    supports_multi_reference = True
    max_references = 8

    async def generate(self, req: ImageGenRequest) -> str:
        out = Path(req.output_path)
        _write_solid_png(out, width=req.width, height=req.height, rgb=(40, 120, 200))
        return str(out)


class _FakeVideoProvider:
    supported_modes = {"t2v", "i2v", "fl2v"}
    fps = 24

    def __init__(self, delay_s: float = 0.0) -> None:
        self.delay_s = delay_s
        self.calls: list[str] = []

    async def generate(
        self,
        req: VideoGenRequest,
        on_progress: VideoProgressCallback | None = None,
    ) -> VideoGenResult:
        self.calls.append(req.output_mp4_path)
        if on_progress:
            maybe = on_progress("去噪中", 2, 4)
            if asyncio.iscoroutine(maybe):
                await maybe
        if self.delay_s > 0:
            await asyncio.sleep(self.delay_s)
        w, h, frames, fps = 256, 256, 12, 24
        out = Path(req.output_mp4_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        rgb_path = out.with_suffix(".rgb")
        rgb_path.write_bytes((b"\x10\x40\x90" * (w * h)) * frames)
        await encode_rgb24_to_mp4(rgb_path, out, width=w, height=h, fps=fps)
        rgb_path.unlink(missing_ok=True)
        if on_progress:
            maybe = on_progress("完成", 4, 4)
            if asyncio.iscoroutine(maybe):
                await maybe
        return VideoGenResult(
            mp4_path=str(out),
            actual_duration_s=frames / float(fps),
            fps=fps,
            frames=frames,
        )


class _FakeAutopilotGallery(LocalGalleryProvider):
    def is_available(self) -> bool:
        return bool(self.gallery_dir and self.gallery_dir.is_dir())

    async def info(self) -> dict[str, Any]:
        return {
            "count": 100,
            "branches": ["海军", "陆军"],
            "topics": [
                {"top": "装备", "branch": "海军", "topic": "055驱逐舰", "count": 5, "dir_hint": "01-装备/海军/055驱逐舰"},
            ],
        }

    async def search_batch(self, queries: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        out: list[list[dict[str, Any]]] = []
        for q in queries:
            txt = str(q.get("query") or "")
            if "055" in txt:
                out.append(
                    [
                        {
                            "path": "01-装备/海军/055驱逐舰/ddg_103.png",
                            "score": 0.62,
                            "top": "装备",
                            "branch": "海军",
                            "topic": "055驱逐舰",
                            "name": "ddg_103",
                            "noise": False,
                            "width": 512,
                            "height": 288,
                        }
                    ]
                )
            else:
                out.append(
                    [
                        {
                            "path": "01-装备/海军/055驱逐舰/ddg_103.png",
                            "score": 0.25,
                            "top": "装备",
                            "branch": "海军",
                            "topic": "055驱逐舰",
                            "name": "low",
                            "noise": False,
                            "width": 512,
                            "height": 288,
                        }
                    ]
                )
        return out


def test_stage_locks_gating_downstream_unlock_and_confirm_all(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    settings, ws = tmp_workspace
    app = create_app(settings)

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            res = client.post(
                "/api/projects",
                data={"title": "Stage Lock Gate MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert res.status_code == 200
        slug = res.json()["project"]["slug"]

        # Cannot lock Step 1 without music analysis
        r_lock1_fail = client.post(f"/api/projects/{slug}/stages/1/lock", json={"locked": True})
        assert r_lock1_fail.status_code == 400

        music = MusicStructure(
            audio_path="audio/song.wav",
            duration_s=8.0,
            bpm=120.0,
            beats=[round(i * 0.5, 2) for i in range(17)],
            sections=[MusicSection(id="sec_1", label="verse", start_s=0.0, end_s=8.0, avg_energy=0.6, peak_energy=0.8)],
        )
        ws.save_music_structure(slug, music)

        # Cannot lock Step 2 before Step 1 is locked
        r_lock2_early = client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": True})
        assert r_lock2_early.status_code == 400

        r_lock1 = client.post(f"/api/projects/{slug}/stages/1/lock", json={"locked": True})
        assert r_lock1.status_code == 200
        assert r_lock1.json()["project"]["stage_locks"]["step1"]["locked"] is True

        # Overlapping storyboard shots must block locking Step 2
        pdir = ws.project_dir(slug)
        _write_solid_png(pdir / "keyframes" / "shot_001_kf_1_v1_1.png")
        _write_solid_png(pdir / "keyframes" / "shot_002_kf_1_v1_1.png")

        bad_doc = StoryboardDocument(
            project_slug=slug,
            variant_id="v1",
            shots=[
                Shot.model_validate(
                    {
                        "id": "shot_001",
                        "index": 1,
                        "section_id": "sec_1",
                        "start_s": 0.0,
                        "end_s": 5.0,
                        "visual_desc": "第一镜",
                        "keyframes": [
                            KeyframeItem(
                                id="shot_001_kf_1",
                                role="first_frame",
                                desc="首帧",
                                selected_keyframe="keyframes/shot_001_kf_1_v1_1.png",
                                image_confirmed=False,
                            )
                        ],
                    }
                ),
                Shot.model_validate(
                    {
                        "id": "shot_002",
                        "index": 2,
                        "section_id": "sec_1",
                        "start_s": 4.0,  # overlaps!
                        "end_s": 8.0,
                        "visual_desc": "第二镜",
                        "keyframes": [
                            KeyframeItem(
                                id="shot_002_kf_1",
                                role="first_frame",
                                desc="首帧2",
                                selected_keyframe="keyframes/shot_002_kf_1_v1_1.png",
                                image_confirmed=False,
                            )
                        ],
                    }
                ),
            ],
        )
        ws.save_variant(slug, bad_doc, activate=True)

        r_lock2_bad = client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": True})
        assert r_lock2_bad.status_code == 400

        # Fix overlap -> Step 2 lock succeeds and sets storyboard.approved=True
        bad_doc.shots[1].start_s = 5.0
        ws.save_variant(slug, bad_doc, activate=True)
        r_lock2_ok = client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": True})
        assert r_lock2_ok.status_code == 200
        assert r_lock2_ok.json()["project"]["stage_locks"]["step2"]["locked"] is True
        assert r_lock2_ok.json()["storyboard"]["storyboard"]["approved"] is True

        # Step 3 cannot lock while keyframes are unconfirmed
        r_lock3_unconfirmed = client.post(f"/api/projects/{slug}/stages/3/lock", json={"locked": True})
        assert r_lock3_unconfirmed.status_code == 400

        # Batch confirm all existing keyframes -> 2 confirmed
        r_confirm_all = client.post(f"/api/projects/{slug}/keyframes/confirm-all")
        assert r_confirm_all.status_code == 200
        assert r_confirm_all.json()["confirmed_count"] == 2

        r_lock3_ok = client.post(f"/api/projects/{slug}/stages/3/lock", json={"locked": True})
        assert r_lock3_ok.status_code == 200
        assert r_lock3_ok.json()["project"]["stage_locks"]["step3"]["locked"] is True

        # Step 4 cannot lock with 0 L3 videos
        r_lock4_empty = client.post(f"/api/projects/{slug}/stages/4/lock", json={"locked": True})
        assert r_lock4_empty.status_code == 400

        # Unlocking Step 1 cascades downstream locks (step2 & step3 become False, approved becomes False)
        r_unlock1 = client.post(f"/api/projects/{slug}/stages/1/lock", json={"locked": False})
        assert r_unlock1.status_code == 200
        locks = r_unlock1.json()["project"]["stage_locks"]
        assert locks["step1"]["locked"] is False
        assert locks["step2"]["locked"] is False
        assert locks["step3"]["locked"] is False
        assert r_unlock1.json()["storyboard"]["storyboard"]["approved"] is False


def test_autopilot_end_to_end_completion_and_stage_locking(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    settings, _ws = tmp_workspace
    gal_root = tmp_path / "gal"
    _write_solid_png(gal_root / "01-装备" / "海军" / "055驱逐舰" / "ddg_103.png")

    app = create_app(settings)
    app.state.llm_provider = _FakeAutopilotLLM()
    app.state.image_provider = _FakeImageProvider()
    fake_video = _FakeVideoProvider(delay_s=0.01)
    app.state.video_provider = fake_video
    app.state.video_jobs.provider = fake_video
    app.state.gallery_provider = _FakeAutopilotGallery(gal_root)

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            res = client.post(
                "/api/projects",
                data={"title": "Autopilot Full E2E", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert res.status_code == 200
        slug = res.json()["project"]["slug"]

        start_res = client.post(
            f"/api/projects/{slug}/autopilot/start",
            json={
                "stop_after_step": 4,
                "refine_sections": True,
                "use_ref_gallery": True,
                "ref_match_threshold": 0.46,
                "auto_export_missing_wishlist": True,
                "video_quality_preset": "turbo_preview",
            },
        )
        assert start_res.status_code == 200
        assert start_res.json()["already_running"] is False

        deadline = time.time() + 15.0
        final_job = None
        while time.time() < deadline:
            st = client.get(f"/api/projects/{slug}/autopilot/status").json()["job"]
            if st and st["status"] != "running":
                final_job = st
                break
            time.sleep(0.1)

        assert final_job is not None, "Autopilot did not finish in time"
        assert final_job["status"] == "completed", f"Unexpected job status: {final_job}"
        assert final_job["progress_pct"] == 100
        assert final_job["summary"]["refs_adopted"] == 1
        assert final_job["summary"]["refs_missing"] == 1
        assert final_job["summary"]["keyframes_generated"] == 2
        assert final_job["summary"]["videos_generated"] == 2
        assert final_job["wishlist_path"] == "exports/ref_wishlist_autopilot.json"

        proj_res = client.get(f"/api/projects/{slug}").json()
        locks = proj_res["project"]["stage_locks"]
        assert locks["step1"]["locked"] is True
        assert locks["step2"]["locked"] is True
        assert locks["step3"]["locked"] is True
        assert locks["step4"]["locked"] is True
        assert locks["step4"]["locked_by"] == "autopilot"

        sb = client.get(f"/api/projects/{slug}/storyboard").json()
        assert len(sb["resolved_shots"]) == 2
        assert all(s["media_level"] == "L3" for s in sb["resolved_shots"])


def test_autopilot_resume_skip_locked_and_cancel(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    settings, ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _FakeAutopilotLLM()
    app.state.image_provider = _FakeImageProvider()
    slow_video = _FakeVideoProvider(delay_s=1.2)
    app.state.video_provider = slow_video
    app.state.video_jobs.provider = slow_video
    app.state.gallery_provider = _FakeAutopilotGallery(tmp_path / "missing_gal")

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            res = client.post(
                "/api/projects",
                data={"title": "Resume & Cancel", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        slug = res.json()["project"]["slug"]

        music = MusicStructure(
            audio_path="audio/song.wav",
            duration_s=8.0,
            bpm=120.0,
            beats=[round(i * 0.5, 2) for i in range(17)],
            sections=[MusicSection(id="sec_1", label="verse", start_s=0.0, end_s=8.0, avg_energy=0.6, peak_energy=0.8)],
        )
        ws.save_music_structure(slug, music)
        ws.save_variant(
            slug,
            StoryboardDocument(
                project_slug=slug,
                variant_id="v1",
                shots=[
                    Shot.model_validate(
                        {
                            "id": "shot_001",
                            "index": 1,
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 8.0,
                            "visual_desc": "海上破浪特写",
                        }
                    )
                ],
            ),
            activate=True,
        )
        assert client.post(f"/api/projects/{slug}/stages/1/lock", json={"locked": True}).status_code == 200
        assert client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": True}).status_code == 200

        # Run only up to Step 3: Step 1 & Step 2 must be skipped, Step 4 must be skipped
        client.post(
            f"/api/projects/{slug}/autopilot/start",
            json={"stop_after_step": 3, "use_ref_gallery": False},
        )
        deadline = time.time() + 10.0
        st3 = None
        while time.time() < deadline:
            cur = client.get(f"/api/projects/{slug}/autopilot/status").json()["job"]
            if cur and cur["status"] != "running":
                st3 = cur
                break
            time.sleep(0.1)
        assert st3 is not None and st3["status"] == "completed"
        by_key = {item["key"]: item for item in st3["stages"]}
        assert by_key["step1_music"]["status"] == "skipped"
        assert by_key["step2_storyboard"]["status"] == "skipped"
        assert by_key["step3_keyframes"]["status"] == "completed"
        assert by_key["step4_videos"]["status"] == "skipped"

        # Now start Step 4 with slow video provider and cancel mid-flight
        client.post(
            f"/api/projects/{slug}/autopilot/start",
            json={"stop_after_step": 4, "use_ref_gallery": False},
        )
        time.sleep(0.15)
        client.post(f"/api/projects/{slug}/autopilot/cancel")

        deadline = time.time() + 10.0
        cancelled_job = None
        while time.time() < deadline:
            cur = client.get(f"/api/projects/{slug}/autopilot/status").json()["job"]
            if cur and cur["status"] != "running":
                cancelled_job = cur
                break
            time.sleep(0.1)
        assert cancelled_job is not None
        assert cancelled_job["status"] == "cancelled"


@pytest.mark.asyncio
async def test_llm_provider_retries_transient_507_and_surfaces_detail(monkeypatch):
    class _MiniSchema(BaseModel):
        ok: bool

    captured_max_tokens: list[int] = []
    attempts = {"n": 0}

    async def _fake_post_retry_ok(self, url, headers=None, json=None, **kwargs):
        attempts["n"] += 1
        captured_max_tokens.append(int((json or {}).get("max_tokens", 0)))
        req = httpx.Request("POST", url)
        if attempts["n"] == 1:
            return httpx.Response(
                507,
                json={"detail": "Insufficient memory while loading model"},
                request=req,
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}]},
            request=req,
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post_retry_ok)
    provider = OpenAICompatibleLLMProvider(
        base_url="http://127.0.0.1:8003/v1",
        default_model="qwen4",
        transient_retry_delays=(0.0, 0.0),
    )
    out = await provider.complete_json("sys", "user", _MiniSchema, max_tokens=8192)
    assert out.ok is True
    assert captured_max_tokens == [8192, 4096]

    async def _fake_post_always_507(self, url, headers=None, json=None, **kwargs):
        return httpx.Response(
            507,
            json={"detail": "Process memory pressure abort"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_post_always_507)
    with pytest.raises(RuntimeError) as exc_info:
        await provider.complete_json("sys", "user", _MiniSchema, max_tokens=4096)
    msg = str(exc_info.value)
    assert "507" in msg
    assert "Process memory pressure abort" in msg


@pytest.mark.asyncio
async def test_ref_recommender_splits_chunk_on_507_memory_error(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(
        title="Chunk Split 507",
        mode="visual_impact",
        audio_filename="song.wav",
        audio_bytes=synthetic_song_wav.read_bytes(),
    )
    slug = cfg.slug
    ws.save_music_structure(
        slug,
        MusicStructure(
            audio_path="audio/song.wav",
            duration_s=12.0,
            bpm=120.0,
            beats=[round(i * 0.5, 2) for i in range(25)],
            sections=[
                MusicSection(
                    id="sec_1",
                    label="verse",
                    start_s=0.0,
                    end_s=12.0,
                    avg_energy=0.6,
                    peak_energy=0.8,
                )
            ],
        ),
    )
    shots = [
        Shot.model_validate(
            {
                "id": f"shot_{i:03d}",
                "index": i,
                "section_id": "sec_1",
                "start_s": round((i - 1) * 2.0, 2),
                "end_s": round(i * 2.0, 2),
                "visual_desc": f"海面镜头 {i}",
            }
        )
        for i in range(1, 7)
    ]
    ws.save_variant(slug, StoryboardDocument(project_slug=slug, variant_id="v1", shots=shots), activate=True)

    observed_chunk_sizes: list[int] = []

    class _SplitOnLargeChunkLLM:
        default_model = "fake-split-llm"

        async def complete_json(self, system_prompt, user_prompt, schema, **kwargs):
            m = re.search(r"### 待规划分镜\s*(\[.*\])", user_prompt, flags=re.S)
            payload = json.loads(m.group(1).splitlines()[0]) if m else []
            observed_chunk_sizes.append(len(payload))
            if len(payload) > 4:
                raise RuntimeError("本地大模型内存/显存不足 (HTTP 507)：OOM")
            return schema.model_validate(
                {
                    "summary": f"处理 {len(payload)} 镜",
                    "items": [
                        {
                            "shot_id": s["shot_id"],
                            "label": f"元素{s['index']}",
                            "role": "subject",
                            "reason": "参考锚定",
                            "query_zh": f"海上舰艇 镜头{s['index']}",
                            "search_keywords": ["warship"],
                            "keep_keywords": ["ship"],
                            "suggested_branch": "",
                            "suggested_out_dir": "01-装备",
                        }
                        for s in payload
                    ],
                }
            )

    gal_root = tmp_path / "empty_gal"
    gal_root.mkdir()
    plan = await recommend_project_references(
        workspace=ws,
        llm=_SplitOnLargeChunkLLM(),
        gallery=_FakeAutopilotGallery(gal_root),
        slug=slug,
    )
    assert observed_chunk_sizes == [6, 3, 3]
    assert len(plan.items) == 6


def test_autopilot_two_phase_step3_and_immediate_cancel(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    settings, ws = tmp_workspace
    call_trace: list[str] = []

    class _TracingLLM(_FakeAutopilotLLM):
        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            call_trace.append(f"llm:{schema.__name__}")
            return await super().complete_json(system_prompt, user_prompt, schema, images=images, model=model, **kwargs)

    class _TracingImage:
        supports_multi_reference = True
        max_references = 8

        def __init__(self, hang: bool = False) -> None:
            self.hang = hang

        async def generate(self, req: ImageGenRequest) -> str:
            call_trace.append("img:generate")
            if self.hang:
                await asyncio.sleep(30.0)
            out = Path(req.output_path)
            _write_solid_png(out, width=req.width, height=req.height)
            return str(out)

    app = create_app(settings)
    app.state.llm_provider = _TracingLLM()
    app.state.image_provider = _TracingImage(hang=False)
    app.state.gallery_provider = _FakeAutopilotGallery(tmp_path / "missing_gal")

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            res = client.post(
                "/api/projects",
                data={"title": "Two Phase & Fast Cancel", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        slug = res.json()["project"]["slug"]
        ws.save_music_structure(
            slug,
            MusicStructure(
                audio_path="audio/song.wav",
                duration_s=8.0,
                bpm=120.0,
                beats=[round(i * 0.5, 2) for i in range(17)],
                sections=[
                    MusicSection(
                        id="sec_1",
                        label="verse",
                        start_s=0.0,
                        end_s=8.0,
                        avg_energy=0.6,
                        peak_energy=0.8,
                    )
                ],
            ),
        )
        ws.save_variant(
            slug,
            StoryboardDocument(
                project_slug=slug,
                variant_id="v1",
                shots=[
                    Shot.model_validate(
                        {"id": "shot_001", "index": 1, "section_id": "sec_1", "start_s": 0.0, "end_s": 4.0, "visual_desc": "镜一"}
                    ),
                    Shot.model_validate(
                        {"id": "shot_002", "index": 2, "section_id": "sec_1", "start_s": 4.0, "end_s": 8.0, "visual_desc": "镜二"}
                    ),
                ],
            ),
            activate=True,
        )
        client.post(f"/api/projects/{slug}/stages/1/lock", json={"locked": True})
        client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": True})

        client.post(f"/api/projects/{slug}/autopilot/start", json={"stop_after_step": 3, "use_ref_gallery": False})
        deadline = time.time() + 10.0
        done_job = None
        while time.time() < deadline:
            cur = client.get(f"/api/projects/{slug}/autopilot/status").json()["job"]
            if cur and cur["status"] != "running":
                done_job = cur
                break
            time.sleep(0.05)
        assert done_job is not None and done_job["status"] == "completed"

        # Verify ALL Step 3 LLM calls strictly precede ALL Step 3 image calls (no ping-pong)
        first_img_idx = call_trace.index("img:generate")
        assert all(idx < first_img_idx for idx, tag in enumerate(call_trace) if tag.startswith("llm:"))
        assert call_trace.count("img:generate") == 2

        # Now test immediate cancellation while image generation hangs in sleep(30)
        app.state.image_provider = _TracingImage(hang=True)
        client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": False})
        client.post(f"/api/projects/{slug}/stages/2/lock", json={"locked": True})
        client.post(
            f"/api/projects/{slug}/autopilot/start",
            json={"stop_after_step": 3, "use_ref_gallery": False, "overwrite_existing": True},
        )
        time.sleep(0.15)
        t0 = time.time()
        client.post(f"/api/projects/{slug}/autopilot/cancel")
        client.post(f"/api/projects/{slug}/autopilot/cancel")  # duplicate cancel should not spam logs

        deadline = time.time() + 2.0
        cancelled_job = None
        while time.time() < deadline:
            cur = client.get(f"/api/projects/{slug}/autopilot/status").json()["job"]
            if cur and cur["status"] != "running":
                cancelled_job = cur
                break
            time.sleep(0.02)
        elapsed = time.time() - t0
        assert cancelled_job is not None
        assert cancelled_job["status"] == "cancelled"
        assert elapsed < 1.0
        stop_logs = [lg for lg in cancelled_job["logs"] if "正在停止 AI 全自动委托任务" in lg["message"]]
        assert len(stop_logs) == 1
