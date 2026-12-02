"""能力与测试用例的可追溯性（K3）。

断言注册表里的 45 项能力与 ``tc_table.TC_TABLE`` 完全一致：
- 不多不少（防止新增能力忘记登记用例）
- 每个能力的 ``test_ids`` 与表内一致（防止改了 SPEC 没同步表）
"""

from __future__ import annotations

from molbench.capabilities import build_capability_registry
from tc_table import TC_TABLE


def test_table_matches_registry() -> None:
    registry = build_capability_registry()
    assert set(registry.ids()) == set(TC_TABLE), "能力清单与对照表不一致"
    assert len(TC_TABLE) == 47


def test_every_capability_has_test_ids() -> None:
    registry = build_capability_registry()
    for cap_id in registry.ids():
        spec = registry.spec(cap_id)
        assert spec.test_ids, f"{cap_id} 未声明测试用例"
        assert tuple(spec.test_ids) == TC_TABLE[cap_id], f"{cap_id} 的用例编号与表不一致"


def test_test_ids_are_unique() -> None:
    seen: set[str] = set()
    for ids in TC_TABLE.values():
        for test_id in ids:
            assert test_id not in seen, f"用例编号重复：{test_id}"
            seen.add(test_id)
    assert len(seen) >= 45
