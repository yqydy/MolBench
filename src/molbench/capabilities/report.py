"""报告与导出域能力（CAP-RPT-01~05）：复现清单、HTML、Excel、PNG、zip。

HTML 为单文件自包含（图表以 base64 PNG 内嵌），断网可直接打开。
"""

from __future__ import annotations

import base64
import io
import json
import platform
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 无界面渲染
import matplotlib.pyplot as plt  # noqa: E402
import psutil  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from molbench import __version__  # noqa: E402
from molbench.capabilities.base import CapContext  # noqa: E402
from molbench.core.errors import ErrorCode, MBError  # noqa: E402
from molbench.core.types import CapabilitySpec  # noqa: E402

plt.rcParams.update(
    {
        "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
        "axes.unicode_minus": False,
        "figure.dpi": 150,
    }
)


class ReportReq(BaseModel):
    project_id: int
    run_ids: list[int] = Field(min_length=1)
    title: str = "分子生成模型评测报告"
    author: str = ""
    org: str = ""
    note: str = ""
    metrics: list[str] = Field(default_factory=list)


class ManifestOut(BaseModel):
    manifest: dict


class FileOut(BaseModel):
    path: str
    size: int


class PngOut(BaseModel):
    paths: list[str]


class ZipReq(BaseModel):
    paths: list[str]
    name: str = "molbench_report"


class ZipOut(BaseModel):
    path: str
    size: int


def _now() -> str:
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


def _run_data(ctx: CapContext, run_ids: list[int]) -> tuple[dict, dict, dict]:
    values: dict[int, dict[str, float | None]] = {}
    cis: dict[int, dict[str, tuple | None]] = {}
    labels: dict[int, str] = {}
    for rid in run_ids:
        rows = ctx.store.get_metrics(rid)
        run = ctx.store.get_run(rid)
        labels[rid] = str(run.model_label) if run else f"run-{rid}"
        values[rid] = {k: getattr(v, "value", None) for k, v in rows.items()}
        cis[rid] = {
            k: (
                (getattr(v, "ci_low", None), getattr(v, "ci_high", None))
                if getattr(v, "ci_low", None) is not None
                else None
            )
            for k, v in rows.items()
        }
    return values, cis, labels


class BuildManifest:
    SPEC = CapabilitySpec(
        id="CAP-RPT-01", name="生成复现清单", version="1.0.0",
        input_model=ReportReq, output_model=ManifestOut,
        side_effects="none", idempotent=True, test_ids=("TC-RPT-01-A",),
    )

    def run(self, req: ReportReq, ctx: CapContext) -> ManifestOut:
        project = ctx.store.get_project(req.project_id)
        inputs = []
        for rid in req.run_ids:
            run = ctx.store.get_run(rid)
            ds = ctx.store.get_dataset(int(run.dataset_id)) if run else None
            inputs.append(
                {
                    "run_id": rid,
                    "model": str(run.model_label) if run else "",
                    "file": str(ds.path) if ds else "",
                    "sha256": str(ds.sha256) if ds else "",
                    "n_rows": int(ds.n_total) if ds else 0,
                    "n_valid": int(ds.n_valid) if ds else 0,
                    "role": str(ds.role) if ds else "",
                }
            )
        settings = ctx.settings
        manifest = {
            "tool": {"name": "MolBench", "version": __version__},
            "generated_at": _now(),
            "project": {"id": req.project_id, "name": project.name if project else ""},
            "env": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "rdkit": _version_of("rdkit"),
                "numpy": _version_of("numpy"),
                "pandas": _version_of("pandas"),
                "scipy": _version_of("scipy"),
                "sklearn": _version_of("sklearn"),
            },
            "inputs": inputs,
            "pipeline": settings.pipeline.model_dump(),
            "fingerprint": settings.fingerprint.model_dump(),
            "seeds": {
                "global": settings.metrics.seed,
                "intdiv_sample": settings.metrics.intdiv_sample,
                "bootstrap": settings.metrics.bootstrap_b,
            },
            "metrics": {s.key: s.version for s in ctx.metrics.specs()},
            "host": {
                "os": platform.system(),
                "cpu_count": psutil.cpu_count(logical=True),
                "ram_gb": round(psutil.virtual_memory().total / 1024**3, 1),
            },
        }
        return ManifestOut(manifest=manifest)


def _version_of(module: str) -> str:
    try:
        mod = __import__(module)
        return str(getattr(mod, "__version__", "unknown"))
    except Exception:  # noqa: BLE001
        return "missing"


def _bar_png(metric: str, values: dict[int, dict[str, float | None]],
             cis: dict, labels: dict[int, str]) -> bytes:
    names, vals, errs = [], [], []
    for rid, row in values.items():
        v = row.get(metric)
        if v is None:
            continue
        names.append(labels[rid])
        vals.append(v)
        ci = cis[rid].get(metric)
        errs.append((ci[1] - ci[0]) / 2 if ci else 0.0)
    if not names:
        return b""
    fig, ax = plt.subplots(figsize=(6, 3.2))
    ax.bar(names, vals, yerr=errs, capsize=4, color="#4C78A8")
    ax.set_title(metric)
    ax.grid(axis="y", alpha=0.3)
    buffer = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buffer, format="png")
    plt.close(fig)
    return buffer.getvalue()


_PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{title}</title>
<style>
body{{font-family:"Microsoft YaHei",sans-serif;margin:32px;color:#222}}
h1{{font-size:22px}} h2{{font-size:16px;margin-top:28px;border-left:4px solid #4C78A8;padding-left:8px}}
table{{border-collapse:collapse;width:100%;font-size:12px}}
th,td{{border:1px solid #ddd;padding:4px 6px;text-align:left}}
th{{background:#f5f7fa}} .num{{text-align:right;font-variant-numeric:tabular-nums}}
.meta{{color:#666;font-size:12px}} img{{max-width:640px;display:block;margin:8px 0}}
</style></head><body>
<h1>{title}</h1>
<p class="meta">生成时间 {generated_at} ｜ 软件 {app} ｜ 作者 {author} {org}</p>
<h2>1 摘要</h2><p>{summary}</p>
<h2>2 评测对象</h2>{inputs_table}
<h2>3 口径说明</h2>{metric_table}
<h2>4 指标总表</h2>{values_table}
<h2>5 图表</h2>{charts}
<h2>6 复现清单</h2><pre style="font-size:11px;white-space:pre-wrap">{manifest}</pre>
</body></html>"""


def _table(headers: list[str], rows: list[list[str]]) -> str:
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f'<td class="num">{c}</td>' for c in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


class RenderHtml:
    SPEC = CapabilitySpec(
        id="CAP-RPT-02", name="渲染 HTML", version="1.0.0",
        input_model=ReportReq, output_model=FileOut,
        error_codes=(str(ErrorCode.REPORT_RENDER_FAILED), str(ErrorCode.IO_NOT_WRITABLE)),
        side_effects="file", idempotent=False, test_ids=("TC-RPT-02-A", "TC-RPT-02-B"),
    )

    def run(self, req: ReportReq, ctx: CapContext) -> FileOut:
        values, cis, labels = _run_data(ctx, req.run_ids)
        manifest = BuildManifest().run(req, ctx).manifest
        metrics = req.metrics or sorted({k for row in values.values() for k in row})

        inputs_rows = [
            [str(item["model"]), str(item["file"]).split("\\")[-1],
             str(item["n_rows"]), str(item["n_valid"]), str(item["sha256"][:12])]
            for item in manifest["inputs"]
        ]
        metric_rows = [
            [s.key, s.name_zh, s.formula, s.direction] for s in ctx.metrics.specs()
            if s.key in metrics
        ]
        value_rows = []
        for key in metrics:
            row = [key] + [
                "—" if values[rid].get(key) is None else f"{values[rid][key]:.4f}"
                for rid in req.run_ids
            ]
            value_rows.append(row)
        charts = "".join(
            f'<img src="data:image/png;base64,{base64.b64encode(png).decode()}" alt="{m}">'
            for m in metrics
            if (png := _bar_png(m, values, cis, labels))
        )
        conclusion = _summary_text(metrics, values, labels)
        html = _PAGE.format(
            title=req.title,
            generated_at=_now(),
            app=__version__,
            author=req.author or "—",
            org=req.org or "",
            summary=conclusion,
            inputs_table=_table(["模型", "文件", "行数", "有效", "SHA256"], inputs_rows),
            metric_table=_table(["指标", "名称", "公式", "方向"], metric_rows),
            values_table=_table(["指标"] + [labels[r] for r in req.run_ids], value_rows),
            charts=charts,
            manifest=json.dumps(manifest, ensure_ascii=False, indent=2),
        )
        out_dir = Path(ctx.settings.reports_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = out_dir / f"{req.title}_{stamp}.html"
        try:
            path.write_text(html, encoding="utf-8")
        except OSError as exc:
            raise MBError(ErrorCode.IO_NOT_WRITABLE, f"无法写入报告：{path.name}") from exc
        ctx.store.add_report(
            comparison_id=ctx.store.create_comparison(
                req.project_id,
                name=f"{req.title}-{stamp}",
                run_ids=list(req.run_ids),
                config={"metrics": metrics},
            ),
            kind="html",
            path=path,
            manifest=manifest,
        )
        return FileOut(path=str(path), size=path.stat().st_size)


def _summary_text(metrics, values, labels) -> str:
    parts = []
    for key in metrics[:4]:
        col = {rid: values[rid].get(key) for rid in values if values[rid].get(key) is not None}
        if not col:
            continue
        best = max(col, key=lambda k: col[k])
        parts.append(f"{key} 最高为 {labels[best]}（{col[best]:.3f}）")
    return "；".join(parts) + "。" if parts else "本次报告未包含可比较的指标值。"


class ExportExcel:
    SPEC = CapabilitySpec(
        id="CAP-RPT-03", name="导出 Excel", version="1.0.0",
        input_model=ReportReq, output_model=FileOut,
        side_effects="file", idempotent=False, test_ids=("TC-RPT-03-A",),
    )

    def run(self, req: ReportReq, ctx: CapContext) -> FileOut:
        from openpyxl import Workbook

        values, cis, labels = _run_data(ctx, req.run_ids)
        manifest = BuildManifest().run(req, ctx).manifest
        wb = Workbook()
        ws = wb.active
        ws.title = "概览"
        ws.append(["模型", "行数", "有效", "SHA256"])
        for item in manifest["inputs"]:
            ws.append([item["model"], item["n_rows"], item["n_valid"], item["sha256"][:16]])

        detail = wb.create_sheet("指标明细")
        detail.append(["模型", "指标", "值", "CI下界", "CI上界", "有效样本"])
        for rid in req.run_ids:
            rows = ctx.store.get_metrics(rid)
            for key, row in rows.items():
                detail.append([
                    labels[rid], key, getattr(row, "value", None),
                    getattr(row, "ci_low", None), getattr(row, "ci_high", None),
                    getattr(row, "n_eff", 0),
                ])

        spec_ws = wb.create_sheet("口径说明")
        spec_ws.append(["指标", "名称", "公式", "分母", "方向", "版本"])
        for s in ctx.metrics.specs():
            spec_ws.append([s.key, s.name_zh, s.formula, s.denominator, s.direction, s.version])

        mani = wb.create_sheet("复现清单")
        mani.append(["键", "值"])
        for key, val in manifest.items():
            mani.append([key, json.dumps(val, ensure_ascii=False)[:2000]])

        out_dir = Path(ctx.settings.reports_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = out_dir / f"{req.title}_{stamp}.xlsx"
        wb.save(path)
        return FileOut(path=str(path), size=path.stat().st_size)


class ExportPng:
    SPEC = CapabilitySpec(
        id="CAP-RPT-04", name="导出 PNG", version="1.0.0",
        input_model=ReportReq, output_model=PngOut,
        side_effects="file", idempotent=False, test_ids=("TC-RPT-04-A",),
    )

    def run(self, req: ReportReq, ctx: CapContext) -> PngOut:
        values, cis, labels = _run_data(ctx, req.run_ids)
        metrics = req.metrics or sorted({k for row in values.values() for k in row})
        out_dir = Path(ctx.settings.reports_dir) / "figures"
        out_dir.mkdir(parents=True, exist_ok=True)
        paths: list[str] = []
        for metric in metrics:
            png = _bar_png(metric, values, cis, labels)
            if not png:
                continue
            path = out_dir / f"{metric}.png"
            path.write_bytes(png)
            paths.append(str(path))
        return PngOut(paths=paths)


class MakeZip:
    SPEC = CapabilitySpec(
        id="CAP-RPT-05", name="打包 zip", version="1.0.0",
        input_model=ZipReq, output_model=ZipOut,
        side_effects="file", idempotent=False, test_ids=("TC-RPT-05-A",),
    )

    def run(self, req: ZipReq, ctx: CapContext) -> ZipOut:
        out_dir = Path(ctx.settings.reports_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = out_dir / f"{req.name}_{stamp}.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in req.paths:
                p = Path(item)
                if p.exists():
                    archive.write(p, arcname=p.name)
        return ZipOut(path=str(path), size=path.stat().st_size)
