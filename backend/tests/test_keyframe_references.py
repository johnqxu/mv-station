"""Tests for Step 3 reference image upload, web search, interpolation upscaling, and reference-guided generation."""

import asyncio
import subprocess
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from mv_studio.api.app import create_app
from mv_studio.providers.base import RefCandidate
from mv_studio.providers.upscaler import LocalImageUpscaler


def _make_sample_png(path: Path, width: int, height: int, color: str = "steelblue") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={width}x{height}:d=0.04",
            "-frames:v",
            "1",
            str(path),
        ],
        check=True,
    )


class _FakeLLM:
    default_model = "fake-qwen4-ref"

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
        if schema.__name__ == "KeyframeRecommendationOutput":
            return schema.model_validate(
                {
                    "summary": "推荐单首帧慢推",
                    "keyframe_strategy": {"count": 1, "video_mode": "i2v", "rationale": "平稳氛围"},
                    "keyframes": [
                        {
                            "role": "first_frame",
                            "desc": "清晨海雾中的驱逐舰全景",
                            "search_queries": ["misty ocean warship dawn"],
                        }
                    ],
                }
            )
        if schema.__name__ == "GeneratedImagePromptOutput":
            return schema.model_validate(
                {
                    "image_prompt": "24mm电影广角，清晨海雾中的钢灰驱逐舰轮廓，墨青海水低对比",
                    "negative_prompt": "水印文字，变形",
                    "prompt_notes": "冷灰晨雾基调",
                }
            )
        return schema.model_validate(
            {
                "notes": "测试分镜",
                "shots": [
                    {
                        "section_id": "sec_1",
                        "start_s": 0.0,
                        "end_s": 24.0,
                        "visual_desc": "清晨海雾中驱逐舰缓缓破浪",
                        "shot_size": "wide",
                        "camera_move": "slow_push_in",
                    }
                ],
            }
        )


class _FakeRefSearch:
    def __init__(self, download_src_png: Path) -> None:
        self.download_src_png = download_src_png
        self.searched_queries: list[str] = []

    async def search(self, query: str, limit: int = 12) -> list[RefCandidate]:
        self.searched_queries.append(query)
        return [
            RefCandidate(
                source="bing_images",
                url_or_path="https://example.com/lowres-warship.png",
                thumb_url="https://example.com/thumb-warship.png",
                width=400,
                height=225,
                title="Morning misty warship",
                tags=[query],
            )
        ]

    async def download_image(self, url: str, dest_path: Path, fallback_url: str | None = None, max_bytes: int = 25_000_000) -> Path:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.download_src_png.read_bytes())
        return dest


class _RecordingImageProvider:
    supports_multi_reference = True
    max_references = 16

    def __init__(self) -> None:
        self.requests: list = []

    async def generate(self, req):
        self.requests.append(req)
        out = Path(req.output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        return str(out)


@pytest.mark.asyncio
async def test_local_image_upscaler_auto_and_forced(tmp_path: Path):
    upscaler = LocalImageUpscaler()
    low_src = tmp_path / "low_320x180.png"
    low_dst = tmp_path / "low_hd.png"
    _make_sample_png(low_src, 320, 180)

    res_low = await upscaler.ensure_hd(low_src, low_dst)
    assert res_low.upscaled is True
    assert res_low.orig_width == 320 and res_low.orig_height == 180
    assert min(res_low.width, res_low.height) >= 768
    assert max(res_low.width, res_low.height) >= 1280
    assert low_dst.is_file()

    # High-res input avoids unnecessary upscaling unless forced
    hd_src = tmp_path / "hd_1600x900.png"
    hd_dst = tmp_path / "hd_native.png"
    _make_sample_png(hd_src, 1600, 900)
    res_hd = await upscaler.ensure_hd(hd_src, hd_dst)
    assert res_hd.upscaled is False
    assert res_hd.width == 1600 and res_hd.height == 900

    # Forced upscale enlarges up to max_edge=2048
    hd_forced = tmp_path / "hd_forced.png"
    res_forced = await upscaler.ensure_hd(hd_src, hd_forced, max_edge=2048, force_upscale=True)
    assert res_forced.upscaled is True
    assert res_forced.width == 2048


def test_keyframe_reference_upload_search_upscale_and_guided_gen(tmp_workspace, synthetic_song_wav: Path, tmp_path: Path):
    settings, _ws = tmp_workspace
    low_upload = tmp_path / "upload_360x202.png"
    low_web = tmp_path / "web_400x226.png"
    _make_sample_png(low_upload, 360, 202, "navy")
    _make_sample_png(low_web, 400, 226, "teal")

    app = create_app(settings)
    app.state.llm_provider = _FakeLLM()
    fake_search = _FakeRefSearch(low_web)
    fake_img = _RecordingImageProvider()
    app.state.ref_search_provider = fake_search
    app.state.image_provider = fake_img

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Ref Workflow MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/generate", json={}).status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True}).status_code == 200
        assert client.post(f"/api/projects/{slug}/shots/shot_001/keyframes/recommend", json={}).status_code == 200

        # 1. Upload low-res reference -> auto-upscaled, becomes L1, keeps Step 2 approved
        up_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upload",
            data={"auto_upscale": "true"},
            files={"file": ("small.png", low_upload.read_bytes(), "image/png")},
        )
        assert up_res.status_code == 200
        up_body = up_res.json()
        assert up_body["storyboard"]["approved"] is True
        assert up_body["upscale"]["upscaled"] is True
        assert up_body["keyframe"]["ref_orig_width"] == 360
        assert up_body["keyframe"]["ref_width"] >= 1280
        assert up_body["resolved_shots"][0]["media_level"] == "L1"
        assert client.get(up_body["resolved_shots"][0]["preview_ref_url"]).status_code == 200

        # 2. Search web reference -> uses default query from kf.search_queries
        sr_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/search",
            json={},
        )
        assert sr_res.status_code == 200
        assert sr_res.json()["query"] == "misty ocean warship dawn"
        assert len(sr_res.json()["candidates"]) == 1

        # 3. Select web candidate -> appends as reference #2, downloads & auto-upscales to HD
        sel_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/select-web",
            json={
                "url": "https://example.com/lowres-warship.png",
                "thumb_url": "https://example.com/thumb-warship.png",
                "source": "bing_images",
                "auto_upscale": True,
                "label": "驱逐舰",
            },
        )
        assert sel_res.status_code == 200
        sel_body = sel_res.json()
        refs_after_sel = sel_body["keyframe"]["reference_images"]
        assert len(refs_after_sel) == 2
        assert refs_after_sel[0]["source"] == "upload"
        assert refs_after_sel[1]["source"] == "bing_images"
        assert refs_after_sel[1]["label"] == "驱逐舰"
        assert refs_after_sel[1]["upscaled"] is True
        first_ref_w = refs_after_sel[0]["width"]
        assert refs_after_sel[1]["width"] >= 1280

        # 4. Manual force 2x upscale -> reaches larger dimension (up to 2048)
        up2_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upscale",
        )
        assert up2_res.status_code == 200
        assert up2_res.json()["keyframe"]["ref_width"] >= first_ref_w
        hd_rel_path = up2_res.json()["keyframe"]["selected_ref_hd"]

        # 5. Generate prompt & keyframe image -> receives BOTH ordered HD reference slots!
        assert client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt",
            json={"confirm_desc": True},
        ).status_code == 200

        gen_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/generate-image",
            json={"use_reference": True},
        )
        assert gen_res.status_code == 200
        assert gen_res.json()["used_reference_count"] == 2
        assert len(fake_img.requests) == 1
        assert len(fake_img.requests[0].references) == 2
        assert fake_img.requests[0].references[0].path.endswith(hd_rel_path)
        assert fake_img.requests[0].references[1].label == "驱逐舰"

        # 6. Clear all references unbinds cleanly
        del_res = client.delete(f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference")
        assert del_res.status_code == 200
        assert del_res.json()["storyboard"]["shots"][0]["keyframes"][0]["selected_ref_hd"] is None
        assert del_res.json()["storyboard"]["shots"][0]["keyframes"][0]["reference_images"] == []


def test_ssrf_guard_blocks_lan_but_allows_tun_fake_ip():
    import ipaddress
    from mv_studio.providers.ref_search import _is_blocked_ip, _validate_public_http_url

    assert _is_blocked_ip(ipaddress.ip_address("127.0.0.1")) is True
    assert _is_blocked_ip(ipaddress.ip_address("192.168.1.10")) is True
    assert _is_blocked_ip(ipaddress.ip_address("169.254.169.254")) is True
    # Local TUN Fake-IP (198.18.0.0/15) must not block proxied public CDN hosts
    assert _is_blocked_ip(ipaddress.ip_address("198.18.0.40")) is False
    with pytest.raises(PermissionError):
        _validate_public_http_url("http://127.0.0.1:8765/secret.png")


@pytest.mark.asyncio
async def test_bing_thumb_normalization_and_header_profile_fallback(tmp_path: Path, monkeypatch):
    import httpx
    from mv_studio.providers import ref_search as ref_search_mod
    from mv_studio.providers.ref_search import (
        WebRefSearchProvider,
        expand_fallback_urls,
        normalize_bing_thumb_url,
    )

    assert (
        normalize_bing_thumb_url("https://ts1.mm.bing.net/th?id=OIP.abc&pid=15.1")
        == "https://tse1-mm.cn.bing.net/th?id=OIP.abc&pid=15.1"
    )
    assert expand_fallback_urls("https://ts2.mm.bing.net/th?id=X") == [
        "https://tse2-mm.cn.bing.net/th?id=X",
        "https://tse2.mm.bing.net/th?id=X",
    ]
    searcher = WebRefSearchProvider()
    assert searcher.candidate_download_urls(
        "https://cdn.example.com/a.jpg", "https://ts2.mm.bing.net/th?id=X"
    ) == [
        "https://cdn.example.com/a.jpg",
        "https://tse2-mm.cn.bing.net/th?id=X",
        "https://tse2.mm.bing.net/th?id=X",
    ]

    sample_png = tmp_path / "sample.png"
    _make_sample_png(sample_png, 320, 180)
    png_bytes = sample_png.read_bytes()

    monkeypatch.setattr(ref_search_mod, "_validate_public_http_url", lambda u: u)

    seen_uas: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ua = request.headers.get("user-agent", "")
        seen_uas.append(ua)
        if ua.startswith("Mozilla/"):
            return httpx.Response(403, text="Forbidden by WAF")
        if ua == "MVDirectorStudio/0.1":
            return httpx.Response(
                200,
                headers={"content-type": "image/png"},
                content=png_bytes,
            )
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        data = await searcher._fetch_bytes(
            client, "https://p5.itc.cn/fake.png", max_bytes=1_000_000
        )
    assert data == png_bytes
    assert len(seen_uas) == 2
    assert seen_uas[0].startswith("Mozilla/")
    assert seen_uas[1] == "MVDirectorStudio/0.1"

    def fail_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("", request=request)

    class _MockAsyncClient(httpx.AsyncClient):
        def __init__(self, *args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(fail_handler)
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(ref_search_mod.httpx, "AsyncClient", _MockAsyncClient)
    with pytest.raises(RuntimeError) as exc_info:
        await searcher.download_image(
            "https://broken.example.com/img.jpg",
            tmp_path / "out.bin",
            fallback_url="https://ts3.mm.bing.net/th?id=Y",
        )
    assert "ConnectError" in str(exc_info.value)


def test_select_web_reference_falls_back_when_primary_unreadable_and_replaces_existing_ref(
    tmp_workspace, synthetic_song_wav: Path, tmp_path: Path
):
    settings, _ws = tmp_workspace
    first_png = tmp_path / "first_400x226.png"
    fallback_png = tmp_path / "fallback_360x202.png"
    _make_sample_png(first_png, 400, 226, "navy")
    _make_sample_png(fallback_png, 360, 202, "crimson")

    class _CorruptPrimarySearch:
        def __init__(self) -> None:
            self.called_urls: list[str] = []

        async def search(self, query: str, limit: int = 12) -> list[RefCandidate]:
            return []

        def candidate_download_urls(self, url: str, fallback_url: str | None = None) -> list[str]:
            return [u for u in dict.fromkeys([(url or "").strip(), (fallback_url or "").strip()]) if u]

        async def download_image(
            self,
            url: str,
            dest_path: Path,
            fallback_url: str | None = None,
            max_bytes: int = 25_000_000,
        ) -> Path:
            self.called_urls.append(url)
            dest = Path(dest_path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if url == "https://example.com/first.png":
                dest.write_bytes(first_png.read_bytes())
            elif url == "https://example.com/corrupt-primary.jpg":
                dest.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 120)
            elif url == "https://tse1-mm.cn.bing.net/th?id=fallback":
                dest.write_bytes(fallback_png.read_bytes())
            else:
                raise RuntimeError(f"unexpected url: {url}")
            return dest

    app = create_app(settings)
    app.state.llm_provider = _FakeLLM()
    corrupt_search = _CorruptPrimarySearch()
    app.state.ref_search_provider = corrupt_search

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Fallback Ref MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/generate", json={}).status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True}).status_code == 200
        assert client.post(f"/api/projects/{slug}/shots/shot_001/keyframes/recommend", json={}).status_code == 200

        # 1st reference selection
        res1 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/select-web",
            json={
                "url": "https://example.com/first.png",
                "thumb_url": "https://tse1-mm.cn.bing.net/th?id=first",
                "source": "bing_images",
                "auto_upscale": True,
            },
        )
        assert res1.status_code == 200
        first_hd = res1.json()["keyframe"]["selected_ref_hd"]
        assert first_hd

        # 2nd reference selection (replace=True): corrupt primary fails decode -> seamlessly falls back to thumb_url and replaces 1st ref
        res2 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/select-web",
            json={
                "url": "https://example.com/corrupt-primary.jpg",
                "thumb_url": "https://tse1-mm.cn.bing.net/th?id=fallback",
                "source": "bing_images",
                "auto_upscale": True,
                "replace": True,
            },
        )
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["keyframe"]["selected_ref_hd"] != first_hd
        assert body2["keyframe"]["ref_orig_width"] == 360
        assert body2["keyframe"]["ref_width"] >= 1280
        assert body2["keyframe"]["ref_upscaled"] is True
        assert client.get(body2["resolved_shots"][0]["preview_ref_url"]).status_code == 200
        assert "https://example.com/corrupt-primary.jpg" in corrupt_search.called_urls
        assert "https://tse1-mm.cn.bing.net/th?id=fallback" in corrupt_search.called_urls


def test_multi_reference_crud_multimodal_prompt_and_auto_fusion(
    tmp_workspace, synthetic_song_wav: Path, tmp_path: Path
):
    from mv_studio.providers.base import ReferenceSlot
    from mv_studio.providers.image_h3 import _format_reference_prompt
    from mv_studio.schemas import KeyframeItem

    # Verify legacy KeyframeItem auto-upgrades selected_ref_hd into reference_images
    legacy = KeyframeItem.model_validate(
        {
            "id": "kf_1",
            "selected_ref_hd": "refs/old_ref.png",
            "ref_source": "bing_images",
            "ref_width": 1364,
            "ref_height": 768,
            "ref_upscaled": True,
        }
    )
    assert len(legacy.reference_images) == 1
    assert legacy.reference_images[0].path == "refs/old_ref.png"
    assert legacy.reference_images[0].width == 1364

    # Verify H3 prompt formatter preserves explicit <Picture N> tags and labels unannotated ones
    slots = [
        ReferenceSlot(path="/tmp/a.png", role="subject", label="黄色营房"),
        ReferenceSlot(path="/tmp/b.png", role="subject", label="主战坦克"),
    ]
    formatted = _format_reference_prompt("破晓浓雾广角远景", slots)
    assert "<Picture 1>（黄色营房" in formatted
    assert "<Picture 2>（主战坦克" in formatted
    explicit = "将 <Picture 1> 的营房与 <Picture 2> 的坦克放入晨雾中"
    assert _format_reference_prompt(explicit, slots) == explicit

    class _MultimodalRecordingLLM:
        default_model = "fake-qwen4-vl"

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
            if schema.__name__ == "KeyframeRecommendationOutput":
                return schema.model_validate(
                    {
                        "summary": "推荐单首帧",
                        "keyframe_strategy": {"count": 1, "video_mode": "i2v", "rationale": "平稳"},
                        "keyframes": [{"role": "first_frame", "desc": "清晨营房与坦克"}],
                    }
                )
            if schema.__name__ == "GeneratedImagePromptOutput":
                # Auto-fusion pass sees attached images and injects <Picture N>
                if images and "融合专家" in system_prompt:
                    return schema.model_validate(
                        {
                            "image_prompt": "融合后：保留 <Picture 1> 的黄色多层营房与 <Picture 2> 的装甲车，置入破晓冷雾营区，去除参考图水印。",
                            "negative_prompt": "",
                            "prompt_notes": "",
                        }
                    )
                if images:
                    return schema.model_validate(
                        {
                            "image_prompt": "24mm 广角，将 <Picture 1>（营房）与 <Picture 2>（装甲车）置于破晓冷灰雾中",
                            "negative_prompt": "水印文字",
                            "prompt_notes": "多图绑定",
                        }
                    )
                return schema.model_validate(
                    {
                        "image_prompt": "24mm 广角，绿帆布帐篷与泥地积水（无参考图旧提示词）",
                        "negative_prompt": "水印",
                        "prompt_notes": "旧版草稿",
                    }
                )
            return schema.model_validate(
                {
                    "notes": "测试",
                    "shots": [
                        {
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 24.0,
                            "visual_desc": "营区破晓镜头",
                            "shot_size": "wide",
                            "camera_move": "slow_push_in",
                        }
                    ],
                }
            )

    settings, _ws = tmp_workspace
    img1 = tmp_path / "barracks.png"
    img2 = tmp_path / "armored_tank.png"
    img3 = tmp_path / "sky_mood.png"
    _make_sample_png(img1, 400, 226, "khaki")
    _make_sample_png(img2, 420, 236, "olive")
    _make_sample_png(img3, 380, 214, "steelblue")

    app = create_app(settings)
    vl_llm = _MultimodalRecordingLLM()
    fake_img = _RecordingImageProvider()
    app.state.llm_provider = vl_llm
    app.state.image_provider = fake_img

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "MultiRef MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        slug = create_res.json()["project"]["slug"]
        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/generate", json={}).status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True}).status_code == 200
        assert client.post(f"/api/projects/{slug}/shots/shot_001/keyframes/recommend", json={}).status_code == 200

        # Draft an old prompt BEFORE attaching references (simulating user's exact workflow)
        assert client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt",
            json={"confirm_desc": True},
        ).status_code == 200

        # Batch upload 2 files in one request -> both appended in order
        batch_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upload",
            data={"auto_upscale": "true"},
            files=[
                ("files", ("barracks.png", img1.read_bytes(), "image/png")),
                ("files", ("armored_tank.png", img2.read_bytes(), "image/png")),
            ],
        )
        assert batch_res.status_code == 200
        refs = batch_res.json()["keyframe"]["reference_images"]
        assert len(refs) == 2
        assert refs[0]["label"] == "barracks"
        assert refs[1]["label"] == "armored_tank"

        # PATCH label, role, and reorder ref2 up to position 0
        patch_res = client.patch(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/references/{refs[1]['id']}",
            json={"label": "装甲车", "role": "subject", "move": "up"},
        )
        assert patch_res.status_code == 200
        reordered = patch_res.json()["keyframe"]["reference_images"]
        assert [r["id"] for r in reordered] == [refs[1]["id"], refs[0]["id"]]
        assert reordered[0]["label"] == "装甲车"
        assert patch_res.json()["keyframe"]["selected_ref_hd"] == reordered[0]["path"]

        # Append a 3rd image via single-file field, then upscale specifically the 2nd item, then delete the 3rd
        up3_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upload",
            data={"label": "晨雾天光", "role": "style"},
            files={"file": ("image.png", img3.read_bytes(), "image/png")},
        )
        assert up3_res.status_code == 200
        refs3 = up3_res.json()["keyframe"]["reference_images"]
        assert len(refs3) == 3
        assert refs3[2]["label"] == "晨雾天光" and refs3[2]["role"] == "style"

        up_item_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upscale?ref_id={refs3[1]['id']}"
        )
        assert up_item_res.status_code == 200
        assert up_item_res.json()["keyframe"]["reference_images"][1]["width"] >= refs3[1]["width"]

        del_one = client.delete(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference?ref_id={refs3[2]['id']}"
        )
        assert del_one.status_code == 200
        assert len(del_one.json()["storyboard"]["shots"][0]["keyframes"][0]["reference_images"]) == 2

        # Direct generate-image while prompt still lacks <Picture N> -> triggers VLM auto-fusion!
        gen1 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/generate-image",
            json={"use_reference": True},
        )
        assert gen1.status_code == 200
        g1 = gen1.json()
        assert g1["used_reference_count"] == 2
        assert g1["auto_fused_references"] is True
        assert "<Picture 1>" in g1["used_prompt"] and "<Picture 2>" in g1["used_prompt"]
        assert "<Picture 1>" in fake_img.requests[-1].prompt
        assert len(fake_img.requests[-1].references) == 2
        # Does NOT overwrite user's saved kf.image_prompt unexpectedly
        assert "<Picture 1>" not in g1["keyframe"]["image_prompt"]

        # Regenerate prompt NOW -> Qwen4-VL sees both reference images and embeds <Picture 1>/<Picture 2>
        p_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt",
            json={"confirm_desc": True},
        )
        assert p_res.status_code == 200
        assert len(vl_llm.calls[-1]["images"]) == 2
        assert "<Picture 1>" in p_res.json()["keyframe"]["image_prompt"]
        assert "<Picture 2>" in p_res.json()["keyframe"]["image_prompt"]

        # Generating again when <Picture N> is already present skips auto-fusion
        gen2 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/generate-image",
            json={"use_reference": True},
        )
        assert gen2.status_code == 200
        assert gen2.json()["auto_fused_references"] is False
        assert gen2.json()["used_reference_count"] == 2

        # Enforces MAX_KEYFRAME_REFERENCES (8) cap
        for i in range(6):
            r_add = client.post(
                f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upload",
                files={"file": (f"extra_{i}.png", img1.read_bytes(), "image/png")},
            )
            assert r_add.status_code == 200
        over = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upload",
            files={"file": ("extra_9th.png", img1.read_bytes(), "image/png")},
        )
        assert over.status_code == 400


def test_shot_shared_references_inherit_across_batch_prompt_rewrite_cocreate_and_image_gen(
    tmp_workspace, synthetic_song_wav: Path, tmp_path: Path
):
    class _FL2VSharedRefLLM:
        default_model = "fake-qwen4-fl2v-vl"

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
            if schema.__name__ == "KeyframeRecommendationOutput":
                return schema.model_validate(
                    {
                        "summary": "首尾双帧 FL2V",
                        "keyframe_strategy": {"count": 2, "video_mode": "fl2v", "rationale": "长镜头推进"},
                        "keyframes": [
                            {"role": "first_frame", "desc": "晨雾军营全景与停靠猛士越野车"},
                            {"role": "last_frame", "desc": "推近至营房旗杆与越野车细节特写"},
                        ],
                    }
                )
            if schema.__name__ == "GeneratedImagePromptOutput":
                target_block = user_prompt.split('"target_keyframe"')[1].split('"reference_images"')[0]
                is_last = '"role": "last_frame"' in target_block
                if images:
                    prefix = "尾帧推进特写" if is_last else "首帧极远景航拍"
                    return schema.model_validate(
                        {
                            "image_prompt": f"{prefix}：绑定 <Picture 1> 营房建筑群与 <Picture 2> 军绿猛士，晨曦冷暖对撞。",
                            "negative_prompt": "水印文字",
                            "prompt_notes": "首尾帧统一参考图约束",
                        }
                    )
                return schema.model_validate(
                    {
                        "image_prompt": f"无参考图旧提示词：{'尾帧' if is_last else '首帧'}",
                        "negative_prompt": "水印",
                        "prompt_notes": "旧提示词",
                    }
                )
            if schema.__name__ == "PromptCoCreateLLMOutput":
                return schema.model_validate(
                    {
                        "reply": "已按共享参考图增强金属高光。",
                        "prompt_patch": {
                            "image_prompt": "尾帧推进特写：强化 <Picture 1> 与 <Picture 2> 边缘高光",
                        },
                        "quick_replies": ["继续微调"],
                    }
                )
            return schema.model_validate(
                {
                    "notes": "测试",
                    "shots": [
                        {
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 24.0,
                            "visual_desc": "晨雾高原军营推进长镜头",
                            "shot_size": "wide",
                            "camera_move": "slow_push_in",
                        }
                    ],
                }
            )

    settings, _ws = tmp_workspace
    img_camp = tmp_path / "camp.png"
    img_car = tmp_path / "vehicle.png"
    img_tail_only = tmp_path / "flag_detail.png"
    _make_sample_png(img_camp, 400, 226, "khaki")
    _make_sample_png(img_car, 420, 236, "olive")
    _make_sample_png(img_tail_only, 400, 226, "crimson")

    app = create_app(settings)
    vl_llm = _FL2VSharedRefLLM()
    fake_img = _RecordingImageProvider()
    app.state.llm_provider = vl_llm
    app.state.image_provider = fake_img

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "SharedRef FL2V MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        slug = create_res.json()["project"]["slug"]
        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/generate", json={}).status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True}).status_code == 200
        assert client.post(f"/api/projects/{slug}/shots/shot_001/keyframes/recommend", json={}).status_code == 200

        # 1. Generate initial prompts BEFORE attaching references
        init_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/prompts/generate-all",
            json={"overwrite": False},
        )
        assert init_res.status_code == 200
        assert init_res.json()["generated_count"] == 2

        # 2. Upload 2 references ONLY to first_frame (shot_001_kf_1); leave last_frame empty
        up_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/reference/upload",
            data={"auto_upscale": "true"},
            files=[
                ("files", ("camp.png", img_camp.read_bytes(), "image/png")),
                ("files", ("vehicle.png", img_car.read_bytes(), "image/png")),
            ],
        )
        assert up_res.status_code == 200
        kf1_refs = up_res.json()["keyframe"]["reference_images"]
        assert len(kf1_refs) == 2

        # 3. Click "全部重写" -> both first_frame and last_frame receive the 2 references in VLM!
        vl_llm.calls.clear()
        rewrite_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/prompts/generate-all",
            json={"overwrite": True},
        )
        assert rewrite_res.status_code == 200
        rw_body = rewrite_res.json()
        assert rw_body["generated_count"] == 2

        prompt_calls = [c for c in vl_llm.calls if c["schema"] == "GeneratedImagePromptOutput"]
        assert len(prompt_calls) == 2
        # first_frame runs before last_frame
        assert '"role": "first_frame"' in prompt_calls[0]["user_prompt"]
        assert '"role": "last_frame"' in prompt_calls[1]["user_prompt"]
        assert len(prompt_calls[0]["images"]) == 2
        assert len(prompt_calls[1]["images"]) == 2
        assert '"reference_images_inherited_from_shot": true' in prompt_calls[1]["user_prompt"]
        # last_frame sees first_frame's newly rewritten prompt in peer_keyframes_in_same_shot
        assert "首帧极远景航拍：绑定 <Picture 1> 营房建筑群" in prompt_calls[1]["user_prompt"]

        updated_kfs = rw_body["storyboard"]["shots"][0]["keyframes"]
        assert "<Picture 1>" in updated_kfs[0]["image_prompt"] and "<Picture 2>" in updated_kfs[0]["image_prompt"]
        assert "<Picture 1>" in updated_kfs[1]["image_prompt"] and "<Picture 2>" in updated_kfs[1]["image_prompt"]

        # 4. Co-create prompt on last_frame also receives inherited references
        cc_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_2/prompt-cocreate",
            json={"message": "增强逆光边缘细节"},
        )
        assert cc_res.status_code == 200
        cc_calls = [c for c in vl_llm.calls if c["schema"] == "PromptCoCreateLLMOutput"]
        assert len(cc_calls[-1]["images"]) == 2

        # 5. Generate image for last_frame -> receives same 2 inherited reference images in order
        gen_tail = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_2/generate-image",
            json={"use_reference": True},
        )
        assert gen_tail.status_code == 200
        gt = gen_tail.json()
        assert gt["used_reference_count"] == 2
        assert len(fake_img.requests[-1].references) == 2

        # 6. Uploading a dedicated reference to last_frame overrides inheritance cleanly
        up_tail = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_2/reference/upload",
            data={"label": "旗杆特写"},
            files={"file": ("flag_detail.png", img_tail_only.read_bytes(), "image/png")},
        )
        assert up_tail.status_code == 200
        vl_llm.calls.clear()
        p_tail = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_2/prompt",
            json={"confirm_desc": True},
        )
        assert p_tail.status_code == 200
        last_call = vl_llm.calls[-1]
        assert len(last_call["images"]) == 1
        assert '"reference_images_inherited_from_shot": false' in last_call["user_prompt"]


