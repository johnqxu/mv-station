"""End-to-end FastAPI tests for projects, audio analysis, variants, diff, eval, and media serving."""

from pathlib import Path
from fastapi.testclient import TestClient

from mv_studio.api.app import create_app
from mv_studio.core.workspace import utc_now_iso
from mv_studio.schemas import Shot, StoryboardDocument


class _FakeApiLLM:
    default_model = "fake-qwen4-api"

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
        if schema.__name__ == "StoryboardChunkOutput":
            return schema.model_validate(
                {
                    "notes": "API 自动分镜测试",
                    "shots": [
                        {
                            "section_id": "sec_1",
                            "start_s": 0.0,
                            "end_s": 12.0,
                            "visual_desc": "全景深蓝钢甲与雷达微距缓慢推进",
                            "shot_size": "wide",
                            "camera_move": "slow_push_in",
                            "keyframes": [{"role": "first_frame", "desc": "冷钢蓝雷达特写"}],
                        },
                        {
                            "section_id": "sec_2",
                            "start_s": 12.0,
                            "end_s": 24.0,
                            "visual_desc": "航拍三舰三角编队破浪加速冲刺",
                            "shot_size": "extreme_wide",
                            "camera_move": "fast_push_in",
                            "keyframes": [{"role": "first_frame", "desc": "编队航拍破浪"}],
                        },
                    ],
                }
            )
        if schema.__name__ == "BriefCoCreateLLMOutput":
            return schema.model_validate(
                {
                    "reply": "建议采用深海冷峻工业视觉。",
                    "brief_patch": {
                        "theme": "深海夜航与钢铁意志",
                        "visual_style": "航拍广角与湿润冷金属特写",
                    },
                    "quick_replies": ["进一步细化色板"],
                }
            )
        if schema.__name__ == "StoryboardCoCreateLLMOutput":
            return schema.model_validate(
                {
                    "reply": "建议只针对 chorus_1 重写并加强航拍冲击力。",
                    "plan_patch": {
                        "director_feedback": "加强副歌俯冲航拍与金属特写",
                        "scope": "sections",
                        "target_section_ids": ["sec_2"],
                        "pacing_note": "高潮加快切镜",
                    },
                    "quick_replies": ["确认方案"],
                }
            )
        return schema.model_validate(
            {
                "summary": "AI 已确认并校正为前奏、主歌、副歌三段。",
                "sections": [
                    {"role": "intro", "start_s": 0.0, "end_s": 7.5, "reason": "前奏铺垫"},
                    {"role": "verse", "start_s": 7.5, "end_s": 15.0, "reason": "主歌进入"},
                    {"role": "chorus", "start_s": 15.0, "end_s": 24.0, "reason": "高潮推进"},
                ],
            }
        )


def test_api_end_to_end(tmp_workspace, synthetic_song_wav: Path):
    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _FakeApiLLM()

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        modes = client.get("/api/modes").json()
        assert len(modes) >= 2

        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "API Test MV", "mode": "visual_impact", "lyrics_text": "[00:01.00]第一句歌词"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        analyze_res = client.post(f"/api/projects/{slug}/analyze")
        assert analyze_res.status_code == 200
        duration = analyze_res.json()["duration_s"]
        orig_labels = [s["label"] for s in analyze_res.json()["sections"]]
        assert duration > 20.0

        # Manual sections update + history + rollback
        sec_update = client.put(
            f"/api/projects/{slug}/sections",
            json={
                "sections": [
                    {"id": "sec_1", "label": "intro", "start_s": 0.0, "end_s": 8.0, "avg_energy": 0.2, "peak_energy": 0.4},
                    {"id": "sec_2", "label": "chorus_1", "start_s": 8.0, "end_s": duration, "avg_energy": 0.8, "peak_energy": 1.0},
                ]
            },
        )
        assert sec_update.status_code == 200
        assert [s["label"] for s in sec_update.json()["sections"]] == ["intro", "chorus_1"]

        hist_res = client.get(f"/api/projects/{slug}/sections/history")
        assert hist_res.status_code == 200
        assert len(hist_res.json()["snapshots"]) == 2
        assert hist_res.json()["active_version_id"] == "v2"

        rb_res = client.post(f"/api/projects/{slug}/sections/rollback", json={})
        assert rb_res.status_code == 200
        assert [s["label"] for s in rb_res.json()["music"]["sections"]] == orig_labels
        assert rb_res.json()["section_history"]["active_version_id"] == "v1"

        # Qwen4 semantic refine + snapshot + rollback
        refine_res = client.post(f"/api/projects/{slug}/sections/refine", json={})
        assert refine_res.status_code == 200
        refine_body = refine_res.json()
        assert refine_body["model"] == "fake-qwen4-api"
        assert [s["label"] for s in refine_body["music"]["sections"]] == ["intro", "verse_1", "chorus_1"]
        assert refine_body["section_history"]["snapshots"][-1]["source"] == "llm_refine"
        active_v = refine_body["section_history"]["active_version_id"]
        assert active_v == "v3"

        rb2_res = client.post(f"/api/projects/{slug}/sections/rollback", json={"version_id": "v1"})
        assert rb2_res.status_code == 200
        assert [s["label"] for s in rb2_res.json()["music"]["sections"]] == orig_labels

        # Brief co-creation GET / POST / DELETE
        cc_empty = client.get(f"/api/projects/{slug}/brief/cocreate")
        assert cc_empty.status_code == 200
        assert cc_empty.json()["messages"] == []

        cc_post = client.post(
            f"/api/projects/{slug}/brief/cocreate",
            json={"message": "请结合歌名给一版奇观方向提案"},
        )
        assert cc_post.status_code == 200
        cc_body = cc_post.json()
        assert cc_body["draft_brief"]["theme"] == "深海夜航与钢铁意志"
        assert "theme" in cc_body["updated_fields"]
        assert len(client.get(f"/api/projects/{slug}/brief/cocreate").json()["messages"]) == 2

        cc_del = client.delete(f"/api/projects/{slug}/brief/cocreate")
        assert cc_del.status_code == 200
        assert cc_del.json()["messages"] == []

        # Storyboard LLM generation via injected get_llm_provider
        gen_res = client.post(f"/api/projects/{slug}/storyboard/generate", json={})
        assert gen_res.status_code == 200
        gen_body = gen_res.json()
        assert gen_body["active_variant"] == "qwen4_v1"
        assert len(gen_body["resolved_shots"]) == 2
        assert gen_body["resolved_shots"][0]["start_s"] == 0.0
        assert abs(gen_body["resolved_shots"][-1]["end_s"] - duration) < 0.01

        # Upload two variants (frontier_v1 & qwen4_v1)
        doc_a = StoryboardDocument(
            variant_id="frontier_v1",
            source_model="codex",
            mode="visual_impact",
            created_at=utc_now_iso(),
            shots=[
                Shot(id="shot_001", index=1, section_id="sec_1", start_s=0.0, end_s=4.0, visual_desc="广角金属光影脉冲"),
                Shot(id="shot_002", index=2, section_id="sec_2", start_s=4.0, end_s=8.0, visual_desc="近景晶体折射"),
            ],
        )
        doc_b = StoryboardDocument(
            variant_id="qwen4_v1",
            source_model="qwen4",
            mode="visual_impact",
            created_at=utc_now_iso(),
            shots=[
                Shot(id="shot_001", index=1, section_id="sec_1", start_s=0.0, end_s=8.0, visual_desc="远景光束扫描"),
            ],
        )

        r1 = client.put(f"/api/projects/{slug}/variants/frontier_v1?activate=true", json=doc_a.model_dump())
        assert r1.status_code == 200
        assert r1.json()["active_variant"] == "frontier_v1"

        r2 = client.put(f"/api/projects/{slug}/variants/qwen4_v1?activate=false", json=doc_b.model_dump())
        assert r2.status_code == 200

        diff_res = client.get(f"/api/projects/{slug}/diff?a=frontier_v1&b=qwen4_v1")
        assert diff_res.status_code == 200
        assert diff_res.json()["metrics_a"]["shot_count"] == 2
        assert diff_res.json()["metrics_b"]["shot_count"] == 1

        eval_res = client.post(
            f"/api/projects/{slug}/eval",
            json={"variant_a": "frontier_v1", "variant_b": "qwen4_v1", "critique": "测试评语"},
        )
        assert eval_res.status_code == 200
        assert len(client.get(f"/api/projects/{slug}/eval").json()) == 1

        # Serve audio file safely
        media_res = client.get(f"/api/projects/{slug}/media/audio/song.wav")
        assert media_res.status_code == 200

        # Traversal protection
        bad_media = client.get(f"/api/projects/{slug}/media/../../project.json")
        assert bad_media.status_code in (403, 404)

        # Hide (archive) and restore project
        arch_res = client.patch(f"/api/projects/{slug}", json={"archived": True})
        assert arch_res.status_code == 200
        assert arch_res.json()["project"]["archived"] is True
        assert all(p["slug"] != slug for p in client.get("/api/projects").json())
        all_items = client.get("/api/projects?include_archived=true").json()
        assert any(p["slug"] == slug and p["archived"] is True for p in all_items)

        restore_res = client.patch(f"/api/projects/{slug}", json={"archived": False})
        assert restore_res.status_code == 200
        assert any(p["slug"] == slug for p in client.get("/api/projects").json())

        # Permanent delete
        del_res = client.delete(f"/api/projects/{slug}")
        assert del_res.status_code == 200
        assert client.get(f"/api/projects/{slug}").status_code == 404


def test_section_history_deletion(tmp_workspace, synthetic_song_wav: Path):
    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _FakeApiLLM()

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "History Delete MV", "mode": "visual_impact", "lyrics_text": "[00:01.00]第一句歌词"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        analyze_res = client.post(f"/api/projects/{slug}/analyze")
        assert analyze_res.status_code == 200
        duration = analyze_res.json()["duration_s"]
        orig_labels = [s["label"] for s in analyze_res.json()["sections"]]

        # v2: manual_edit
        sec_update = client.put(
            f"/api/projects/{slug}/sections",
            json={
                "sections": [
                    {"id": "sec_1", "label": "intro", "start_s": 0.0, "end_s": 8.0, "avg_energy": 0.2, "peak_energy": 0.4},
                    {"id": "sec_2", "label": "chorus_1", "start_s": 8.0, "end_s": duration, "avg_energy": 0.8, "peak_energy": 1.0},
                ]
            },
        )
        assert sec_update.status_code == 200

        # v3: llm_refine (active)
        refine_res = client.post(f"/api/projects/{slug}/sections/refine", json={})
        assert refine_res.status_code == 200
        refined_labels = [s["label"] for s in refine_res.json()["music"]["sections"]]
        assert refined_labels == ["intro", "verse_1", "chorus_1"]
        hist = refine_res.json()["section_history"]
        assert [(s["version_id"], s["source"]) for s in hist["snapshots"]] == [
            ("v1", "auto_analyze"),
            ("v2", "manual_edit"),
            ("v3", "llm_refine"),
        ]
        assert hist["active_version_id"] == "v3"

        # 1. Delete non-active manual_edit (v2): active stays v3 & sections unchanged
        del_v2 = client.delete(f"/api/projects/{slug}/sections/history/v2")
        assert del_v2.status_code == 200
        assert [s["version_id"] for s in del_v2.json()["section_history"]["snapshots"]] == ["v1", "v3"]
        assert del_v2.json()["section_history"]["active_version_id"] == "v3"
        assert [s["label"] for s in del_v2.json()["music"]["sections"]] == refined_labels

        # 2. Delete active llm_refine (v3): falls back to neighbor v1 and syncs music.sections
        del_v3 = client.delete(f"/api/projects/{slug}/sections/history/v3")
        assert del_v3.status_code == 200
        assert [s["version_id"] for s in del_v3.json()["section_history"]["snapshots"]] == ["v1"]
        assert del_v3.json()["section_history"]["active_version_id"] == "v1"
        assert [s["label"] for s in del_v3.json()["music"]["sections"]] == orig_labels

        # 3. Missing version returns 404
        assert client.delete(f"/api/projects/{slug}/sections/history/v999").status_code == 404

        # 4. Recreate multiple snapshots then prune keeping active only
        assert client.put(
            f"/api/projects/{slug}/sections",
            json={
                "sections": [
                    {"id": "sec_1", "label": "verse_1", "start_s": 0.0, "end_s": 10.0, "avg_energy": 0.3, "peak_energy": 0.5},
                    {"id": "sec_2", "label": "chorus_1", "start_s": 10.0, "end_s": duration, "avg_energy": 0.8, "peak_energy": 1.0},
                ]
            },
        ).status_code == 200
        assert client.put(
            f"/api/projects/{slug}/sections",
            json={
                "sections": [
                    {"id": "sec_1", "label": "intro", "start_s": 0.0, "end_s": 6.0, "avg_energy": 0.2, "peak_energy": 0.4},
                    {"id": "sec_2", "label": "verse_1", "start_s": 6.0, "end_s": duration, "avg_energy": 0.6, "peak_energy": 0.9},
                ]
            },
        ).status_code == 200

        prune_keep = client.delete(f"/api/projects/{slug}/sections/history?keep_active=true")
        assert prune_keep.status_code == 200
        kept = prune_keep.json()["section_history"]
        assert [s["version_id"] for s in kept["snapshots"]] == ["v3"]
        assert kept["active_version_id"] == "v3"

        # 5. Delete the last remaining snapshot: clears history while keeping music.sections usable
        del_last = client.delete(f"/api/projects/{slug}/sections/history/v3")
        assert del_last.status_code == 200
        assert del_last.json()["section_history"]["snapshots"] == []
        assert del_last.json()["section_history"]["active_version_id"] is None
        detail_after_last = client.get(f"/api/projects/{slug}")
        assert detail_after_last.status_code == 200
        assert [s["label"] for s in detail_after_last.json()["music"]["sections"]] == ["intro", "verse_1"]

        # 6. Recreate edit after empty history (auto-preserves v1) then clear all with keep_active=false
        assert client.put(
            f"/api/projects/{slug}/sections",
            json={
                "sections": [
                    {"id": "sec_1", "label": "chorus_1", "start_s": 0.0, "end_s": duration, "avg_energy": 0.7, "peak_energy": 1.0},
                ]
            },
        ).status_code == 200
        hist_rebuilt = client.get(f"/api/projects/{slug}/sections/history").json()
        assert len(hist_rebuilt["snapshots"]) == 2

        clear_all = client.delete(f"/api/projects/{slug}/sections/history?keep_active=false")
        assert clear_all.status_code == 200
        assert clear_all.json()["section_history"]["snapshots"] == []
        assert clear_all.json()["section_history"]["active_version_id"] is None
        detail_after_clear = client.get(f"/api/projects/{slug}")
        assert detail_after_clear.status_code == 200
        assert [s["label"] for s in detail_after_clear.json()["music"]["sections"]] == ["chorus_1"]


def test_storyboard_approve_workflow(tmp_workspace, synthetic_song_wav: Path):
    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _FakeApiLLM()

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "Approve MV", "mode": "visual_impact", "lyrics_text": "[00:01.00]第一句歌词"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        gen_res = client.post(f"/api/projects/{slug}/storyboard/generate", json={})
        assert gen_res.status_code == 200
        gen_doc = gen_res.json()["storyboard"]
        assert gen_doc["approved"] is False
        assert gen_doc["approved_at"] is None

        # Approve active storyboard
        approve_res = client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True})
        assert approve_res.status_code == 200
        approved_doc = approve_res.json()["storyboard"]
        assert approved_doc["approved"] is True
        assert approved_doc["approved_at"]

        # Verify persisted via GET
        get_res = client.get(f"/api/projects/{slug}/storyboard")
        assert get_res.status_code == 200
        assert get_res.json()["storyboard"]["approved"] is True
        assert get_res.json()["storyboard"]["approved_at"] == approved_doc["approved_at"]

        # Modifying shots automatically clears previous approval
        edited_shots = approve_res.json()["storyboard"]["shots"]
        edited_shots[0]["visual_desc"] = "修改后的开场画面"
        put_res = client.put(f"/api/projects/{slug}/storyboard", json={"shots": edited_shots})
        assert put_res.status_code == 200
        assert put_res.json()["storyboard"]["approved"] is False
        assert put_res.json()["storyboard"]["approved_at"] is None

        # Re-approve then revoke approval
        assert client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": True}).status_code == 200
        revoke_res = client.post(f"/api/projects/{slug}/storyboard/approve", json={"approved": False})
        assert revoke_res.status_code == 200
        assert revoke_res.json()["storyboard"]["approved"] is False
        assert revoke_res.json()["storyboard"]["approved_at"] is None


def test_storyboard_cocreate_and_targeted_regen_api(tmp_workspace, synthetic_song_wav: Path):
    settings, _ws = tmp_workspace
    app = create_app(settings)
    app.state.llm_provider = _FakeApiLLM()

    with TestClient(app) as client:
        with synthetic_song_wav.open("rb") as f:
            create_res = client.post(
                "/api/projects",
                data={"title": "CoCreate API MV", "mode": "visual_impact", "lyrics_text": "[00:01.00]第一句歌词"},
                files={"audio": ("song.wav", f, "audio/wav")},
            )
        assert create_res.status_code == 200
        slug = create_res.json()["project"]["slug"]

        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        init_gen = client.post(f"/api/projects/{slug}/storyboard/generate", json={})
        assert init_gen.status_code == 200

        init_sess = client.get(f"/api/projects/{slug}/storyboard/cocreate")
        assert init_sess.status_code == 200
        assert init_sess.json()["messages"] == []

        turn_res = client.post(
            f"/api/projects/{slug}/storyboard/cocreate",
            json={"message": "我觉得副歌不够燃，想和千问商量一下怎么重跑"},
        )
        assert turn_res.status_code == 200
        body = turn_res.json()
        assert body["draft_scope"] == "sections"
        assert "sec_2" in body["draft_target_section_ids"]
        assert "加强副歌俯冲航拍" in body["draft_director_feedback"]

        # Trigger partial-section regenerate through API
        regen_res = client.post(
            f"/api/projects/{slug}/storyboard/generate",
            json={
                "activate": True,
                "snap_beats": True,
                "director_feedback": body["draft_director_feedback"],
                "target_section_ids": ["sec_2"],
                "reference_current_storyboard": True,
            },
        )
        assert regen_res.status_code == 200
        assert len(regen_res.json()["storyboard"]["shots"]) >= 2

        clear_res = client.delete(f"/api/projects/{slug}/storyboard/cocreate")
        assert clear_res.status_code == 200
        assert clear_res.json()["messages"] == []
        assert clear_res.json()["draft_scope"] == "all"
