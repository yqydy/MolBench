"""配置模型与四级加载优先级。

优先级（01 §6.2）：内置默认 < ``~/.molbench/config.toml`` < 环境变量 ``MOLBENCH_*``
< 命令行参数。最终生效值写入 manifest，报告里可追溯。
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from molbench.core.errors import ErrorCode, MBError

DEFAULT_METRICS: tuple[str, ...] = (
    "validity",
    "uniqueness",
    "novelty",
    "scaffold_novelty",
    "intdiv1",
    "unique_scaffold",
    "snn",
    "frag",
    "scaf",
    "qed",
    "sa",
    "lipinski",
    "pains",
    "duplicate_rate",
)


class FingerprintSettings(BaseModel):
    kind: Literal["morgan", "maccs"] = "morgan"
    radius: int = Field(2, ge=1, le=4)
    nbits: int = Field(2048, ge=512, le=8192)

    def spec_key(self) -> str:
        return f"{self.kind}:{self.radius}:{self.nbits}"


class MetricSettings(BaseModel):
    enabled: list[str] = Field(default_factory=lambda: list(DEFAULT_METRICS))
    intdiv_sample: int = Field(5000, ge=100, le=50000)
    reference_sample_max: int = Field(20000, ge=1000)
    bootstrap_b: int = Field(1000, ge=100, le=10000)
    ci_alpha: float = Field(0.05, gt=0, lt=1)
    seed: int = 42
    ignore_blank_lines: bool = False


class ReduceSettings(BaseModel):
    method: Literal["umap", "tsne", "pca"] = "umap"
    n_neighbors: int = Field(15, ge=2, le=200)
    min_dist: float = Field(0.1, gt=0, lt=1)
    perplexity: float = Field(30.0, ge=5, le=100)
    max_render_points: int = Field(20000, ge=1000)
    seed: int = 42


class PipelineSettings(BaseModel):
    desalt: bool = True
    keep_largest: bool = True
    neutralize: bool = False
    strip_isotope: bool = False
    canonical_isomeric: bool = True


class AppSettings(BaseModel):
    home: Path = Field(default_factory=lambda: Path.home() / ".molbench")
    max_upload_mb: int = Field(100, ge=1, le=2048)
    cache_limit_gb: float = Field(2.0, gt=0)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    weights_dir: Path | None = None
    host: str = "127.0.0.1"
    port_range: tuple[int, int] = (8050, 8060)
    fingerprint: FingerprintSettings = Field(default_factory=FingerprintSettings)
    metrics: MetricSettings = Field(default_factory=MetricSettings)
    reduce: ReduceSettings = Field(default_factory=ReduceSettings)
    pipeline: PipelineSettings = Field(default_factory=PipelineSettings)

    @property
    def db_path(self) -> Path:
        return self.home / "molbench.db"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    @property
    def reports_dir(self) -> Path:
        return self.home / "reports"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def weights_path(self) -> Path | None:
        if self.weights_dir is not None:
            return self.weights_dir / "chemnet.pt"
        return self.home / "weights" / "chemnet.pt"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


_ENV_MAP: dict[str, str] = {
    "MOLBENCH_HOME": "home",
    "MOLBENCH_MAX_UPLOAD_MB": "max_upload_mb",
    "MOLBENCH_CACHE_LIMIT_GB": "cache_limit_gb",
    "MOLBENCH_LOG_LEVEL": "log_level",
    "MOLBENCH_HOST": "host",
}


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise MBError(
            ErrorCode.INVALID_INPUT,
            f"配置文件无法读取：{path.name}",
            detail=str(exc),
        ) from exc


def _env_overrides() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for env_key, field_name in _ENV_MAP.items():
        raw = os.environ.get(env_key)
        if raw:
            out[field_name] = raw
    return out


def load_settings(
    config_path: Path | None = None,
    overrides: dict[str, Any] | None = None,
) -> AppSettings:
    """按四级优先级构造配置。"""
    base = AppSettings()
    toml_path = config_path or (base.home / "config.toml")
    data: dict[str, Any] = {}

    file_data = _read_toml(Path(toml_path))
    if "molbench" in file_data:
        file_data = file_data["molbench"]
    data.update(file_data)
    data.update(_env_overrides())
    if overrides:
        data.update({k: v for k, v in overrides.items() if v is not None})

    for key in ("home", "weights_dir"):
        if isinstance(data.get(key), str):
            data[key] = Path(data[key])

    try:
        return AppSettings(**data)
    except Exception as exc:  # pydantic ValidationError
        raise MBError(
            ErrorCode.INVALID_INPUT,
            "配置项不合法",
            hint=str(exc).splitlines()[0] if str(exc) else None,
            detail=str(exc),
        ) from exc


def ensure_dirs(settings: AppSettings) -> None:
    """创建运行期目录；不可写时抛 MB-4001。"""
    for path in (
        settings.home,
        settings.cache_dir,
        settings.reports_dir,
        settings.logs_dir,
    ):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise MBError(
                ErrorCode.IO_NOT_WRITABLE,
                f"无法创建目录：{path}",
                detail=str(exc),
            ) from exc
    probe = settings.home / ".write_probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise MBError(
            ErrorCode.IO_NOT_WRITABLE,
            f"目录不可写：{settings.home}",
            detail=str(exc),
        ) from exc
