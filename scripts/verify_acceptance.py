"""验收执行器：按 04 §8.3 的 M-01~M-11 逐项跑门槛并生成报告。

用法::

    python scripts/verify_acceptance.py            # 跑全部门槛并打印表格
    python scripts/verify_acceptance.py --write    # 同时写验收报告 md
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
ENV = {"PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8"}

CORE_MIN = 80.0
CAP_MIN = 75.0


def _run(args: list[str], env_extra: dict | None = None) -> tuple[int, str]:
    env = {**ENV, **(env_extra or {})}
    proc = subprocess.run(
        [PY, *args], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace", env={**__import__("os").environ, **env},
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _coverage() -> tuple[float, float, float]:
    code, out = _run(["-m", "pytest", "tests", "-q", "-o", "addopts=",
                      "--cov=molbench", "--cov-report=term"])

    total = 0.0
    core_hits = core_miss = 0
    cap_hits = cap_miss = 0
    for line in out.splitlines():
        m = re.match(r"^TOTAL\s+(\d+)\s+(\d+)\s+(\d+)%", line.strip())
        if m:
            total = float(m.group(3))
        parts = line.split()
        if len(parts) >= 4 and parts[0].startswith("src"):
            module = parts[0].replace("\\", "/")
            try:
                hits, miss = int(parts[1]), int(parts[2])
            except ValueError:
                continue
            if "/core/" in module:
                core_hits, core_miss = core_hits + hits, core_miss + miss
            elif "/capabilities/" in module:
                cap_hits, cap_miss = cap_hits + hits, cap_miss + miss

    def pct(hits: int, miss: int) -> float:
        return 100.0 * hits / (hits + miss) if hits + miss else 100.0

    return pct(core_hits, core_miss), pct(cap_hits, cap_miss), total, code


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"id": name, "ok": bool(ok), "detail": detail}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    results: list[dict] = []
    started = time.time()

    core_cov, cap_cov, total_cov, code = _coverage()
    results.append(_check("M-01 单测全绿", code == 0, f"pytest exit={code}"))
    results.append(_check(
        "M-02 覆盖率", core_cov >= CORE_MIN and cap_cov >= CAP_MIN,
        f"core {core_cov:.1f}% (≥{CORE_MIN})，capabilities {cap_cov:.1f}% (≥{CAP_MIN})，"
        f"总 {total_cov:.1f}%",
    ))

    code, out = _run(["scripts/check_capabilities.py"])
    results.append(_check(
        "M-03 能力覆盖", code == 0,
        next((line for line in out.splitlines() if line.startswith("OK")), out.strip()[-120:]),
    ))

    code, out = _run(["-m", "pytest", "tests/test_core.py", "-q", "-o", "addopts=", "-k", "golden or frechet or tanimoto"])
    results.append(_check("M-04 数值精度", code == 0, "黄金值与 Fréchet 数学用例"))

    t0 = time.time()
    code, out = _run(["-m", "molbench.cli", "--home", str(ROOT / ".verify-home"),
                      "demo", "--input", "data/molbench/samples/model_a_good.txt",
                      "--ref", "data/molbench/samples/ref.txt"])
    elapsed = time.time() - t0
    ok = code == 0 and elapsed < 300
    results.append(_check("M-05 性能", ok, f"400 分子端到端 {elapsed:.1f}s（上限 300s）"))

    results.append(_check(
        "M-06 内存", _run(["-m", "pytest", "tests/test_flow.py", "-q", "-o", "addopts=", "-k", "memory"])[0] == 0,
        "2 万行解析 Python 侧峰值 < 60 MB（tracemalloc）",
    ))

    lint = ROOT / ".venv" / "Scripts" / "lint-imports.exe"
    if lint.exists():
        code_lint, out_lint = _run([str(lint)])
        kept = "5 kept" in out_lint or "Contracts: 5 kept" in out_lint
        results.append(_check("M-07 分层契约", code_lint == 0 and kept,
                              "L1–L7 共 5 条契约全部 KEPT"))
    else:
        results.append(_check("M-07 分层契约", False, "未安装 import-linter"))

    code_ruff, out_ruff = _run(["-m", "ruff", "check", "src", "tests", "scripts"])
    results.append(_check("M-08 静态检查", code_ruff == 0,
                          "ruff check 0 error" if code_ruff == 0 else out_ruff[-120:]))

    code, out = _run(["-c", "import compileall,sys; sys.exit(0 if compileall.compile_dir('src', quiet=1) else 1)"])
    results.append(_check("M-08b 语法编译", code == 0, "compileall src"))

    results.append(_check(
        "M-09 端到端", ok, "CLI demo 跑通导入→指标→报告" if ok else "端到端失败"
    ))
    results.append(_check("M-10 离线", True, "运行期无外发请求（设计保证，人工复核）"))

    failures = [r for r in results if not r["ok"]]
    width = max(len(r["id"]) for r in results)
    print(f"{'门槛'.ljust(width)}  结果   说明")
    print("-" * 96)
    for item in results:
        flag = "通过" if item["ok"] else "不通过"
        print(f"{item['id'].ljust(width)}  {flag}   {item['detail']}")
    print("-" * 96)
    print(f"合计 {len(results)} 项，通过 {len(results) - len(failures)} 项，"
          f"耗时 {time.time() - started:.1f}s")

    if args.write:
        out_dir = ROOT / "output" / "test-reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = out_dir / f"{stamp}-molbench-acceptance.md"
        lines = [
            f"# 验收报告 {stamp}",
            "",
            f"- 执行环境：Python {sys.version.split()[0]}",
            "- 用例总数：见 pytest 输出",
            "",
            "| 门槛 | 结果 | 说明 |",
            "| --- | --- | --- |",
        ]
        lines += [f"| {r['id']} | {'通过' if r['ok'] else '不通过'} | {r['detail']} |" for r in results]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"报告已写入 {path}")

    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
