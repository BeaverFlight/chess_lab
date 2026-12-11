import json
import os
import shutil
from pathlib import Path
from threading import RLock
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]
lock = RLock()


def data_dir() -> Path:
    path = Path(os.environ.get("CHESSLAB_DATA", ROOT / "data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    analysis_mode: Literal["fast","standard","adaptive","research","diagnostic"] | None = None
    diagnostic_filter: dict[str,str] = Field(default_factory=dict)
    username: str = Field("", max_length=100)
    engine_path: str = Field(
        default_factory=lambda: (
            shutil.which("stockfish")
            or ("/usr/games/stockfish" if Path("/usr/games/stockfish").exists() else "stockfish")
        )
    )
    sparring_engine_path: str = ""
    maia_engine_path: str = ""
    maia_weights_path: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    quick_depth: int = Field(16, ge=1, le=31)
    deep_depth: int = Field(20, ge=2, le=32)
    quick_multipv: int = Field(2, ge=1, le=5)
    deep_multipv: int = Field(3, ge=1, le=5)
    refine_all: bool = False
    fast_depth: int = Field(12, ge=1, le=32)
    fast_multipv: int = Field(2, ge=1, le=5)
    research_depth: int = Field(22, ge=1, le=32)
    research_multipv: int = Field(5, ge=1, le=5)
    live_depth: int | None = Field(None, ge=1, le=32)
    adaptive_volatility_cp: int = Field(40, ge=1, le=500)
    adaptive_gap_cp: int = Field(120, ge=1, le=1000)
    adaptive_recent_depths: int = Field(3, ge=1, le=10)
    max_total_threads: int = Field(default_factory=lambda: max(1,(os.cpu_count() or 2)-1), ge=1, le=1024)
    workers: int = Field(1, ge=1, le=4)
    threads: int = Field(1, ge=1, le=8)
    hash_mb: int = Field(64, ge=16, le=1024)
    multipv: int = Field(3, ge=1, le=5)
    quarantine_days: int = Field(5, ge=0, le=365)
    position_time_limit: int = Field(10, ge=0, le=120)
    position_retry_limit: int = Field(1, ge=0, le=2)
    legacy_cache_enabled: bool = True


def settings() -> Settings:
    with lock:
        path = data_dir() / "config.json"
        return Settings.model_validate_json(path.read_text("utf-8")) if path.exists() else Settings()


def save_settings(value: Settings):
    if value.deep_depth <= value.quick_depth:
        raise ValueError("Глубина уточнения должна превышать глубину первого прохода")
    with lock:
        path = data_dir() / "config.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value.model_dump(), ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(path)
    return value
