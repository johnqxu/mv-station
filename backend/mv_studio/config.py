"""Application configuration resolved from environment variables and defaults."""

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for MV 导演台 server and CLI."""

    model_config = SettingsConfigDict(
        env_prefix="MV_STUDIO_",
        env_file=".env",
        extra="ignore",
    )

    repo_root: Path = Field(default_factory=_default_repo_root)
    workspace_dir: Path | None = None

    llm_base_url: str = "http://127.0.0.1:8003/v1"
    llm_model: str = "Qwen4-35B-A3B-Uncensored-oQ4e-mtp"
    llm_api_key: str = "local"

    h3_image_url: str = "http://127.0.0.1:8004"
    h3_image_cli: str = ""
    h3_video_url: str = "http://127.0.0.1:11234"
    ref_gallery_dir: str = ""

    host: str = "127.0.0.1"
    port: int = 8765

    auth_enabled: bool = False
    auth_username: str = "admin"
    auth_password_hash: str = ""
    session_secret: str = ""
    session_ttl_hours: int = 72
    cookie_secure: bool | None = None
    allowed_origins: str = "http://127.0.0.1:5173,http://127.0.0.1:8765"

    @property
    def cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.allowed_origins.split(",") if item.strip()]

    @property
    def resolved_workspace_dir(self) -> Path:
        if self.workspace_dir is not None:
            return Path(self.workspace_dir).expanduser().resolve()
        return self.repo_root.resolve().parent

    @property
    def templates_dir(self) -> Path:
        return self.repo_root / "templates"

    @property
    def frontend_dist_dir(self) -> Path:
        return self.repo_root / "frontend" / "dist"

    @property
    def resolved_h3_image_cli(self) -> Path | None:
        if self.h3_image_cli.strip():
            cand = Path(self.h3_image_cli).expanduser()
            return cand if cand.is_file() else None
        default_cli = Path.home() / "Works" / "maintain" / "h3-image" / "generate.sh"
        return default_cli if default_cli.is_file() else None

    @property
    def resolved_ref_gallery_dir(self) -> Path | None:
        if self.ref_gallery_dir.strip():
            cand = Path(self.ref_gallery_dir).expanduser().resolve()
            return cand if cand.is_dir() else None
        default_dir = Path.home() / "Works" / "图库素材"
        if (default_dir / ".index" / "chroma").is_dir():
            return default_dir
        return None


def get_settings() -> Settings:
    return Settings()
