"""End-to-end FastAPI tests for projects, audio analysis, variants, diff, eval, and media serving."""

from pathlib import Path
from fastapi.testclient import TestClient

from mv_studio.api.app import create_app
from mv_studio.core.workspace import utc_now_iso
from mv_studio.schemas import Shot, StoryboardDocument


class _FakeApiLLM:
    default_model = "fake-qwen4-api"

    async def complete_json(self, system_prompt, user_prompt, schema, images=None, model=None, **kwargs):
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
