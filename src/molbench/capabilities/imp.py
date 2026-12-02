"""导入与标准化域能力（CAP-IMP-01~06、CAP-STD-01~03）。

对应 04 §2.4。所有能力经注册表调用，页面不直接 import 本模块。
"""

from __future__ import annotations

import base64
import csv
import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from molbench.capabilities.base import CapContext
from molbench.core.chem.parse import ERROR_LABELS, detect_encoding, parse_dataset
from molbench.core.chem.standardize import Pipeline, smiles_to_canonical
from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import CapabilitySpec, Dataset, DatasetRole


# ---------------------------------------------------------------- 模型
class PathReq(BaseModel):
    path: str


class EncodeOut(BaseModel):
    encoding: str
    candidates: list[str]


class ParseReq(BaseModel):
    path: str
    column: str | None = None
    encoding: str | None = None
    limit: int | None = None
    ignore_blank: bool = False


class ParseOut(BaseModel):
    total: int
    n_valid: int
    n_unique: int
    n_blank: int
    error_hist: dict[str, int]
    header_skipped: bool
    encoding: str
    sha256: str
    slow_lines: int
    validity: float
    uniqueness: float


class DiagnoseOut(ParseOut):
    labels: dict[str, str]
    samples: dict[str, list[str]]


class RegisterReq(ParseReq):
    project_id: int
    role: str = "generated"
    label: str = ""


class RegisterOut(BaseModel):
    dataset_id: int
    duplicate: bool
    label: str


class PreviewReq(BaseModel):
    dataset_id: int
    limit: int = Field(100, ge=1, le=1000)


class PreviewRow(BaseModel):
    line_no: int
    raw: str
    smiles: str | None
    ok: bool
    error: str | None


class PreviewOut(BaseModel):
    rows: list[PreviewRow]
    total: int


class SubsetReq(BaseModel):
    dataset_id: int
    indices: list[int]
    label: str = "subset"


class UploadReq(BaseModel):
    filename: str = Field(default="upload.txt", max_length=200)
    content: str = Field(description="data URI 或纯 base64")


class UploadOut(BaseModel):
    path: str
    filename: str
    size: int


class ListDatasetsReq(BaseModel):
    project_id: int


class DatasetItem(BaseModel):
    dataset_id: int
    label: str
    role: str
    n_total: int
    n_valid: int
    n_unique: int
    sha256: str


class DatasetListOut(BaseModel):
    datasets: list[DatasetItem]


class StdReq(BaseModel):
    smiles: str


class StdOut(BaseModel):
    ok: bool
    canonical: str | None


class BatchStdReq(BaseModel):
    smiles: list[str]
    limit: int = Field(50000, ge=1)


class BatchStdOut(BaseModel):
    canonical: list[str]
    failed: int


class PipelineReq(BaseModel):
    desalt: bool | None = None
    keep_largest: bool | None = None
    neutralize: bool | None = None
    strip_isotope: bool | None = None
    canonical_isomeric: bool | None = None


class PipelineOut(BaseModel):
    pipeline_id: str
    settings: dict[str, bool]


# ---------------------------------------------------------------- 工具
def _pipeline(ctx: CapContext, req: PipelineReq | None = None) -> Pipeline:
    base = Pipeline.from_settings(ctx.settings.pipeline)
    if req is None:
        return base
    data = base.__dict__.copy()
    for key, value in req.model_dump(exclude_none=True).items():
        data[key] = value
    return Pipeline(**data)


def _parse_out(report) -> dict:
    return {
        "total": report.total,
        "n_valid": report.n_valid,
        "n_unique": report.n_unique,
        "n_blank": report.n_blank,
        "error_hist": report.error_hist,
        "header_skipped": report.header_skipped,
        "encoding": report.encoding,
        "sha256": report.sha256,
        "slow_lines": len(report.slow_lines),
        "validity": round(report.n_valid / report.total, 6) if report.total else 0.0,
        "uniqueness": round(report.n_unique / report.n_valid, 6) if report.n_valid else 0.0,
    }


# ---------------------------------------------------------------- 能力
class DetectEncoding:
    SPEC = CapabilitySpec(
        id="CAP-IMP-01",
        name="探测编码",
        version="1.0.0",
        input_model=PathReq,
        output_model=EncodeOut,
        error_codes=(str(ErrorCode.INVALID_INPUT), str(ErrorCode.ENCODING_UNKNOWN)),
        side_effects="none",
        idempotent=True,
        test_ids=("TC-IMP-01-A", "TC-IMP-01-B"),
    )

    def run(self, req: PathReq, ctx: CapContext) -> EncodeOut:
        encoding = detect_encoding(Path(req.path))
        return EncodeOut(encoding=encoding, candidates=["utf-8-sig", "utf-8", "gb18030", "latin-1"])


class ParseFile:
    SPEC = CapabilitySpec(
        id="CAP-IMP-02",
        name="解析文件",
        version="1.0.0",
        input_model=ParseReq,
        output_model=ParseOut,
        error_codes=(str(ErrorCode.INVALID_INPUT), str(ErrorCode.ENCODING_UNKNOWN)),
        side_effects="none",
        idempotent=True,
        test_ids=("TC-IMP-02-A", "TC-IMP-02-B", "TC-IMP-02-C"),
    )

    def run(self, req: ParseReq, ctx: CapContext) -> ParseOut:
        report = parse_dataset(
            Path(req.path),
            column=req.column,
            encoding=req.encoding,
            limit=req.limit,
            ignore_blank=req.ignore_blank,
            progress=ctx.progress,
        )
        if report.total == 0:
            raise MBError(
                ErrorCode.NO_VALID_MOLECULE,
                f"文件没有可解析的内容：{Path(req.path).name}",
            )
        return ParseOut(**_parse_out(report))


class DiagnoseFile:
    SPEC = CapabilitySpec(
        id="CAP-IMP-03",
        name="诊断统计",
        version="1.0.0",
        input_model=ParseReq,
        output_model=DiagnoseOut,
        side_effects="none",
        idempotent=True,
        test_ids=("TC-IMP-03-A",),
    )

    def run(self, req: ParseReq, ctx: CapContext) -> DiagnoseOut:
        report = parse_dataset(
            Path(req.path), column=req.column, encoding=req.encoding,
            limit=req.limit, ignore_blank=req.ignore_blank,
        )
        samples: dict[str, list[str]] = {}
        for rec in report.records:
            if rec.ok or not rec.error:
                continue
            bucket = samples.setdefault(rec.error, [])
            if len(bucket) < 20:
                bucket.append(rec.raw[:200])
        labels = {k: ERROR_LABELS.get(k, k) for k in report.error_hist}
        return DiagnoseOut(**_parse_out(report), labels=labels, samples=samples)


class RegisterDataset:
    SPEC = CapabilitySpec(
        id="CAP-IMP-04",
        name="登记数据集",
        version="1.0.0",
        input_model=RegisterReq,
        output_model=RegisterOut,
        preconditions=("project_exists",),
        error_codes=(str(ErrorCode.PROJECT_NOT_FOUND), str(ErrorCode.DB_WRITE_FAILED)),
        side_effects="db",
        idempotent=False,
        test_ids=("TC-IMP-04-A", "TC-IMP-04-B"),
    )

    def run(self, req: RegisterReq, ctx: CapContext) -> RegisterOut:
        project = ctx.store.get_project(req.project_id)
        if project is None:
            raise MBError(ErrorCode.PROJECT_NOT_FOUND, f"项目不存在：{req.project_id}")
        path = Path(req.path)
        report = parse_dataset(
            path, column=req.column, encoding=req.encoding,
            limit=req.limit, ignore_blank=req.ignore_blank, progress=ctx.progress,
        )
        existing = ctx.store.find_dataset_by_hash(req.project_id, report.sha256)
        if existing is not None:
            return RegisterOut(
                dataset_id=int(existing.dataset_id), duplicate=True,
                label=str(existing.label),
            )
        pipeline = _pipeline(ctx)
        role = DatasetRole(req.role if req.role in {"generated", "reference"} else "generated")
        dataset = Dataset(
            dataset_id=0,
            project_id=req.project_id,
            role=role,
            label=req.label or path.stem,
            path=path.resolve(),
            sha256=report.sha256,
            n_total=report.total,
            n_valid=report.n_valid,
            n_unique=report.n_unique,
            encoding=report.encoding,
            pipeline_id=pipeline.pipeline_id(),
        )
        dataset_id = ctx.store.add_dataset(req.project_id, dataset)
        return RegisterOut(dataset_id=dataset_id, duplicate=False, label=dataset.label)


class PreviewDataset:
    SPEC = CapabilitySpec(
        id="CAP-IMP-05",
        name="生成预览",
        version="1.0.0",
        input_model=PreviewReq,
        output_model=PreviewOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND),),
        side_effects="none",
        idempotent=True,
        test_ids=("TC-IMP-05-A",),
    )

    def run(self, req: PreviewReq, ctx: CapContext) -> PreviewOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        report = parse_dataset(Path(row.path), limit=req.limit)
        rows = [
            PreviewRow(line_no=r.line_no, raw=r.raw[:200], smiles=r.smiles,
                       ok=r.ok, error=r.error)
            for r in report.records[: req.limit]
        ]
        return PreviewOut(rows=rows, total=report.total)


class SaveUpload:
    SPEC = CapabilitySpec(
        id="CAP-IMP-08",
        name="保存上传文件",
        version="1.0.0",
        input_model=UploadReq,
        output_model=UploadOut,
        error_codes=(str(ErrorCode.FILE_TOO_LARGE), str(ErrorCode.IO_NOT_WRITABLE)),
        side_effects="file",
        idempotent=False,
        test_ids=("TC-IMP-08-A",),
    )

    def run(self, req: UploadReq, ctx: CapContext) -> UploadOut:
        payload = req.content.split(",", 1)[-1] if req.content.startswith("data:") else req.content
        try:
            data = base64.b64decode(payload, validate=False)
        except Exception as exc:  # noqa: BLE001
            raise MBError(ErrorCode.INVALID_INPUT, "上传内容无法解码", detail=str(exc)) from exc
        if len(data) > int(ctx.settings.max_upload_bytes):
            raise MBError(
                ErrorCode.FILE_TOO_LARGE,
                f"文件 {len(data) / 1024 / 1024:.1f} MB 超过 "
                f"{ctx.settings.max_upload_mb} MB 上限",
            )
        raw_name = Path(req.filename or "upload.txt").name
        safe = re.sub(r"[^\w.\-]", "_", raw_name).strip("._") or "upload.txt"
        out_dir = Path(ctx.settings.home) / "uploads"
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            path = out_dir / f"{stamp}_{safe}"
            path.write_bytes(data)
        except OSError as exc:
            raise MBError(
                ErrorCode.IO_NOT_WRITABLE, f"无法保存上传文件：{safe}", detail=str(exc)
            ) from exc
        return UploadOut(path=str(path), filename=safe, size=len(data))


class ListDatasets:
    SPEC = CapabilitySpec(
        id="CAP-IMP-07",
        name="列数据集",
        version="1.0.0",
        input_model=ListDatasetsReq,
        output_model=DatasetListOut,
        error_codes=(str(ErrorCode.PROJECT_NOT_FOUND),),
        side_effects="none",
        idempotent=True,
        test_ids=("TC-IMP-07-A",),
    )

    def run(self, req: ListDatasetsReq, ctx: CapContext) -> DatasetListOut:
        rows = ctx.store.list_datasets(req.project_id)
        return DatasetListOut(
            datasets=[
                DatasetItem(
                    dataset_id=int(r.id),
                    label=str(r.model_label),
                    role=str(r.role),
                    n_total=int(r.n_rows),
                    n_valid=int(r.n_valid),
                    n_unique=int(r.n_unique),
                    sha256=str(r.sha256),
                )
                for r in rows
            ]
        )


class SaveSubset:
    SPEC = CapabilitySpec(
        id="CAP-IMP-06",
        name="另存子集",
        version="1.0.0",
        input_model=SubsetReq,
        output_model=RegisterOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND), str(ErrorCode.IO_NOT_WRITABLE)),
        side_effects="db",
        idempotent=False,
        test_ids=("TC-IMP-06-A",),
    )

    def run(self, req: SubsetReq, ctx: CapContext) -> RegisterOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        report = parse_dataset(Path(row.path))
        picked = [r for r in report.records if r.line_no in set(req.indices)]
        out_dir = Path(ctx.settings.home) / "datasets"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{row.label}_{req.label}_{req.dataset_id}.csv"
        with out_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["smiles"])
            for rec in picked:
                if rec.smiles:
                    writer.writerow([rec.smiles])
        register = RegisterDataset()
        return register.run(
            RegisterReq(
                path=str(out_path), project_id=int(row.project_id),
                role="generated", label=f"{row.label}_{req.label}",
            ),
            ctx,
        )


class StandardizeOne:
    SPEC = CapabilitySpec(
        id="CAP-STD-01",
        name="规范化单分子",
        version="1.0.0",
        input_model=StdReq,
        output_model=StdOut,
        side_effects="none",
        idempotent=True,
        test_ids=("TC-STD-01-A",),
    )

    def run(self, req: StdReq, ctx: CapContext) -> StdOut:
        canonical = smiles_to_canonical(req.smiles, _pipeline(ctx))
        return StdOut(ok=canonical is not None, canonical=canonical)


class StandardizeBatch:
    SPEC = CapabilitySpec(
        id="CAP-STD-02",
        name="批量标准化",
        version="1.0.0",
        input_model=BatchStdReq,
        output_model=BatchStdOut,
        side_effects="none",
        idempotent=True,
        test_ids=("TC-STD-02-A",),
    )

    def run(self, req: BatchStdReq, ctx: CapContext) -> BatchStdOut:
        pipeline = _pipeline(ctx)
        out: list[str] = []
        failed = 0
        for smi in req.smiles[: req.limit]:
            canonical = smiles_to_canonical(smi, pipeline)
            if canonical is None:
                failed += 1
                continue
            out.append(canonical)
        return BatchStdOut(canonical=out, failed=failed)


class ValidatePipeline:
    SPEC = CapabilitySpec(
        id="CAP-STD-03",
        name="管线校验",
        version="1.0.0",
        input_model=PipelineReq,
        output_model=PipelineOut,
        side_effects="none",
        idempotent=True,
        test_ids=("TC-STD-03-A",),
    )

    def run(self, req: PipelineReq, ctx: CapContext) -> PipelineOut:
        pipeline = _pipeline(ctx, req)
        return PipelineOut(pipeline_id=pipeline.pipeline_id(), settings=pipeline.describe())
