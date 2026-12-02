"""能力注册表的装配入口。

扫描各域模块中的能力类（具备 ``SPEC`` 与 ``run``）并统一注册。
新增能力只需在对应域模块加一个类，此处无需改动。
"""

from __future__ import annotations

from molbench.capabilities.base import Capability, CapContext
from molbench.capabilities.registry import CapabilityRegistry

_DOMAINS = ("system", "imp", "metric", "space", "compare", "report")


def build_capability_registry() -> CapabilityRegistry:
    """构建包含全部能力的注册表（当前 45 项）。"""
    from importlib import import_module

    registry = CapabilityRegistry()
    for name in _DOMAINS:
        module = import_module(f"molbench.capabilities.{name}")
        for obj in vars(module).values():
            if not isinstance(obj, type):
                continue
            if not hasattr(obj, "SPEC") or not hasattr(obj, "run"):
                continue
            if obj.__module__ != module.__name__:
                continue
            instance = obj()
            registry.register(instance)
    return registry


__all__ = ["Capability", "CapContext", "CapabilityRegistry", "build_capability_registry"]
