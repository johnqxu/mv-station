"""Project-shared asset CRUD and automatic keyframe reference selection tests."""

from __future__ import annotations

import binascii
import struct
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mv_studio.api.app import create_app
from mv_studio.core.workspace import utc_now_iso
from mv_studio.providers.keyframe_planner import (
    _collect_effective_ref_entries,
    _filter_generation_references,
    _is_face_detail_shot,
    generate_keyframe_image,
    generate_keyframe_image_prompt,
)
from mv_studio.schemas import (
    GeneratedImagePromptOutput,
    KeyframeItem,
    KeyframeReferenceItem,
    ProjectAssetItem,
    Shot,
    StoryboardDocument,
)


def _png_bytes(width: int = 4, height: int = 4) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = binascii.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    pixels = b"".join(b"\x00" + b"\x40\x70\x90\xff" * width for _ in range(height))
    return b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)),
            chunk(b"IDAT", zlib.compress(pixels)),
            chunk(b"IEND", b""),
        ]
    )


def _asset(asset_id: str, label: str, *, role: str = "subject", enabled: bool = True, aliases: list[str] | None = None) -> ProjectAssetItem:
    now = utc_now_iso()
    return ProjectAssetItem(
        id=asset_id,
        path=f"assets/{asset_id}.png",
        label=label,
        role=role,
        source="project_asset",
        description=f"{label}的项目共享描述",
        aliases=aliases or [],
        width=4,
        height=4,
        enabled=enabled,
        created_at=now,
        updated_at=now,
    )


def _save_single_shot(ws, slug: str, kf: KeyframeItem) -> None:
    doc = StoryboardDocument(
        variant_id="project_assets_v1",
        source_model="test",
        mode="visual_impact",
        shots=[
            Shot(
                id="shot_001",
                index=1,
                section_id="sec_1",
                start_s=0.0,
                end_s=4.0,
                visual_desc="雨夜城市的电影感画面",
                keyframes=[kf],
            )
        ],
    )
    ws.save_variant(slug, doc, activate=True)


class _RecordingImageProvider:
    def __init__(self) -> None:
        self.requests = []

    async def generate(self, request):
        self.requests.append(request)
        output = Path(request.output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(_png_bytes())
        return str(output)


class _RecordingPromptLLM:
    default_model = "fake-project-assets-qwen"

    def __init__(self) -> None:
        self.calls = []

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, **kwargs):
        self.calls.append({"images": images, "user_prompt": user_prompt})
        return GeneratedImagePromptOutput(
            image_prompt="雨夜城市，主角林夏站在霓虹灯下 <Picture 1>",
            negative_prompt="水印",
            prompt_notes="测试",
        )


def test_project_asset_crud_media_sort_and_file_cleanup(tmp_workspace):
    settings, ws = tmp_workspace
    cfg = ws.create_project(title="Project Assets CRUD", mode="visual_impact")
    app = create_app(settings)

    with TestClient(app) as client:
        first = client.post(
            f"/api/projects/{cfg.slug}/assets/upload",
            data={
                "auto_upscale": "false",
                "label": "主角林夏",
                "role": "character",
                "description": "短黑发，红色风衣",
                "aliases": "林夏，小夏",
            },
            files={"file": ("hero.png", _png_bytes(), "image/png")},
        )
        assert first.status_code == 200, first.text
        first_item = first.json()["added"][0]
        assert first_item["label"] == "主角林夏"
        assert first_item["aliases"] == ["林夏", "小夏"]
        assert first_item["source"] == "project_asset"
        first_path = ws.project_dir(cfg.slug) / first_item["path"]
        assert first_path.is_file()
        assert client.get(f"/api/projects/{cfg.slug}/media/{first_item['path']}").status_code == 200

        second = client.post(
            f"/api/projects/{cfg.slug}/assets/upload",
            data={"auto_upscale": "false", "label": "红色摩托车", "role": "subject"},
            files={"files": ("bike.png", _png_bytes(), "image/png")},
        )
        assert second.status_code == 200, second.text
        second_item = second.json()["added"][0]
        assert second.json()["total"] == 2

        updated = client.patch(
            f"/api/projects/{cfg.slug}/assets/{second_item['id']}",
            json={"enabled": False, "description": "复古红色机车", "aliases": ["机车"], "move": "up"},
        )
        assert updated.status_code == 200, updated.text
        assert [item["id"] for item in updated.json()["assets"]] == [second_item["id"], first_item["id"]]
        assert updated.json()["enabled_count"] == 1
        assert updated.json()["asset"]["enabled"] is False
        assert updated.json()["asset"]["description"] == "复古红色机车"

        listed = client.get(f"/api/projects/{cfg.slug}/assets")
        assert listed.status_code == 200
        assert listed.json()["total"] == 2

        deleted = client.delete(f"/api/projects/{cfg.slug}/assets/{first_item['id']}")
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["total"] == 1
        assert not first_path.exists()
        assert client.get(f"/api/projects/{cfg.slug}/media/{first_item['path']}").status_code == 404


@pytest.mark.asyncio
async def test_prompt_generation_sends_only_enabled_project_assets(tmp_workspace):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="Enabled Assets", mode="visual_impact")
    pdir = ws.project_dir(cfg.slug)
    enabled = _asset("asset_enabled", "主角林夏", role="character", aliases=["小夏"])
    disabled = _asset("asset_disabled", "秘密道具", enabled=False)
    ws.save_project_assets(cfg.slug, [enabled, disabled])
    for item in (enabled, disabled):
        (pdir / item.path).write_bytes(_png_bytes())
    _save_single_shot(ws, cfg.slug, KeyframeItem(id="kf_1", desc="林夏在雨夜回头", use_character_anchor=True))

    llm = _RecordingPromptLLM()
    await generate_keyframe_image_prompt(ws, llm, cfg.slug, "shot_001", "kf_1")

    assert len(llm.calls) == 1
    assert llm.calls[0]["images"] == [str(pdir / enabled.path)]
    assert "主角林夏" in llm.calls[0]["user_prompt"]
    assert "短黑发" not in llm.calls[0]["user_prompt"]
    assert "秘密道具" not in llm.calls[0]["user_prompt"]


@pytest.mark.asyncio
async def test_generation_filters_project_assets_and_remaps_picture_tags(tmp_workspace):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="Remap Assets", mode="visual_impact")
    pdir = ws.project_dir(cfg.slug)
    local_rel = "refs/local.png"
    (pdir / local_rel).parent.mkdir(parents=True, exist_ok=True)
    (pdir / local_rel).write_bytes(_png_bytes())
    unused = _asset("asset_bike", "红色摩托车")
    used = _asset("asset_hero", "主角林夏", role="character")
    ws.save_project_assets(cfg.slug, [unused, used])
    for item in (unused, used):
        (pdir / item.path).write_bytes(_png_bytes())

    kf = KeyframeItem(
        id="kf_1",
        desc="林夏经过街灯",
        image_prompt="雨夜街灯沿用 <Picture 1>，林夏外观沿用 <Picture 3>。",
        reference_images=[
            KeyframeReferenceItem(id="local", path=local_rel, label="街灯", source="upload")
        ],
    )
    _save_single_shot(ws, cfg.slug, kf)
    provider = _RecordingImageProvider()

    _doc, saved_kf, _path, meta = await generate_keyframe_image(
        ws,
        provider,
        cfg.slug,
        "shot_001",
        "kf_1",
        llm=None,
    )

    assert len(provider.requests) == 1
    request = provider.requests[0]
    assert [ref.label for ref in request.references] == ["街灯", "主角林夏"]
    assert request.prompt == "雨夜街灯沿用 <Picture 1>，林夏外观沿用 <Picture 2>。"
    assert meta["used_reference_count"] == 2
    assert meta["used_project_asset_count"] == 1
    assert [ref.path for ref in saved_kf.reference_images] == [local_rel]


def test_no_tag_fallback_uses_aliases_and_character_anchor(tmp_workspace):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="Fallback Assets", mode="visual_impact")
    pdir = ws.project_dir(cfg.slug)
    bike = _asset("asset_bike", "红色摩托车", aliases=["机车"])
    hero = _asset("asset_hero", "林夏", role="character")
    unused = _asset("asset_room", "旧卧室", role="scene")
    for item in (bike, hero, unused):
        (pdir / item.path).write_bytes(_png_bytes())
    shot = Shot(id="shot_001", index=1, section_id="sec_1", start_s=0, end_s=4, visual_desc="夜市街道")
    kf = KeyframeItem(id="kf_1", desc="小夏骑行", use_character_anchor=True)
    entries, _inherited = _collect_effective_ref_entries(pdir, shot, kf, [bike, hero, unused])

    selected, prompt = _filter_generation_references(
        entries,
        "小夏骑机车穿过夜市",
        shot,
        kf,
        use_character_anchor=True,
    )
    assert [item.label for item, _path in selected] == ["红色摩托车", "林夏"]
    assert prompt == "小夏骑机车穿过夜市"

    selected_without_anchor, _prompt = _filter_generation_references(
        entries,
        "空旷夜市，没有人物和车辆",
        shot,
        kf,
        use_character_anchor=False,
    )
    assert selected_without_anchor == []


@pytest.mark.asyncio
async def test_face_detail_generation_uses_hd_prompt_and_focused_project_references(tmp_workspace):
    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="Face Detail Assets", mode="story_character")
    pdir = ws.project_dir(cfg.slug)
    body = _asset("asset_body", "主角全身照", role="character")
    face = _asset("asset_face", "主角面部正面照", role="character")
    bridge_1 = _asset("asset_bridge_1", "桥 1", role="scene")
    bridge_2 = _asset("asset_bridge_2", "桥 2", role="scene")
    assets = [body, face, bridge_1, bridge_2]
    ws.save_project_assets(cfg.slug, assets)
    for item in assets:
        (pdir / item.path).write_bytes(_png_bytes())

    original_prompt = (
        "85mm中景，女孩正面回头，面部参照 <Picture 2>，服装参照 <Picture 1>，"
        "黑色微湿长发被侧风吹散遮住半张脸，面部无硬阴影仅灰阶渐变；"
        "桥体参照 <Picture 3> 与 <Picture 4>。"
    )
    kf = KeyframeItem(
        id="kf_1",
        desc="女孩回头张望，下颌微收，眼神犹疑",
        image_prompt=original_prompt,
        use_character_anchor=True,
    )
    _save_single_shot(ws, cfg.slug, kf)
    provider = _RecordingImageProvider()

    _doc, saved_kf, _path, meta = await generate_keyframe_image(
        ws,
        provider,
        cfg.slug,
        "shot_001",
        "kf_1",
        llm=None,
    )

    request = provider.requests[0]
    assert (request.width, request.height) == (1536, 864)
    assert [ref.label for ref in request.references] == ["主角全身照", "主角面部正面照", "桥 1"]
    assert "遮住半张脸" not in request.prompt
    assert "面部无硬阴影" not in request.prompt
    assert "双眼与主要五官完整露出" in request.prompt
    assert "人物面部为主要对焦点" in request.prompt
    assert "<Picture 4>" not in request.prompt
    assert saved_kf.image_prompt == original_prompt
    assert meta["face_detail_optimized"] is True
    assert (meta["generation_width"], meta["generation_height"]) == (1536, 864)


def test_face_detail_detection_excludes_wide_and_body_only_closeups():
    face_shot = Shot(
        id="face",
        start_s=0,
        end_s=2,
        shot_size="medium_close",
        visual_desc="中近景，女孩面对镜头，眼神坚定，面部仅灰阶渐变，三脚架固定",
    )
    face_kf = KeyframeItem(id="face_kf", desc="面部五官清晰", use_character_anchor=True)
    assert _is_face_detail_shot(face_shot, face_kf, "女孩面部特写", True) is True

    hand_shot = Shot(
        id="hand",
        start_s=0,
        end_s=2,
        shot_size="close_up",
        visual_desc="特写，女孩右手握紧栏杆",
    )
    hand_kf = KeyframeItem(id="hand_kf", desc="手部特写，指节收紧", use_character_anchor=True)
    assert _is_face_detail_shot(hand_shot, hand_kf, "右手与栏杆细节", True) is False

    wide_shot = Shot(
        id="wide",
        start_s=0,
        end_s=2,
        shot_size="medium_wide",
        visual_desc="中远景，女孩回头，人物只占画面三分之一",
    )
    assert _is_face_detail_shot(wide_shot, face_kf, "女孩面部朝向镜头", True) is False
    assert _is_face_detail_shot(face_shot, face_kf, "女孩面部特写", False) is False
