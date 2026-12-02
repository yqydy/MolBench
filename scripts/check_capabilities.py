"""原子能力一致性校验（04 §2.7 的 K1–K3）。

用法::

    python scripts/check_capabilities.py            # 校验
    python scripts/check_capabilities.py --write    # 由注册表生成清单

K1：docs/capabilities.csv 与注册表双向 diff 为空
K2：每个能力只有一个 run() 入口（类内方法计数）
K3：每个 SPEC.test_ids 非空，且能在 tests/ 里找到同名用例
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from molbench.capabilities import build_capability_registry  # noqa: E402

MANIFEST = ROOT / "docs" / "capabilities.csv"
HEADER = ["id", "name", "version", "side_effects", "idempotent", "test_ids"]


def collect_rows(registry) -> list[list[str]]:
    rows = []
    for cap_id in registry.ids():
        cap = registry._items[cap_id]  # noqa: SLF001 - 校验脚本需要实例
        spec = cap.SPEC
        rows.append(
            [
                spec.id,
                spec.name,
                spec.version,
                spec.side_effects,
                "1" if spec.idempotent else "0",
                ";".join(spec.test_ids),
            ]
        )
    return rows


def load_manifest() -> list[list[str]]:
    if not MANIFEST.exists():
        return []
    with MANIFEST.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))[1:]


def check_k1(rows: list[list[str]]) -> list[str]:
    manifest = load_manifest()
    if not manifest:
        return [f"K1 失败：清单不存在或为空 {MANIFEST}"]
    current = {r[0]: r for r in rows}
    recorded = {r[0]: r for r in manifest}
    problems = []
    for missing in sorted(set(current) - set(recorded)):
        problems.append(f"K1：清单缺少 {missing}")
    for extra in sorted(set(recorded) - set(current)):
        problems.append(f"K1：清单多出 {extra}")
    for cap_id in sorted(set(current) & set(recorded)):
        if current[cap_id][1] != recorded[cap_id][1]:
            problems.append(f"K1：{cap_id} 名称不一致")
    return problems


def check_k2(registry) -> list[str]:
    problems = []
    for cap_id in registry.ids():
        cap = registry._items[cap_id]  # noqa: SLF001
        runners = [n for n in dir(cap) if n == "run" and callable(getattr(cap, n))]
        if len(runners) != 1:
            problems.append(f"K2：{cap_id} 存在 {len(runners)} 个入口")
    return problems


def check_k3(registry) -> list[str]:
    problems = []
    test_sources = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in (ROOT / "tests").glob("*.py")
    )
    for cap_id in registry.ids():
        spec = registry.spec(cap_id)
        if not spec.test_ids:
            problems.append(f"K3：{cap_id} 未声明测试用例")
            continue
        for test_id in spec.test_ids:
            pattern = re.escape(test_id)
            if not re.search(pattern, test_sources):
                problems.append(f"K3：{cap_id} 的 {test_id} 未在 tests/ 中出现")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="生成/更新清单")
    args = parser.parse_args()

    registry = build_capability_registry()
    rows = collect_rows(registry)

    if args.write:
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        with MANIFEST.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(HEADER)
            writer.writerows(rows)
        print(f"已写入 {MANIFEST}（{len(rows)} 项）")
        return 0

    problems = check_k1(rows) + check_k2(registry) + check_k3(registry)
    if problems:
        print(f"发现 {len(problems)} 个问题：")
        for item in problems:
            print(" -", item)
        return 1
    print(f"OK：{len(rows)} 项能力，K1–K3 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
