"""cache.py —— L2 磁盘缓存与内容键。

职责：封装 diskcache 的 get/set/delete/clear/stats，并构造数据集/指纹/指标/嵌入键。
依赖：标准库 hashlib/json/pathlib；diskcache；molbench.config.AppSettings。
章节：02 §4.2、04 §6.1（评审 R-01：指标键必须包含 ref_key）。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import diskcache

from molbench.config import AppSettings
from molbench.core.errors import ErrorCode, MBError

_KEY_HEX = 16
_CHUNK = 1024 * 1024


def make_key(*parts: object) -> str:
    """把任意键片段拼成 16 位十六进制摘要。

    Args:
        *parts: 参与哈希的片段，按传入顺序以 ``|`` 连接。

    Returns:
        sha256 的前 16 位十六进制字符串。
    """
    payload = "|".join(str(part) for part in parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:_KEY_HEX]


def dataset_key(path: Path | str) -> str:
    """按文件内容计算数据集键（与文件名、路径无关）。

    Args:
        path: 数据集文件路径。

    Returns:
        16 位十六进制内容摘要。

    Raises:
        MBError: 文件不可读（MB-5005）。
    """
    source = Path(path)
    digest = hashlib.sha256()
    try:
        with source.open("rb") as handle:
            for chunk in iter(lambda: handle.read(_CHUNK), b""):
                digest.update(chunk)
    except OSError as exc:
        raise MBError(
            ErrorCode.DATASET_NOT_FOUND,
            f"无法读取数据集：{source.name}",
            detail=str(exc),
        ) from exc
    return digest.hexdigest()[:_KEY_HEX]


def fp_key(dataset: str, pipeline_id: str, spec_key: str) -> str:
    """构造生成集指纹键。

    Args:
        dataset: 生成集的数据集键。
        pipeline_id: 标准化管线标识。
        spec_key: 指纹参数串，如 ``morgan:2:2048``。

    Returns:
        16 位十六进制指纹键。
    """
    return make_key(dataset, pipeline_id, spec_key)


def ref_key(ref_dataset: str, pipeline_id: str, spec_key: str) -> str:
    """构造参考集指纹键；参考集换了必然产生新键。

    Args:
        ref_dataset: 参考集的数据集键。
        pipeline_id: 标准化管线标识。
        spec_key: 指纹参数串。

    Returns:
        16 位十六进制指纹键。
    """
    return make_key(ref_dataset, pipeline_id, spec_key)


def metric_key(
    fp_key: str,
    ref_key: str,
    key: str,
    version: str,
    params: Mapping[str, Any] | None = None,
    seed: int = 42,
) -> str:
    """构造指标键，**必须**同时绑定生成集指纹与参考集指纹（R-01）。

    Args:
        fp_key: 生成集指纹键。
        ref_key: 参考集指纹键；不依赖参考集的指标也要带上。
        key: 指标 key。
        version: 指标口径版本。
        params: 指标参数，按排序后的 JSON 参与哈希。
        seed: 随机种子。

    Returns:
        16 位十六进制指标键。
    """
    normalized = json.dumps(
        params or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return make_key(fp_key, ref_key or "no-ref", key, version, normalized, seed)


def embed_key(
    fp_key: str,
    method: str,
    params: Mapping[str, Any] | None = None,
    seed: int = 42,
) -> str:
    """构造降维/嵌入键。

    Args:
        fp_key: 生成集指纹键。
        method: 降维方法，umap/tsne/pca。
        params: 方法参数。
        seed: 随机种子。

    Returns:
        16 位十六进制嵌入键。
    """
    normalized = json.dumps(
        params or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return make_key(fp_key, method, normalized, seed)


def report_key(comparison_id: int, config_json: str, tool_version: str) -> str:
    """构造报告键。

    Args:
        comparison_id: 对比集主键。
        config_json: 报告配置 JSON。
        tool_version: 软件版本。

    Returns:
        16 位十六进制报告键。
    """
    return make_key(comparison_id, config_json, tool_version)


@dataclass(frozen=True, slots=True)
class CacheStats:
    """缓存占用统计。"""

    entries: int
    size_bytes: int
    limit_bytes: int


class Cache:
    """基于 diskcache 的 L2 磁盘缓存，超出容量按 LRU 淘汰。

    Args:
        directory: 缓存目录；缺省取 ``settings.cache_dir``。
        settings: 应用配置，容量上限取 ``cache_limit_gb``。
        limit_bytes: 显式容量上限（字节），优先于 settings。
    """

    def __init__(
        self,
        directory: Path | str | None = None,
        *,
        settings: AppSettings | None = None,
        limit_bytes: int | None = None,
    ) -> None:
        self._settings = settings or AppSettings()
        self._dir = (
            Path(directory) if directory is not None else self._settings.cache_dir
        )
        if limit_bytes is None:
            limit_bytes = int(self._settings.cache_limit_gb * 1024**3)
        if limit_bytes <= 0:
            raise MBError(ErrorCode.INVALID_INPUT, "缓存容量必须为正数")
        self._limit = int(limit_bytes)
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise MBError(
                ErrorCode.IO_NOT_WRITABLE,
                f"无法创建缓存目录：{self._dir}",
                detail=str(exc),
            ) from exc
        try:
            self._cache = diskcache.Cache(
                str(self._dir),
                size_limit=self._limit,
                eviction_policy="least-recently-used",
            )
        except Exception as exc:  # noqa: BLE001 - diskcache 抛 sqlite3/OSError
            raise MBError(
                ErrorCode.IO_NOT_WRITABLE,
                "缓存目录不可用",
                detail=str(exc),
            ) from exc

    # 键构造函数同时挂到实例上，调用方无需区分模块级与实例级。
    make_key = staticmethod(make_key)
    dataset_key = staticmethod(dataset_key)
    fp_key = staticmethod(fp_key)
    ref_key = staticmethod(ref_key)
    metric_key = staticmethod(metric_key)
    embed_key = staticmethod(embed_key)
    report_key = staticmethod(report_key)

    @property
    def directory(self) -> Path:
        """缓存目录。"""
        return self._dir

    @property
    def limit_bytes(self) -> int:
        """容量上限（字节）。"""
        return self._limit

    def get(self, key: str, default: Any = None) -> Any:
        """读取键值，未命中返回 ``default``。

        Args:
            key: 缓存键。
            default: 未命中时的返回值。

        Returns:
            命中值或 ``default``。
        """
        return self._cache.get(key, default)

    def set(self, key: str, value: Any, expire: float | None = None) -> None:
        """写入键值；容量超出时由 diskcache 按 LRU 淘汰。

        Args:
            key: 缓存键。
            value: 可被 pickle 的对象。
            expire: 过期秒数，None 表示不主动过期。

        Raises:
            MBError: 写入失败（MB-4001）。
        """
        try:
            self._cache.set(key, value, expire=expire)
        except Exception as exc:  # noqa: BLE001 - 序列化或磁盘错误统一翻译
            raise MBError(
                ErrorCode.IO_NOT_WRITABLE,
                "缓存写入失败",
                detail=f"{type(exc).__name__}: {exc}",
            ) from exc

    def delete(self, key: str) -> bool:
        """删除键，返回是否确有条目被删除。"""
        return bool(self._cache.delete(key))

    def clear(self) -> int:
        """清空缓存，返回删除的条目数。"""
        return int(self._cache.clear())

    def stats(self) -> CacheStats:
        """返回条目数、占用字节与容量上限。"""
        return CacheStats(
            entries=len(self._cache),
            size_bytes=int(self._cache.volume()),
            limit_bytes=self._limit,
        )

    def close(self) -> None:
        """关闭底层 diskcache。"""
        self._cache.close()

    def __enter__(self) -> Cache:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
