"""Tests for Qwen4 reference recommendation, local vector gallery lookup, adoption, rejection, and wishlist export."""

import json
import struct
import zlib
from pathlib import Path
from typing import Any
from fastapi.testclient import TestClient
import pytest

from mv_studio.api.app import create_app
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.schemas import MusicSection, MusicStructure, Shot, StoryboardDocument


def _write_solid_png(path: Path, width: int = 1280, height: int = 720, rgb: tuple[int, int, int] = (32, 96, 160)) -> None:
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


class _FakeGallery(LocalGalleryProvider):
    """Fake vector gallery backed by real files on disk inside tmp_path."""

    def __init__(self, gallery_dir: Path) -> None:
        super().__init__(gallery_dir)
        self.desert_upgraded = False

    def is_available(self) -> bool:
        return bool(self.gallery_dir and self.gallery_dir.is_dir())

    async def info(self) -> dict[str, Any]:
        return {
            "count": 2085 if self.desert_upgraded else 2084,
            "branches": ["海军", "陆军", "空军", "特种作战"],
            "topics": [
                {
                    "top": "装备",
                    "branch": "海军",
                    "topic": "055驱逐舰",
                    "count": 12,
                    "dir_hint": "01-装备/海军/055驱逐舰",
                },
                {
                    "top": "场景",
                    "branch": "特种作战",
                    "topic": "",
                    "count": 8,
                    "dir_hint": "03-场景/特种作战",
                },
            ],
        }

    async def search_batch(self, queries: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        results: list[list[dict[str, Any]]] = []
        for q in queries:
            text = str(q.get("query") or "")
            if "055" in text or "驱逐舰" in text:
                results.append(
                    [
                        {
                            "path": "01-装备/海军/055驱逐舰/ddg_103.png",
                            "score": 0.512,
                            "top": "装备",
                            "branch": "海军",
                            "topic": "055驱逐舰",
                            "name": "ddg_103",
                            "noise": False,
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                )
            elif "沙漠" in text or "沙丘" in text:
                if self.desert_upgraded:
                    results.append(
                        [
                            {
                                "path": "03-场景/荒漠/desert_ambush.png",
                                "score": 0.531,
                                "top": "场景",
                                "branch": "荒漠",
                                "topic": "",
                                "name": "desert_ambush",
                                "noise": False,
                                "width": 1280,
                                "height": 720,
                            }
                        ]
                    )
                else:
                    results.append(
                        [
                            {
                                "path": "03-场景/特种作战/fallback_low.png",
                                "score": 0.391,
                                "top": "场景",
                                "branch": "特种作战",
                                "topic": "",
                                "name": "fallback_low",
                                "noise": False,
                                "width": 1280,
                                "height": 720,
                            }
                        ]
                    )
            else:
                results.append([])
        return results


class _FakeRefRecommendLLM:
    default_model = "fake-qwen4-ref-plan"

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
        assert schema.__name__ == "ShotRefPlanChunkOutput"
        assert "01-装备/海军/055驱逐舰" in system_prompt
        return schema.model_validate(
            {
                "summary": "为海上编队与沙漠潜伏段规划参考图",
                "items": [
                    {
                        "shot_id": "shot_001",
                        "label": "055驱逐舰",
                        "role": "subject",
                        "reason": "第1镜海上编队主舰外形锚定",
                        "query_zh": "055驱逐舰 海上破浪",
                        "search_keywords": ["Type 055 destroyer", "PLANS Nanchang DDG-101"],
                        "keep_keywords": ["055", "renhai", "nanchang"],
                        "suggested_branch": "海军",
                        "suggested_out_dir": "01-装备/海军/055驱逐舰",
                    },
                    {
                        "shot_id": "shot_002",
                        "label": "沙漠潜伏阵地",
                        "role": "scene",
                        "reason": "第2镜荒漠沙丘狙击伏击环境参考",
                        "query_zh": "沙漠沙脊 狙击手 伪装网潜伏",
                        "search_keywords": ["desert sniper camouflage dune", "arid ridge ambush"],
                        "keep_keywords": ["desert", "dune", "camouflage"],
                        "suggested_branch": "特种作战",
                        "suggested_out_dir": "03-场景/荒漠作战",
                    },
                    {
                        "shot_id": "shot_003",
                        "label": "055驱逐舰",
                        "role": "subject",
                        "reason": "第3镜再次出现055驱逐舰近景",
                        "query_zh": "055驱逐舰 舰艏破浪近景",
                        "search_keywords": ["Type 055 destroyer bow wave"],
                        "keep_keywords": ["055", "destroyer"],
                        "suggested_branch": "海军",
                        "suggested_out_dir": "01-装备/海军/055驱逐舰",
                    },
                ],
            }
        )


def test_gallery_provider_path_traversal_and_wishlist_write(tmp_path: Path):
    gal_root = tmp_path / "gallery"
    img_ok = gal_root / "01-装备" / "海军" / "055.png"
    _write_solid_png(img_ok, 1280, 720)
    (gal_root / "secret.txt").write_text("nope", encoding="utf-8")
    outside = tmp_path / "outside.png"
    _write_solid_png(outside, 1280, 720)

    provider = LocalGalleryProvider(gal_root)
    assert provider.resolve_image_path("01-装备/海军/055.png") == img_ok.resolve()

    with pytest.raises(PermissionError):
        provider.resolve_image_path("../outside.png")
    with pytest.raises(PermissionError):
        provider.resolve_image_path(".index/hidden.png")
    with pytest.raises(PermissionError):
        provider.resolve_image_path("secret.txt")
    with pytest.raises(FileNotFoundError):
        provider.resolve_image_path("01-装备/海军/missing.png")

    saved = provider.save_wishlist_files("my-mv_01", '{"ok": true}\n', "# checklist\n")
    assert Path(saved["json_path"]).is_file()
    assert Path(saved["md_path"]).is_file()
    assert Path(saved["requests_dir"]) == (gal_root / "requests").resolve()


def test_qwen_ref_recommend_adopt_reject_rematch_and_wishlist_e2e(
    tmp_workspace,
    tmp_path: Path,
    synthetic_song_wav: Path,
):
    settings, ws = tmp_workspace
    gal_root = tmp_path / "fake_gallery"
    _write_solid_png(gal_root / "01-装备" / "海军" / "055驱逐舰" / "ddg_103.png", 1280, 720)
    _write_solid_png(gal_root / "03-场景" / "特种作战" / "fallback_low.png", 1280, 720)
    _write_solid_png(gal_root / "03-场景" / "荒漠" / "desert_ambush.png", 1280, 720)

    fake_gallery = _FakeGallery(gal_root)
    app = create_app(settings)
    app.state.llm_provider = _FakeRefRecommendLLM()
    app.state.gallery_provider = fake_gallery

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Gallery Match MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        music = MusicStructure(
            audio_path="audio/song.wav",
            duration_s=12.0,
            bpm=120.0,
            beats=[round(i * 0.5, 2) for i in range(25)],
            sections=[MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=12.0, avg_energy=0.6, peak_energy=0.8)],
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
                            "end_s": 4.0,
                            "visual_desc": "全景 055 驱逐舰高速破浪前行",
                            "keyframes": [{"id": "shot_001_kf_1", "role": "first_frame", "desc": "055驱逐舰破浪"}],
                        }
                    ),
                    Shot.model_validate(
                        {
                            "id": "shot_002",
                            "index": 2,
                            "section_id": "sec_1",
                            "start_s": 4.0,
                            "end_s": 8.0,
                            "visual_desc": "中景荒漠沙丘潜伏狙击阵地",
                            "keyframes": [{"id": "shot_002_kf_1", "role": "first_frame", "desc": "沙脊潜伏阵地"}],
                        }
                    ),
                    Shot.model_validate(
                        {
                            "id": "shot_003",
                            "index": 3,
                            "section_id": "sec_1",
                            "start_s": 8.0,
                            "end_s": 12.0,
                            "visual_desc": "近景 055 驱逐舰舰艏浪花",
                            # Intentionally zero keyframes -> adopt must auto-create shot_003_kf_1!
                            "keyframes": [],
                        }
                    ),
                ],
            ),
            activate=True,
        )

        # 1. Gallery status, search & media routes
        stat = client.get("/api/gallery/status")
        assert stat.status_code == 200
        assert stat.json()["available"] is True
        assert stat.json()["total_images"] == 2084

        search_res = client.post("/api/gallery/search", json={"query": "055驱逐舰", "limit": 5})
        assert search_res.status_code == 200
        hits = search_res.json()["results"]
        assert len(hits) == 1
        assert hits[0]["score"] == pytest.approx(0.512)
        media_res = client.get(hits[0]["preview_url"])
        assert media_res.status_code == 200
        assert media_res.content.startswith(b"\x89PNG")

        # 2. Qwen4 recommend + batch vector match
        rec_res = client.post(
            f"/api/projects/{slug}/references/recommend",
            json={"match_threshold": 0.46, "overwrite": True},
        )
        assert rec_res.status_code == 200
        rec_body = rec_res.json()
        assert rec_body["stats"]["total"] == 3
        assert rec_body["stats"]["pending"] == 2  # shot_001 & shot_003 matched 055 at 0.512
        assert rec_body["stats"]["no_match"] == 1  # shot_002 scored 0.391 < 0.46

        items = rec_body["plan"]["items"]
        ship_item_1 = next(it for it in items if it["shot_id"] == "shot_001")
        desert_item = next(it for it in items if it["shot_id"] == "shot_002")
        ship_item_3 = next(it for it in items if it["shot_id"] == "shot_003")

        # 3. Director adopts ship photo across matching labels ("055驱逐舰")
        adopt_res = client.post(
            f"/api/projects/{slug}/references/items/{ship_item_1['id']}/adopt",
            json={
                "gallery_path": "01-装备/海军/055驱逐舰/ddg_103.png",
                "apply_to_same_label": True,
            },
        )
        assert adopt_res.status_code == 200
        adopt_body = adopt_res.json()
        assert adopt_body["stats"]["adopted"] == 2
        resolved = adopt_body["storyboard"]["resolved_shots"]
        assert resolved[0]["media_level"] == "L1"
        assert resolved[2]["media_level"] == "L1"
        assert resolved[2]["keyframes"][0]["id"] == "shot_003_kf_1"
        assert resolved[2]["keyframes"][0]["reference_images"][0]["source"] == "local_gallery"

        # 4. Un-adopt shot_003 then reject it as unsuitable -> enters missing wishlist
        unadopt_res = client.patch(
            f"/api/projects/{slug}/references/items/{ship_item_3['id']}",
            json={"unadopt": True},
        )
        assert unadopt_res.status_code == 200
        assert unadopt_res.json()["storyboard"]["resolved_shots"][2]["media_level"] == "L0"

        rej_res = client.patch(
            f"/api/projects/{slug}/references/items/{ship_item_3['id']}",
            json={"status": "rejected", "reject_note": "需要舰艏近景仰拍视角"},
        )
        assert rej_res.status_code == 200
        assert rej_res.json()["stats"]["rejected"] == 1
        assert rej_res.json()["stats"]["missing_count"] == 2  # desert no_match + ship_item_3 rejected

        # 5. Export wishlist (JSON + Markdown + direct save to gallery/requests/)
        wish_res = client.get(f"/api/projects/{slug}/references/wishlist?format=json&dedupe=true")
        assert wish_res.status_code == 200
        wish = wish_res.json()
        assert wish["summary"]["adopted_count"] == 1
        assert wish["summary"]["no_match_count"] == 1
        assert wish["summary"]["rejected_count"] == 1
        assert wish["summary"]["task_count"] == 2
        labels = {t["label"]: t for t in wish["download_tasks"]}
        assert "055驱逐舰" in labels and "沙漠潜伏阵地" in labels
        assert labels["055驱逐舰"]["director_note"] == "需要舰艏近景仰拍视角"
        assert labels["055驱逐舰"]["out"] == "01-装备/海军/055驱逐舰"

        md_res = client.get(f"/api/projects/{slug}/references/wishlist?format=markdown&dedupe=true")
        assert md_res.status_code == 200
        assert "沙漠潜伏阵地" in md_res.text
        assert "需要舰艏近景仰拍视角" in md_res.text

        exp_res = client.post(f"/api/projects/{slug}/references/wishlist/export-to-gallery", json={"dedupe": True})
        assert exp_res.status_code == 200
        saved_json = Path(exp_res.json()["json_path"])
        saved_md = Path(exp_res.json()["md_path"])
        assert saved_json.is_file() and saved_md.is_file()
        parsed = json.loads(saved_json.read_text(encoding="utf-8"))
        assert len(parsed["download_tasks"]) == 2

        # 6. After gallery adds desert photo and rebuilds index -> rematch promotes desert to pending, preserves rejected!
        fake_gallery.desert_upgraded = True
        rematch_res = client.post(f"/api/projects/{slug}/references/rematch", json={"only_unresolved": True})
        assert rematch_res.status_code == 200
        rm_items = rematch_res.json()["plan"]["items"]
        rm_desert = next(it for it in rm_items if it["id"] == desert_item["id"])
        rm_ship3 = next(it for it in rm_items if it["id"] == ship_item_3["id"])
        assert rm_desert["status"] == "pending"
        assert rm_desert["best_score"] == pytest.approx(0.531)
        # Same candidate image on ship_item_3 stays rejected instead of nagging director again
        assert rm_ship3["status"] == "rejected"
