"""Song and lyrics replacement with archived song-dependent production state."""

from pathlib import Path

from fastapi.testclient import TestClient

from mv_studio.api.app import create_app
from mv_studio.schemas import Shot, StageLockInfo, StoryboardDocument


def _create_project(client: TestClient, song_path: Path, title: str) -> str:
    with song_path.open("rb") as handle:
        response = client.post(
            "/api/projects",
            data={"title": title, "mode": "visual_impact", "lyrics_text": "[00:01.00]旧歌词"},
            files={"audio": ("old_song.wav", handle, "audio/wav")},
        )
    assert response.status_code == 200
    return response.json()["project"]["slug"]


def test_replace_song_and_lyrics_archives_old_production(tmp_workspace, synthetic_song_wav: Path):
    settings, ws = tmp_workspace
    app = create_app(settings)

    with TestClient(app) as client:
        slug = _create_project(client, synthetic_song_wav, "Replace Song MV")
        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200

        doc = StoryboardDocument(
            variant_id="manual_v1",
            source_model="test",
            mode="visual_impact",
            shots=[Shot(id="shot_001", index=1, section_id="sec_1", start_s=0.0, end_s=4.0)],
        )
        ws.save_variant(slug, doc, activate=True)
        cfg = ws.get_project(slug)
        for step in (cfg.stage_locks.step1, cfg.stage_locks.step2, cfg.stage_locks.step3, cfg.stage_locks.step4):
            step.locked = True
            step.locked_at = "2026-01-01T00:00:00+00:00"
            step.locked_by = "director"
        ws.save_project_config(cfg)
        brief = ws.load_brief(slug)
        brief.theme = "保留导演简报"
        ws.save_brief(slug, brief)

        pdir = ws.project_dir(slug)
        (pdir / "keyframes" / "shot_001").mkdir(parents=True)
        (pdir / "keyframes" / "shot_001" / "old.png").write_bytes(b"old-keyframe")
        (pdir / "videos" / "old.mp4").write_bytes(b"old-video")
        (pdir / "exports" / "old-final.mp4").write_bytes(b"old-export")
        old_audio = (pdir / cfg.audio_file).read_bytes()
        assert old_audio

        response = client.post(
            f"/api/projects/{slug}/replace-media",
            data={"keep_lyrics": "true"},
            files={
                "audio": ("new_song.wav", synthetic_song_wav.read_bytes(), "audio/wav"),
                "lyrics_file": ("new_lyrics.lrc", "[00:02.00]新歌曲歌词".encode("utf-8"), "text/plain"),
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["project"]["audio_file"] == "audio/new_song.wav"
        assert body["project"]["lyrics_file"] == "audio/new_lyrics.lrc"
        assert body["project"]["active_variant"] is None
        assert body["requires_analysis"] is True
        assert all(not body["project"]["stage_locks"][f"step{i}"]["locked"] for i in range(1, 5))

        archive = pdir / body["archive"]
        assert (archive / "audio" / "old_song.wav").read_bytes() == old_audio
        assert (archive / "analysis" / "music_structure.json").is_file()
        assert (archive / "script" / "active.json").is_file()
        assert (archive / "keyframes" / "shot_001" / "old.png").read_bytes() == b"old-keyframe"
        assert (archive / "videos" / "old.mp4").read_bytes() == b"old-video"
        assert (archive / "exports" / "old-final.mp4").read_bytes() == b"old-export"
        assert (archive / "replacement.json").is_file()

        assert ws.load_music_structure(slug) is None
        assert ws.load_active_storyboard(slug) is None
        assert ws.list_variants(slug) == []
        assert ws.load_brief(slug).theme == "保留导演简报"
        assert ws.load_lyrics_text(slug) == "[00:02.00]新歌曲歌词"
        assert client.get(f"/api/projects/{slug}/media/audio/old_song.wav").status_code == 404
        assert client.get(f"/api/projects/{slug}/media/audio/new_song.wav").status_code == 200

        analyzed = client.post(f"/api/projects/{slug}/analyze")
        assert analyzed.status_code == 200
        assert [line["text"] for line in analyzed.json()["lyrics"]] == ["新歌曲歌词"]


def test_replace_or_clear_lyrics_preserves_current_song(tmp_workspace, synthetic_song_wav: Path):
    settings, ws = tmp_workspace
    app = create_app(settings)

    with TestClient(app) as client:
        slug = _create_project(client, synthetic_song_wav, "Replace Lyrics MV")
        assert client.post(f"/api/projects/{slug}/analyze").status_code == 200
        cfg = ws.get_project(slug)
        original_audio_rel = cfg.audio_file
        original_audio = (ws.project_dir(slug) / original_audio_rel).read_bytes()

        replaced = client.post(
            f"/api/projects/{slug}/replace-media",
            data={"lyrics_text": "[00:03.00]只替换歌词"},
        )
        assert replaced.status_code == 200, replaced.text
        assert replaced.json()["project"]["audio_file"] == original_audio_rel
        assert (ws.project_dir(slug) / original_audio_rel).read_bytes() == original_audio
        assert ws.load_lyrics_text(slug) == "[00:03.00]只替换歌词"
        first_archive = ws.project_dir(slug) / replaced.json()["archive"]
        assert (first_archive / original_audio_rel).read_bytes() == original_audio

        analyzed = client.post(f"/api/projects/{slug}/analyze")
        assert analyzed.status_code == 200
        assert [line["text"] for line in analyzed.json()["lyrics"]] == ["只替换歌词"]

        cleared = client.post(
            f"/api/projects/{slug}/replace-media",
            data={"clear_lyrics": "true", "lyrics_text": ""},
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["project"]["lyrics_file"] is None
        assert cleared.json()["project"]["audio_file"] == original_audio_rel
        assert (ws.project_dir(slug) / original_audio_rel).read_bytes() == original_audio
        assert ws.load_lyrics_text(slug) is None

        assert client.post(f"/api/projects/{slug}/replace-media", data={"keep_lyrics": "true"}).status_code == 400
        empty_audio = client.post(
            f"/api/projects/{slug}/replace-media",
            data={"lyrics_text": "仍然保留原歌曲"},
            files={"audio": ("empty.wav", b"", "audio/wav")},
        )
        assert empty_audio.status_code == 400
        assert (ws.project_dir(slug) / original_audio_rel).read_bytes() == original_audio
