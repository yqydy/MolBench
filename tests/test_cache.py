"""test_cache.py —— 内容键构造、缓存读写与 LRU 容量淘汰。

职责：验证键摘要、R-01 参考集敏感性与 diskcache 容量淘汰。
依赖：pytest、diskcache、molbench.services.cache、molbench.config。
章节：02 §4.2、04 §6.1（TC-MET-02-C）。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from molbench.config import AppSettings
from molbench.core.errors import ErrorCode, MBError
from molbench.services.cache import (
    Cache,
    CacheStats,
    dataset_key,
    embed_key,
    fp_key,
    make_key,
    metric_key,
    ref_key,
    report_key,
)


@pytest.fixture()
def workdir(tmp_path: Path) -> Path:
    """使用 conftest 提供的安全临时目录。"""
    return tmp_path


@pytest.fixture()
def cache(workdir: Path) -> Iterator[Cache]:
    instance = Cache(workdir / "cache", limit_bytes=1024 * 1024)
    try:
        yield instance
    finally:
        instance.close()


def test_make_key_is_16_hex_and_deterministic() -> None:
    first = make_key("file", "pipeline", 42)
    second = make_key("file", "pipeline", 42)
    assert first == second
    assert len(first) == 16
    assert int(first, 16) >= 0
    assert make_key("file", "pipeline", 43) != first


def test_metric_key_binds_ref_key() -> None:
    params = {"bootstrap_b": 1000, "seed": 42}
    base = metric_key("fp-a", "ref-v1", "novelty", "1.0.0", params, 42)
    other_ref = metric_key("fp-a", "ref-v2", "novelty", "1.0.0", params, 42)
    assert base != other_ref, "R-01：换参考集必须换指标键"
    assert metric_key("fp-a", "ref-v1", "novelty", "1.0.0", params, 7) != base
    assert metric_key("fp-a", "ref-v1", "novelty", "1.1.0", params, 42) != base
    assert metric_key("fp-b", "ref-v1", "novelty", "1.0.0", params, 42) != base
    assert metric_key("fp-a", "ref-v1", "fcd", "1.0.0", params, 42) != base


def test_metric_key_ignores_param_order() -> None:
    left = metric_key("fp", "ref", "snn", "1.0.0", {"a": 1, "b": 2}, 42)
    right = metric_key("fp", "ref", "snn", "1.0.0", {"b": 2, "a": 1}, 42)
    assert left == right


def test_dataset_key_depends_on_content(workdir: Path) -> None:
    first = workdir / "a.csv"
    second = workdir / "b.csv"
    first.write_text("CCO\nCCC\n", encoding="utf-8")
    second.write_text("CCO\nCCC\n", encoding="utf-8")
    assert dataset_key(first) == dataset_key(second)
    second.write_text("CCO\nCCN\n", encoding="utf-8")
    assert dataset_key(first) != dataset_key(second)
    assert len(dataset_key(first)) == 16


def test_dataset_key_missing_file(workdir: Path) -> None:
    with pytest.raises(MBError) as info:
        dataset_key(workdir / "missing.csv")
    assert info.value.code == ErrorCode.DATASET_NOT_FOUND


def test_fingerprint_and_embed_keys() -> None:
    spec = "morgan:2:2048"
    fp = fp_key("dataset-a", "pipe-1", spec)
    assert len(fp) == 16
    assert fp_key("dataset-a", "pipe-2", spec) != fp
    assert fp_key("dataset-a", "pipe-1", "morgan:3:2048") != fp
    assert ref_key("ref-a", "pipe-1", spec) != fp
    assert ref_key("ref-a", "pipe-1", spec) != ref_key("ref-b", "pipe-1", spec)

    embed = embed_key(fp, "umap", {"n_neighbors": 15}, 42)
    assert len(embed) == 16
    assert embed_key(fp, "umap", {"n_neighbors": 15}, 7) != embed
    assert embed_key(fp, "tsne", {"n_neighbors": 15}, 42) != embed
    assert len(report_key(1, '{"a": 1}', "1.0.0")) == 16


def test_cache_get_set_delete_clear(cache: Cache) -> None:
    assert cache.get("missing") is None
    assert cache.get("missing", "fallback") == "fallback"
    cache.set("alpha", {"value": 1})
    assert cache.get("alpha") == {"value": 1}
    assert cache.delete("alpha") is True
    assert cache.delete("alpha") is False
    assert cache.get("alpha") is None

    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.stats().entries == 2
    removed = cache.clear()
    assert removed == 2
    assert cache.stats().entries == 0


def test_cache_stats(cache: Cache) -> None:
    cache.set("a", b"x" * 1000)
    stats = cache.stats()
    assert isinstance(stats, CacheStats)
    assert stats.entries == 1
    assert stats.size_bytes > 0
    assert stats.limit_bytes == 1024 * 1024


def test_cache_lru_eviction(workdir: Path) -> None:
    limit = 64 * 1024
    instance = Cache(workdir / "small", limit_bytes=limit)
    try:
        for index in range(200):
            instance.set(f"key-{index}", b"x" * 1000)
        stats = instance.stats()
        assert stats.entries < 200
        assert stats.entries > 0
        assert stats.size_bytes <= limit
    finally:
        instance.close()


def test_cache_limit_from_settings(workdir: Path) -> None:
    settings = AppSettings(home=workdir, cache_limit_gb=0.001)
    instance = Cache(settings=settings)
    try:
        assert instance.directory == workdir / "cache"
        assert instance.limit_bytes == int(0.001 * 1024**3)
    finally:
        instance.close()


def test_cache_rejects_unwritable_directory(workdir: Path) -> None:
    blocked = workdir / "file-not-dir"
    blocked.write_text("x", encoding="utf-8")
    with pytest.raises(MBError) as info:
        Cache(blocked / "cache", limit_bytes=1024)
    assert info.value.code == ErrorCode.IO_NOT_WRITABLE


def test_cache_static_key_helpers(cache: Cache) -> None:
    assert cache.make_key("a", 1) == make_key("a", 1)
    assert cache.metric_key("fp", "ref", "qed", "1.0.0", {}, 1) == metric_key(
        "fp", "ref", "qed", "1.0.0", {}, 1
    )
    assert cache.dataset_key is not None
    assert cache.fp_key("d", "p", "s") == fp_key("d", "p", "s")
