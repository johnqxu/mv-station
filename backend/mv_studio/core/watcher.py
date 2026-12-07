"""File watcher broadcasting File-First workspace updates over WebSocket."""

import asyncio
from collections import defaultdict
from pathlib import Path
from typing import Any

from fastapi import WebSocket
from watchfiles import awatch


class ProjectWatcherHub:
    """Manages WebSocket clients and broadcasts watchfiles updates per project slug."""

    def __init__(self, projects_dir: Path) -> None:
        self.projects_dir = projects_dir
        self._clients: dict[str, set[WebSocket]] = defaultdict(set)
        self._stop_event: asyncio.Event | None = None
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._watch_loop())

    async def stop(self) -> None:
        if self._stop_event:
            self._stop_event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def register(self, slug: str, ws: WebSocket) -> None:
        await ws.accept()
        self._clients[slug].add(ws)

    def unregister(self, slug: str, ws: WebSocket) -> None:
        self._clients[slug].discard(ws)

    async def broadcast(self, slug: str, payload: dict[str, Any]) -> None:
        clients = list(self._clients.get(slug, ()))
        if not clients:
            return
        dead: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients[slug].discard(ws)

    async def _watch_loop(self) -> None:
        root_resolved = self.projects_dir.resolve()
        async for changes in awatch(
            self.projects_dir,
            debounce=250,
            stop_event=self._stop_event,
        ):
            grouped: dict[str, list[str]] = defaultdict(list)
            for _change_type, raw_path in changes:
                p = Path(raw_path).resolve()
                if p.name.startswith("."):
                    continue
                try:
                    rel = p.relative_to(root_resolved)
                except ValueError:
                    continue
                if len(rel.parts) >= 2:
                    slug = rel.parts[0]
                    grouped[slug].append(str(Path(*rel.parts[1:])))
            for slug, paths in grouped.items():
                await self.broadcast(
                    slug,
                    {
                        "type": "project_changed",
                        "slug": slug,
                        "paths": sorted(set(paths)),
                    },
                )
