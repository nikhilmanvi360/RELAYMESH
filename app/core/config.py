"""Runtime configuration loaded from environment variables with safe local defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env", override=False)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    repo_root: Path = REPO_ROOT
    host: str = os.getenv("RELAYMESH_HOST", "127.0.0.1")
    port: int = int(os.getenv("RELAYMESH_PORT", "8000"))
    lan_mode: bool = _as_bool(os.getenv("RELAYMESH_LAN"), default=False)
    db_path: Path = Path(os.getenv("RELAYMESH_DB_PATH", str(REPO_ROOT / "data" / "relaymesh.db")))
    key_dir: Path = Path(os.getenv("RELAYMESH_KEY_DIR", str(REPO_ROOT / ".keys")))
    runs_dir: Path = Path(os.getenv("RELAYMESH_RUNS_DIR", str(REPO_ROOT / "runs")))
    demo_token: str | None = os.getenv("RELAYMESH_DEMO_TOKEN") or None
    operator_token: str | None = os.getenv("RELAYMESH_OPERATOR_TOKEN") or None
    control_url: str = os.getenv("CONTROL_URL", "http://127.0.0.1:8000")
    runtime_mode: str = os.getenv("RELAYMESH_RUNTIME_MODE", "deterministic")
    lease_ttl_seconds: int = int(os.getenv("RELAYMESH_LEASE_TTL_SECONDS", "120"))
    max_payload_bytes: int = int(os.getenv("RELAYMESH_MAX_PAYLOAD_BYTES", "65536"))
    max_stage_retries: int = int(os.getenv("RELAYMESH_MAX_STAGE_RETRIES", "2"))

    def resolve_db_path(self) -> Path:
        return self.db_path if self.db_path.is_absolute() else self.repo_root / self.db_path

    def resolve_key_dir(self) -> Path:
        return self.key_dir if self.key_dir.is_absolute() else self.repo_root / self.key_dir

    def resolve_runs_dir(self) -> Path:
        return self.runs_dir if self.runs_dir.is_absolute() else self.repo_root / self.runs_dir


def get_settings() -> Settings:
    """Return fresh settings reflecting the current environment."""
    return Settings(
        host=os.getenv("RELAYMESH_HOST", "127.0.0.1"),
        port=int(os.getenv("RELAYMESH_PORT", "8000")),
        lan_mode=_as_bool(os.getenv("RELAYMESH_LAN"), default=False),
        db_path=Path(os.getenv("RELAYMESH_DB_PATH", str(REPO_ROOT / "data" / "relaymesh.db"))),
        key_dir=Path(os.getenv("RELAYMESH_KEY_DIR", str(REPO_ROOT / ".keys"))),
        runs_dir=Path(os.getenv("RELAYMESH_RUNS_DIR", str(REPO_ROOT / "runs"))),
        demo_token=os.getenv("RELAYMESH_DEMO_TOKEN") or None,
        operator_token=os.getenv("RELAYMESH_OPERATOR_TOKEN") or None,
        control_url=os.getenv("CONTROL_URL", "http://127.0.0.1:8000"),
        runtime_mode=os.getenv("RELAYMESH_RUNTIME_MODE", "deterministic"),
        lease_ttl_seconds=int(os.getenv("RELAYMESH_LEASE_TTL_SECONDS", "120")),
        max_payload_bytes=int(os.getenv("RELAYMESH_MAX_PAYLOAD_BYTES", "65536")),
        max_stage_retries=int(os.getenv("RELAYMESH_MAX_STAGE_RETRIES", "2")),
    )
