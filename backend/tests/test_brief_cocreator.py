"""Tests for Qwen4 interactive brief co-creation service and persistence."""

import asyncio
from typing import Any

from mv_studio.providers.brief_cocreator import cocreate_brief_turn
from mv_studio.schemas import (
    BriefCoCreateLLMOutput,
    BriefConfig,
    EnergyPoint,
    LyricLine,
    MusicSection,
    MusicStructure,
)


class FakeCoCreateLLM:
    def __init__(self, responses: list[dict[str, Any]], default_model: str = "fake-qwen4") -> None:
        self.responses = list(responses)
        self.default_model = default_model
        self.calls: list[dict[str, Any]] = []

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema,
        images=None,
        model=None,
        **kwargs,
    ):
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "kwargs": kwargs,
            }
        )
        raw = self.responses.pop(0)
        return schema.model_validate(raw)


def test_brief_cocreator_multi_turn_partial_merge_history_and_clear(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="深海航迹",
        slug="deep-voyage",
        mode="story_character",
        brief=BriefConfig(
            theme="已有初始主题",
            visual_style="",
            color_palette="",
            protagonist="原本主角设定",
            pacing_preference="balanced",
            aspect_ratio="16:9",
            custom_notes="保留现有底线要求",
        ),
    )
    music = MusicStructure(
        audio_path="audio/song.wav",
        duration_s=90.0,
        bpm=122.0,
        energy_curve=[EnergyPoint(t=0.0, rms=0.3), EnergyPoint(t=45.0, rms=0.8)],
        lyrics=[LyricLine(start_s=12.0, end_s=18.0, text="浪花拍打甲板")],
        sections=[
            MusicSection(id="sec_1", label="intro", start_s=0.0, end_s=12.0, avg_energy=0.3, peak_energy=0.4),
            MusicSection(id="sec_2", label="chorus_1", start_s=12.0, end_s=90.0, avg_energy=0.8, peak_energy=0.95),
        ],
    )
    ws.save_music_structure("deep-voyage", music)

    fake_llm = FakeCoCreateLLM(
        [
            {
                "reply": "提供 2 套方向，已把方案 1 的风格和色板预填进右侧。",
                "brief_patch": {
                    "visual_style": "35mm 胶片冷峻纪录片风，暴雨海面手持跟拍",
                    "color_palette": "深海钢青 + 破晓橘金逆光",
                    "pacing_preference": "踩点快剪",
                    "aspect_ratio": "竖屏",
                    "custom_notes": "",
                },
                "quick_replies": ["把主角改成年轻舰长", "保留横屏 16:9", ""],
            },
            {
                "reply": "已根据你的选择细化主角并切回横屏。",
                "brief_patch": {
                    "protagonist": "28岁海军舰长，深蓝防水作战服，雨水顺帽檐滴落",
                    "aspect_ratio": "16:9",
                },
                "quick_replies": ["强化副歌转场建议"],
            },
        ]
    )

    # Turn 1
    session1, msg1, draft1, used_model = asyncio.run(
        cocreate_brief_turn(ws, fake_llm, "deep-voyage", "帮我出几个风格方向")
    )
    assert used_model == "fake-qwen4"
    assert len(session1.messages) == 2
    assert draft1.theme == "已有初始主题"  # untouched field preserved
    assert draft1.custom_notes == "保留现有底线要求"  # blank patch must not overwrite existing
    assert draft1.visual_style.startswith("35mm 胶片")
    assert draft1.pacing_preference == "beat_driven"  # Chinese alias normalized
    assert draft1.aspect_ratio == "9:16"
    assert sorted(msg1.updated_fields) == ["aspect_ratio", "color_palette", "pacing_preference", "visual_style"]
    assert msg1.quick_replies == ["把主角改成年轻舰长", "保留横屏 16:9"]
    # brief.yaml on disk must NOT be overwritten until user adopts it
    assert ws.load_brief("deep-voyage").visual_style == ""

    # Turn 2 checks multi-turn history propagation & incremental update
    session2, msg2, draft2, _ = asyncio.run(
        cocreate_brief_turn(ws, fake_llm, "deep-voyage", "主角换年轻舰长，画面改回横屏")
    )
    assert len(session2.messages) == 4
    turn2_history = fake_llm.calls[1]["kwargs"].get("history")
    assert len(turn2_history) == 2
    assert turn2_history[0]["role"] == "user"
    assert turn2_history[1]["role"] == "assistant"
    assert "年轻海军舰长" in draft2.protagonist or "28岁海军舰长" in draft2.protagonist
    assert draft2.aspect_ratio == "16:9"
    assert draft2.visual_style.startswith("35mm 胶片")  # carried forward from draft1
    assert msg2.updated_fields == ["protagonist", "aspect_ratio"]

    # Persistence check & clear check
    reloaded = ws.load_brief_cocreate("deep-voyage")
    assert len(reloaded.messages) == 4
    assert reloaded.draft_brief is not None and reloaded.draft_brief.aspect_ratio == "16:9"

    cleared = ws.clear_brief_cocreate("deep-voyage")
    assert cleared.messages == []
    assert cleared.draft_brief is None
    assert ws.load_brief_cocreate("deep-voyage").messages == []


def test_brief_patch_alias_keys_chinese_labels_and_list_coercion():
    from mv_studio.schemas import BriefCoCreateLLMOutput, BriefPatch

    out = BriefCoCreateLLMOutput.model_validate(
        {
            "reply": "已使用中文键和别名键输出简报。",
            "brief": {
                "主题": "远海巡航破浪前进",
                "视觉风格": "广角无人机贴海飞行 + 胶片颗粒",
                "色板基调": "深海钢青 + 晨曦金光",
                "补充要求": ["1. 前奏用雷达特写", "2. 副歌硬切舰炮齐射"],
            },
            "quick_replies": ["继续细化主角"],
        }
    )
    assert out.brief_patch.theme == "远海巡航破浪前进"
    assert out.brief_patch.visual_style == "广角无人机贴海飞行 + 胶片颗粒"
    assert out.brief_patch.color_palette == "深海钢青 + 晨曦金光"
    assert out.brief_patch.custom_notes == "1. 前奏用雷达特写\n2. 副歌硬切舰炮齐射"

    # Also test top-level flat brief keys directly under root
    flat = BriefCoCreateLLMOutput.model_validate(
        {
            "reply": "直接平铺了字段。",
            "theme": "人民海军劈波斩浪",
            "剪辑节奏偏好": "踩点快剪",
        }
    )
    assert flat.brief_patch.theme == "人民海军劈波斩浪"
    assert flat.brief_patch.pacing_preference == "beat_driven"
    assert isinstance(BriefPatch(), BriefPatch)


def test_brief_cocreator_auto_extracts_patch_when_llm_forgets_to_fill_patch(tmp_workspace):
    _settings, ws = tmp_workspace
    ws.create_project(
        title="人民海军向前进",
        slug="navy-march",
        mode="visual_impact",
        brief=BriefConfig(theme="海军铁流", aspect_ratio="16:9", pacing_preference="beat_driven"),
    )

    class _ForgetfulThenRescueLLM:
        default_model = "fake-rescue-qwen4"
        calls = 0

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            self.calls += 1
            if schema.__name__ == "BriefCoCreateLLMOutput":
                # Simulates Qwen4 describing detailed updates in prose reply while leaving brief_patch empty!
                return schema.model_validate(
                    {
                        "reply": "已为你把色板调整为：深海冷钢蓝主调配日出金橙逆光，并补充副歌切舰载机起飞与导弹驱逐舰齐射特写。",
                        "brief_patch": {},
                        "quick_replies": ["再细化前奏氛围"],
                    }
                )
            # Second call is fallback _extract_patch_from_reply using schema=BriefPatch
            assert kwargs.get("enable_thinking") is False
            return schema.model_validate(
                {
                    "color_palette": "深海冷钢蓝主调配日出金橙逆光轮廓",
                    "custom_notes": "副歌切入舰载机起飞与导弹驱逐舰齐射特写。",
                }
            )

    llm = _ForgetfulThenRescueLLM()
    session, msg, merged, _model = asyncio.run(
        cocreate_brief_turn(ws, llm, "navy-march", "把色板改成冷钢蓝配日出金橙，副歌加上舰载机和驱逐舰齐射")
    )
    assert llm.calls == 2
    assert sorted(msg.updated_fields) == ["color_palette", "custom_notes"]
    assert merged.color_palette == "深海冷钢蓝主调配日出金橙逆光轮廓"
    assert "舰载机起飞" in merged.custom_notes
    assert merged.theme == "海军铁流"
    assert session.draft_brief is not None and session.draft_brief.color_palette == merged.color_palette


def test_no_protagonist_mode_skips_protagonist_field_and_defaults_for_visual_impact(tmp_workspace):
    import yaml

    _settings, ws = tmp_workspace
    # Legacy visual_impact project without explicit no_protagonist in brief.yaml should infer True
    ws.create_project(title="Legacy Visual", slug="legacy-visual", mode="visual_impact")
    brief_path = ws.project_dir("legacy-visual") / "brief.yaml"
    legacy_yaml = yaml.safe_load(brief_path.read_text(encoding="utf-8"))
    legacy_yaml.pop("no_protagonist", None)
    brief_path.write_text(yaml.safe_dump(legacy_yaml, allow_unicode=True), encoding="utf-8")

    loaded = ws.load_brief("legacy-visual")
    assert loaded.no_protagonist is True

    # Explicit story_character defaults to no_protagonist=False
    ws.create_project(title="Story Default", slug="story-default", mode="story_character")
    assert ws.load_brief("story-default").no_protagonist is False

    # During co-creation in no_protagonist mode, prompt hides protagonist and patch ignores protagonist updates
    captured_prompts: list[str] = []

    class _ProtagonistIgnoringLLM:
        default_model = "fake-no-protag"

        async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
            captured_prompts.append(user_prompt)
            return schema.model_validate(
                {
                    "reply": "已围绕海军三舰编队设计奇观方案。",
                    "brief_patch": {
                        "theme": "三舰远洋编队劈波斩浪",
                        "protagonist": "不应写入的固定主角外貌",
                    },
                    "quick_replies": ["进一步细化航拍调度"],
                }
            )

    llm = _ProtagonistIgnoringLLM()
    _sess, msg, merged, _m = asyncio.run(
        cocreate_brief_turn(ws, llm, "legacy-visual", "请按无主角奇观模式给我出主题")
    )
    assert "无主角模式" in captured_prompts[0]
    assert merged.no_protagonist is True
    assert merged.protagonist == ""
    assert merged.theme == "三舰远洋编队劈波斩浪"
    assert msg.updated_fields == ["theme"]
