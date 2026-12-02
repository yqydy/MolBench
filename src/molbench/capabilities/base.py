"""原子能力基础设施：上下文、协议、参数校验。

对应 04 §2.3。能力之间不互相 import（L6），组合关系由 ``pipelines.py`` 声明。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import CapabilitySpec, ProgressFn, noop_progress


@dataclass
class CapContext:
    """能力执行所需的服务容器；字段用 Any 以避免分层反向依赖。"""

    settings: Any
    store: Any
    cache: Any
    jobs: Any
    metrics: Any
    progress: ProgressFn = noop_progress
    cancel: Any = None
    extra: dict[str, Any] = field(default_factory=dict)

    def check_cancel(self) -> None:
        if self.cancel is not None and getattr(self.cancel, "is_set", lambda: False)():
            raise MBError(ErrorCode.JOB_CANCELLED, "任务已取消")


@runtime_checkable
class Capability(Protocol):
    """每个功能的唯一入口：一个 SPEC + 一个 run()。"""

    SPEC: CapabilitySpec

    def run(self, req: Any, ctx: CapContext) -> Any: ...


class CapabilityError(MBError):
    """能力层错误，保留基类语义便于统一捕获。"""
