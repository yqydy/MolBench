"""命令行入口：能力单调用、环境自检、一键演示。

用法::

    python -m molbench.cli list-caps
    python -m molbench.cli check
    python -m molbench.cli cap CAP-MET-06 --payload '{"key":"validity"}'
    python -m molbench.cli demo --input a.txt --ref train.txt
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from molbench import __version__
from molbench.config import load_settings
from molbench.context import AppContext
from molbench.core.errors import MBError


def _ctx(args: argparse.Namespace) -> AppContext:
    settings = load_settings(
        overrides={"home": Path(args.home)} if getattr(args, "home", None) else None
    )
    return AppContext.build(settings)


def cmd_list_caps(args: argparse.Namespace) -> int:
    with _ctx(args) as app:
        for cap_id in app.caps.ids():
            spec = app.caps.spec(cap_id)
            print(f"{cap_id}\t{spec.name}\t{spec.side_effects}\t{spec.version}")
        print(f"# 共 {len(app.caps.ids())} 项能力", file=sys.stderr)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    with _ctx(args) as app:
        out = app.caps.invoke("CAP-SYS-01", {}, app.cap_ctx)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


def cmd_cap(args: argparse.Namespace) -> int:
    payload = json.loads(args.payload) if args.payload else {}
    with _ctx(args) as app:
        out = app.caps.invoke(args.cap_id, payload, app.cap_ctx)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """最小闭环：建项目 → 登记 → 算指标 → 出报告。"""
    with _ctx(args) as app:
        caps = app.caps
        ctx = app.cap_ctx
        name = args.name or "demo"
        existing = {
            item["name"]: item["project_id"]
            for item in caps.invoke("CAP-ARC-02", {}, ctx)["projects"]
        }
        if name in existing:
            pid = existing[name]
            print(f"复用已有项目 #{pid} {name}")
        else:
            pid = caps.invoke("CAP-ARC-01", {"name": name}, ctx)["project_id"]

        generated = caps.invoke(
            "CAP-IMP-04",
            {"path": args.input, "project_id": pid, "role": "generated", "label": "model"},
            ctx,
        )
        dataset_id = generated["dataset_id"]
        reference_id = None
        if args.ref:
            ref = caps.invoke(
                "CAP-IMP-04",
                {"path": args.ref, "project_id": pid, "role": "reference", "label": "ref"},
                ctx,
            )
            reference_id = ref["dataset_id"]

        result = caps.invoke(
            "CAP-MET-03",
            {
                "project_id": pid, "dataset_id": dataset_id,
                "reference_id": reference_id, "label": "model", "save": True,
            },
            ctx,
        )
        print(json.dumps(
            {"run_id": result["run_id"],
             "metrics": {m["key"]: m["value"] for m in result["metrics"]}},
            ensure_ascii=False, indent=2,
        ))
        if args.report and result.get("run_id"):
            report = caps.invoke(
                "CAP-RPT-02",
                {"project_id": pid, "run_ids": [result["run_id"]], "title": "demo"},
                ctx,
            )
            print("report:", report["path"])
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="molbench", description=f"MolBench {__version__}")
    parser.add_argument("--home", help="数据目录，默认 ~/.molbench")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-caps", help="列出全部原子能力").set_defaults(func=cmd_list_caps)
    sub.add_parser("check", help="环境自检").set_defaults(func=cmd_check)

    cap = sub.add_parser("cap", help="调用单个能力")
    cap.add_argument("cap_id")
    cap.add_argument("--payload", default="{}")
    cap.set_defaults(func=cmd_cap)

    demo = sub.add_parser("demo", help="一键跑通导入→指标→报告")
    demo.add_argument("--input", required=True)
    demo.add_argument("--ref")
    demo.add_argument("--name", default="demo")
    demo.add_argument("--report", action="store_true")
    demo.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except MBError as exc:
        print(f"[{exc.code}] {exc.user_text()}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
