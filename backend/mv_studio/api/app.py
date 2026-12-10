"""FastAPI application factory, auth enforcement, WebSocket hot reload hub, and static SPA fallback."""

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from mv_studio.api.routes import assets, auth, autopilot, exports, gallery, keyframes, projects, storyboard, system, videos
from mv_studio.config import Settings, get_settings
from mv_studio.core.auth import LoginRateLimiter, extract_authenticated_user
from mv_studio.core.watcher import ProjectWatcherHub
from mv_studio.core.workspace import WorkspaceManager
from mv_studio.providers.autopilot import AutopilotJobManager
from mv_studio.providers.ref_gallery import LocalGalleryProvider
from mv_studio.providers.video_exporter import ExportJobManager
from mv_studio.providers.video_generator import VideoJobManager
from mv_studio.providers.video_h3 import H3VideoProvider

PUBLIC_API_PATHS = frozenset({
    "/api/health",
    "/api/auth/me",
    "/api/auth/login",
    "/api/auth/logout",
})


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    workspace = WorkspaceManager(cfg)
    workspace.ensure_initialized()
    watcher_hub = ProjectWatcherHub(workspace.projects_dir)
    video_jobs = VideoJobManager(workspace, H3VideoProvider(base_url=cfg.h3_video_url))
    autopilot_jobs = AutopilotJobManager(workspace)
    export_jobs = ExportJobManager(workspace)
    gallery_provider = LocalGalleryProvider(cfg.resolved_ref_gallery_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await watcher_hub.start()
        try:
            yield
        finally:
            await export_jobs.shutdown()
            await autopilot_jobs.shutdown()
            await video_jobs.shutdown()
            await gallery_provider.close()
            await watcher_hub.stop()

    app = FastAPI(
        title="MV 导演台 API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.workspace = workspace
    app.state.watcher_hub = watcher_hub
    app.state.video_jobs = video_jobs
    app.state.autopilot_jobs = autopilot_jobs
    app.state.export_jobs = export_jobs
    app.state.gallery_provider = gallery_provider
    app.state.login_limiter = LoginRateLimiter()

    @app.middleware("http")
    async def enforce_api_auth(request: Request, call_next):
        if cfg.auth_enabled and request.method != "OPTIONS":
            path = request.url.path
            if path.startswith("/api/") and path not in PUBLIC_API_PATHS:
                user = extract_authenticated_user(request.cookies, cfg)
                if user is None:
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "未登录或登录已过期，请先认证。"},
                    )
        response = await call_next(request)
        if request.url.path in ("/", "/index.html"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response

    allow_origins = cfg.cors_origins_list if cfg.auth_enabled else ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(system.router)
    app.include_router(projects.router)
    app.include_router(assets.router)
    app.include_router(storyboard.router)
    app.include_router(keyframes.router)
    app.include_router(videos.router)
    app.include_router(exports.router)
    app.include_router(gallery.router)
    app.include_router(autopilot.router)

    @app.websocket("/ws/projects/{slug}")
    async def project_ws(websocket: WebSocket, slug: str):
        if cfg.auth_enabled:
            user = extract_authenticated_user(websocket.cookies, cfg)
            if user is None:
                await websocket.close(code=4401)
                return
        await watcher_hub.register(slug, websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            watcher_hub.unregister(slug, websocket)

    dist_dir = cfg.frontend_dist_dir
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="frontend")

    return app


app = create_app()
