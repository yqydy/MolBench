"""能力注册表：ID 解析、入参校验、前置检查、异常映射、耗时日志。

对应 04 §2.3 的 ``invoke()``。所有能力必须经此调用，页面与 CLI 不允许直接
实例化能力类。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from pydantic import BaseModel, ValidationError

from molbench.capabilities.base import Capability, CapContext
from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import CapabilitySpec

log = logging.getLogger("molbench.cap")


class CapabilityRegistry:
    """全局能力表。注册时校验契约字段完整性。"""

    def __init__(self) -> None:
        self._items: dict[str, Capability] = {}
        self._specs: dict[str, CapabilitySpec] = {}

    def register(self, capability: Capability) -> None:
        spec = capability.SPEC
        if not spec.id or not spec.id.startswith("CAP-"):
            raise MBError(ErrorCode.CONTRACT_VIOLATION, f"能力 ID 不合法：{spec.id}")
        if spec.id in self._items:
            raise MBError(ErrorCode.CONTRACT_VIOLATION, f"能力 ID 重复：{spec.id}")
        if not isinstance(spec.input_model, type) or not issubclass(
            spec.input_model, BaseModel
        ):
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION, f"能力 {spec.id} 入参必须是 Pydantic 模型"
            )
        if not isinstance(spec.output_model, type) or not issubclass(
            spec.output_model, BaseModel
        ):
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION, f"能力 {spec.id} 出参必须是 Pydantic 模型"
            )
        if not spec.test_ids:
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION, f"能力 {spec.id} 未声明测试用例"
            )
        self._items[spec.id] = capability
        self._specs[spec.id] = spec

    def register_all(self, capabilities: list[Capability]) -> None:
        for cap in capabilities:
            self.register(cap)

    def ids(self) -> list[str]:
        return sorted(self._items)

    def spec(self, cap_id: str) -> CapabilitySpec:
        try:
            return self._specs[cap_id]
        except KeyError as exc:
            raise MBError(
                ErrorCode.CAPABILITY_NOT_FOUND, f"未注册的能力：{cap_id}"
            ) from exc

    def invoke(
        self, cap_id: str, payload: dict[str, Any] | None, ctx: CapContext
    ) -> dict[str, Any]:
        """统一入口：校验 → 执行 → 序列化。"""
        capability = self._items.get(cap_id)
        if capability is None:
            raise MBError(ErrorCode.CAPABILITY_NOT_FOUND, f"未注册的能力：{cap_id}")
        spec = capability.SPEC
        started = time.perf_counter()
        try:
            req = spec.input_model(**(payload or {}))
        except ValidationError as exc:
            raise MBError(
                ErrorCode.INVALID_INPUT,
                f"能力 {cap_id} 参数不合法",
                hint=str(exc.errors()[0].get("msg", "")) if exc.errors() else None,
                detail=str(exc),
            ) from exc

        try:
            result = capability.run(req, ctx)
        except MBError as exc:
            log.warning(
                "cap.fail id=%s code=%s ms=%.1f", cap_id, exc.code,
                (time.perf_counter() - started) * 1000,
            )
            raise
        except Exception as exc:  # noqa: BLE001
            log.exception("cap.error id=%s", cap_id)
            raise MBError(
                ErrorCode.CONTRACT_VIOLATION,
                f"能力 {cap_id} 执行异常",
                detail=f"{type(exc).__name__}: {exc}",
            ) from exc

        elapsed = (time.perf_counter() - started) * 1000
        log.info("cap.ok id=%s ms=%.1f", cap_id, elapsed)
        if isinstance(result, BaseModel):
            data = result.model_dump()
        elif isinstance(result, dict):
            data = result
        else:
            data = {"value": result}
        data.setdefault("_cap", cap_id)
        data.setdefault("_ms", round(elapsed, 1))
        return data
