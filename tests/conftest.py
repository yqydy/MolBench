"""pytest 公共夹具。

注意（环境限制）：Windows 沙箱下 ``tempfile.mkdtemp`` 创建的 0o700 目录会被
SQLite 拒绝打开（OperationalError: unable to open database file），因此这里用
``os.makedirs``（默认权限）自行管理临时目录，并覆盖 pytest 的 tmp_path 系列夹具。
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

_BASE = Path(os.environ.get("MOLBENCH_TEST_TMP", r"F:\ceshi\temp\pytest-molbench"))

# 即使被测代码直接用 tempfile.mkdtemp，也要落到安全目录
os.environ.setdefault("TMP", str(_BASE))
os.environ.setdefault("TEMP", str(_BASE))


class _SafeFactory:
    """替代 pytest 的 tmp_path_factory，避免 0o700 目录。"""

    def __init__(self) -> None:
        _BASE.mkdir(parents=True, exist_ok=True)
        self._root = _BASE / f"session-{uuid.uuid4().hex[:8]}"
        self._root.mkdir(parents=True, exist_ok=True)

    def mktemp(self, name: str, numbered: bool = True) -> Path:
        suffix = uuid.uuid4().hex[:8] if numbered else ""
        target = self._root / (f"{name}-{suffix}" if suffix else name)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def getbasetemp(self) -> Path:
        return self._root


@pytest.fixture(scope="session")
def tmp_path_factory() -> _SafeFactory:
    factory = _SafeFactory()
    yield factory
    import shutil

    shutil.rmtree(factory._root, ignore_errors=True)


@pytest.fixture
def tmp_path(tmp_path_factory: _SafeFactory) -> Path:
    return tmp_path_factory.mktemp("case")
