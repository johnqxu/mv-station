"""Unit and end-to-end API tests for Step 3 keyframe planning, image prompt generation, and LLM co-creation."""

from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from mv_studio.api.app import create_app
from mv_studio.core.workspace import utc_now_iso
from mv_studio.providers.keyframe_planner import cocreate_keyframe_prompt_turn, recommend_shot_keyframes
from mv_studio.schemas import (
    BriefConfig,
    GeneratedImagePromptOutput,
    KeyframeItem,
    KeyframeRecommendationOutput,
    PromptCoCreateLLMOutput,
    Shot,
    StoryboardDocument,
)


def test_step3_schemas_tolerate_aliases_and_backward_compat():
    # Legacy KeyframeItem JSON parses with default prompt fields
    legacy = KeyframeItem.model_validate({"id": "shot_001_kf_1", "role": "first_frame", "desc": "晨雾驱逐舰"})
    assert legacy.image_prompt == ""
    assert legacy.desc_confirmed is False
    assert legacy.prompt_confirmed is False

    # Alias keys and Chinese roles for KeyframeRecommendationOutput
    rec = KeyframeRecommendationOutput.model_validate(
        {
            "note": "首尾帧拉开距离变化",
            "strategy": {"count": 2, "video_mode": "fl2v", "rationale": "从全景推入近景"},
            "frames": [
                {"role": "开头首帧", "description": "远景晨雾海面驱逐舰轮廓", "use_character_anchor": True},
                {"role": "尾帧", "画面描述": "近景舰首破浪飞溅", "search_queries": "warship bow waves"},
            ],
        }
    )
    assert rec.summary == "首尾帧拉开距离变化"
    assert [kf.role for kf in rec.keyframes] == ["first_frame", "last_frame"]
    assert rec.keyframes[1].search_queries == ["warship bow waves"]

    # Chinese aliases + list flattening for GeneratedImagePromptOutput
    gen = GeneratedImagePromptOutput.model_validate(
        {
            "正向提示词": ["35mm电影广角镜头", "深蓝钢铁舰体劈开白色浪花"],
            "负向提示词": ["水印文字", "过曝死白"],
            "构图说明": "低仰角突出军舰压迫感",
        }
    )
    assert "35mm电影广角镜头" in gen.image_prompt
    assert "水印文字" in gen.negative_prompt
    assert gen.prompt_notes == "低仰角突出军舰压迫感"

    # PromptCoCreateLLMOutput rescues flat keys when prompt_patch is missing
    cc = PromptCoCreateLLMOutput.model_validate(
        {
            "reply": "已调高金色侧逆光高光。",
            "正向提示词": "35mm低仰角广角镜头，金色破晓侧逆光照亮舰体边缘...",
            "quick_replies": "再拉近景别\n增加海雾层次",
        }
    )
    assert cc.prompt_patch.image_prompt.startswith("35mm低仰角")
    assert cc.quick_replies == ["再拉近景别", "增加海雾层次"]


class _RecordingKeyframeLLM:
    default_model = "fake-qwen4-step3"

    def __init__(self, omit_patch_first: bool = False) -> None:
        self.calls: list[dict] = []
        self.omit_patch_first = omit_patch_first

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
        self.calls.append({"schema": schema.__name__, "system": system_prompt, "user": user_prompt})
        if schema.__name__ == "KeyframeRecommendationOutput":
            return schema.model_validate(
                {
                    "summary": "前奏慢推建议双帧首尾变化，强化金属细节进入。",
                    "keyframe_strategy": {"count": 2, "video_mode": "fl2v", "rationale": "从远景海雾推进到甲板近景"},
                    "keyframes": [
                        {
                            "role": "first_frame",
                            "desc": "大远景晨雾海面，驱逐舰剪影在冷灰薄雾中缓慢浮现",
                            "search_queries": ["wide shot warship misty sea"],
                            "use_character_anchor": True,  # must be forced False in no_protagonist mode
                        },
                        {
                            "role": "last_frame",
                            "desc": "中近景低仰角甲板主炮与破浪舰首，侧逆光金属反光强烈",
                            "search_queries": ["low angle warship bow golden rim light"],
                            "use_character_anchor": True,
                        },
                    ],
                }
            )
        if schema.__name__ == "GeneratedImagePromptOutput":
            return schema.model_validate(
                {
                    "image_prompt": "35mm电影广角定格，清晨冷灰海雾笼罩深海，铁灰驱逐舰轮廓破浪驶来，侧逆光破晓金橙高光勾勒舰体棱线",
                    "negative_prompt": "字幕水印，塑料玩具质感，模糊变形",
                    "prompt_notes": "采用冷灰海雾与破晓金边冷暖对撞，强化舰体压迫感",
                    "search_queries": ["cinematic warship dawn fog rim light"],
                }
            )
        if schema.__name__ == "PromptCoCreateLLMOutput":
            return schema.model_validate(
                {
                    "reply": "已按你的要求强化破晓金色逆光并放大浪花飞溅质感。",
                    "prompt_patch": {} if self.omit_patch_first else {
                        "image_prompt": "24mm低仰角广角电影画面，深海墨青巨浪在舰首炸裂飞溅，破晓金色强逆光穿过海雾照亮钢铁舷窗",
                        "prompt_notes": "改用 24mm 广角近海面机位并加重浪花逆光散射",
                    },
                    "quick_replies": ["把天空压得更深沉", "增强船身水珠反光"],
                }
            )
        if schema.__name__ == "PromptPatch":
            return schema.model_validate(
                {
                    "image_prompt": "自愈提取：24mm低仰角广角，破晓金色强逆光照亮飞溅白色浪花与钢铁舰首"
                }
            )
        return schema.model_validate(
            {
                "notes": "分镜生成测试",
                "shots": [
                    {
                        "section_id": "sec_1",
                        "start_s": 0.0,
                        "end_s": 12.0,
                        "visual_desc": "大远景晨雾海面驱逐舰轮廓推进",
                        "shot_size": "extreme_wide",
                        "camera_move": "slow_push_in",
                    },
                    {
                        "section_id": "sec_2",
                        "start_s": 12.0,
                        "end_s": 24.0,
                        "visual_desc": "中景甲板列队与旗帜迎风招展",
                        "shot_size": "medium",
                        "camera_move": "pan_right",
                    },
                ],
            }
        )


@pytest.mark.asyncio
async def test_no_protagonist_and_prompt_cocreate_rescue(tmp_workspace, synthetic_song_wav: Path):

    _settings, ws = tmp_workspace
    cfg = ws.create_project(title="No Protagonist KF", mode="visual_impact", audio_src_path=synthetic_song_wav)
    brief = ws.load_brief(cfg.slug)
    assert brief.no_protagonist is True
    ws.save_brief(cfg.slug, BriefConfig(no_protagonist=True, theme="远海护航", visual_style="冷峻胶片"))
    doc = StoryboardDocument(
        variant_id="qwen4_v1",
        mode="visual_impact",
        created_at=utc_now_iso(),
        approved=True,
        approved_at=utc_now_iso(),
        shots=[Shot(id="shot_001", index=1, section_id="sec_1", start_s=0.0, end_s=8.0, visual_desc="海上舰影推进")],
    )
    ws.save_variant(cfg.slug, doc, activate=True)

    llm = _RecordingKeyframeLLM(omit_patch_first=True)
    saved, summary, _model = await recommend_shot_keyframes(ws, llm, cfg.slug, "shot_001")
    assert "双帧" in summary
    assert len(saved.shots[0].keyframes) == 2
    # Must force use_character_anchor False in no_protagonist mode
    assert all(not kf.use_character_anchor for kf in saved.shots[0].keyframes)
    assert '"protagonist":' not in llm.calls[0]["user"]
    # Preserves approved flag
    assert saved.approved is True

    # Co-creation fallback extraction works when LLM leaves prompt_patch empty
    session, reply, updated_fields, _m = await cocreate_keyframe_prompt_turn(
        ws,
        llm,
        cfg.slug,
        "shot_001",
        "shot_001_kf_1",
        user_message="请把逆光金色和浪花飞溅再加强一点",
        current_image_prompt="原始提示词",
    )
    assert "image_prompt" in updated_fields
    assert session.draft_image_prompt.startswith("自愈提取：")
    assert "image_prompt" in reply.updated_fields


def test_keyframes_api_end_to_end(tmp_workspace, synthetic_song_wav: Path):
    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _RecordingKeyframeLLM(omit_patch_first=False)

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Step3 API MV", "mode": "visual_impact", "lyrics_text": "[00:01.00]第一句歌词"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/generate", json={}).status_code == 200
        approve_res = client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True})
        assert approve_res.status_code == 200
        assert approve_res.json()["storyboard"]["approved"] is True

        # 1. Recommend keyframes for shot_001
        rec_res = client.post(f"/api/projects/{slug}/shots/shot_001/keyframes/recommend", json={})
        assert rec_res.status_code == 200
        rec_body = rec_res.json()
        assert rec_body["summary"]
        assert rec_body["storyboard"]["approved"] is True
        shot1 = rec_body["storyboard"]["shots"][0]
        assert shot1["keyframe_strategy"]["video_mode"] == "fl2v"
        assert [kf["id"] for kf in shot1["keyframes"]] == ["shot_001_kf_1", "shot_001_kf_2"]
        assert all(not kf["use_character_anchor"] for kf in shot1["keyframes"])

        # 2. Manual PUT edit preserves Step 2 approval
        shot1["keyframes"][0]["desc"] = "手工润色后的第一帧晨雾海面描写"
        put_res = client.put(
            f"/api/projects/{slug}/shots/shot_001/keyframes",
            json={"keyframe_strategy": shot1["keyframe_strategy"], "keyframes": shot1["keyframes"]},
        )
        assert put_res.status_code == 200
        assert put_res.json()["storyboard"]["approved"] is True
        assert put_res.json()["storyboard"]["shots"][0]["keyframes"][0]["desc"] == "手工润色后的第一帧晨雾海面描写"

        # 3. Generate image prompt for kf_1 from confirmed desc
        prm_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt",
            json={"desc": "定稿后的第一帧晨雾海面描写", "confirm_desc": True},
        )
        assert prm_res.status_code == 200
        prm_body = prm_res.json()
        assert prm_body["keyframe"]["desc_confirmed"] is True
        assert "35mm电影广角定格" in prm_body["keyframe"]["image_prompt"]
        assert prm_body["storyboard"]["approved"] is True

        # 4. Generate all remaining prompts for shot_001 without overwriting kf_1
        all_res = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/prompts/generate-all",
            json={"overwrite": False},
        )
        assert all_res.status_code == 200
        assert all_res.json()["generated_count"] == 1
        assert all_res.json()["storyboard"]["approved"] is True
        kfs_after_all = all_res.json()["storyboard"]["shots"][0]["keyframes"]
        assert kfs_after_all[1]["desc_confirmed"] is True
        assert kfs_after_all[1]["image_prompt"]

        # 5. Co-create GET / POST / DELETE prompt refinement
        cc_get = client.get(f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt-cocreate")
        assert cc_get.status_code == 200
        assert "35mm电影广角定格" in cc_get.json()["draft_image_prompt"]

        cc_post = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt-cocreate",
            json={"message": "改成 24mm 低仰角突出浪花", "current_image_prompt": kfs_after_all[0]["image_prompt"]},
        )
        assert cc_post.status_code == 200
        assert "image_prompt" in cc_post.json()["updated_fields"]
        assert "24mm" in cc_post.json()["draft_image_prompt"]

        cc_del = client.delete(f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/prompt-cocreate")
        assert cc_del.status_code == 200
        assert cc_del.json()["messages"] == []


class _FakeImageProvider:
    supports_multi_reference = False
    max_references = 0

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def generate(self, req):
        self.calls.append({"prompt": req.prompt, "width": req.width, "height": req.height, "output_path": req.output_path})
        out = Path(req.output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        # Valid minimal PNG header + bytes
        out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        return str(out)


def test_h3_image_dimension_snapping_and_keyframe_image_generation(tmp_workspace, synthetic_song_wav: Path):
    from mv_studio.providers.image_h3 import _snap_dim

    assert _snap_dim(1024) == 1024
    assert _snap_dim(576) == 576
    assert _snap_dim(720) % 32 == 0
    assert _snap_dim(100) == 256
    assert _snap_dim(5000) == 4096

    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _RecordingKeyframeLLM(omit_patch_first=False)
    fake_img = _FakeImageProvider()
    app.state.image_provider = fake_img

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Step3 Image MV", "mode": "visual_impact"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/generate", json={}).status_code == 200
        assert client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True}).status_code == 200

        # Recommend FL2V 2-frame plan and generate prompts for both frames
        assert client.post(f"/api/projects/{slug}/shots/shot_001/keyframes/recommend", json={}).status_code == 200
        assert client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/prompts/generate-all",
            json={"overwrite": False},
        ).status_code == 200

        # Generate image for kf_1
        gen1 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/generate-image",
            json={"seed": 123},
        )
        assert gen1.status_code == 200
        g1 = gen1.json()
        assert g1["storyboard"]["approved"] is True
        assert g1["keyframe"]["selected_keyframe"].endswith("_123.png")
        assert len(g1["keyframe"]["generated_candidates"]) == 1
        assert g1["resolved_shots"][0]["media_level"] == "L2"
        assert fake_img.calls[-1]["width"] == 1024 and fake_img.calls[-1]["height"] == 576

        # Regenerate second candidate for kf_1
        gen1_v2 = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/shot_001_kf_1/generate-image",
            json={"seed": 456},
        )
        assert gen1_v2.status_code == 200
        assert len(gen1_v2.json()["keyframe"]["generated_candidates"]) == 2
        assert gen1_v2.json()["keyframe"]["selected_keyframe"].endswith("_456.png")

        # Mark kf_2 prompt_confirmed and run batch generate-images (only_confirmed=True)
        shot1 = gen1_v2.json()["storyboard"]["shots"][0]
        shot1["keyframes"][1]["prompt_confirmed"] = True
        # Deliberately put last_frame before first_frame to verify role-ordered preview resolution
        reordered = [shot1["keyframes"][1], shot1["keyframes"][0]]
        assert client.put(
            f"/api/projects/{slug}/shots/shot_001/keyframes",
            json={"keyframe_strategy": shot1["keyframe_strategy"], "keyframes": reordered},
        ).status_code == 200

        batch_img = client.post(
            f"/api/projects/{slug}/shots/shot_001/keyframes/generate-images",
            json={"only_confirmed": True, "overwrite": False},
        )
        assert batch_img.status_code == 200
        b_body = batch_img.json()
        assert b_body["generated_count"] == 1
        assert b_body["storyboard"]["approved"] is True
        preview_urls = b_body["resolved_shots"][0]["preview_keyframe_urls"]
        assert len(preview_urls) == 2
        # preview_urls[0] must be first_frame (kf_1) and [1] must be last_frame (kf_2)
        assert "shot_001_kf_1" in preview_urls[0]
        assert "shot_001_kf_2" in preview_urls[1]
        for media_url in preview_urls:
            assert client.get(media_url).status_code == 200
