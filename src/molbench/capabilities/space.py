"""降维与可视化域能力（CAP-RED-01~03、CAP-VIS-01~03）。"""

from __future__ import annotations

import base64
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from molbench.capabilities.base import CapContext
from molbench.capabilities.metric import _prepare
from molbench.core.chem.descriptors import physical_properties
from molbench.core.chem.draw import grid_png, mol_svg
from molbench.core.chem.parse import parse_dataset
from molbench.core.errors import ErrorCode, MBError
from molbench.core.reduce.embed import EmbedSpec, embed, thin_points
from molbench.core.types import CapabilitySpec


class EmbedReq(BaseModel):
    dataset_id: int
    method: str = "umap"
    n_neighbors: int = 15
    min_dist: float = 0.1
    perplexity: float = 30.0
    seed: int = 42


class EmbedOut(BaseModel):
    coords: list[list[float]]
    n: int
    method: str
    cached: bool = False


class ThinReq(BaseModel):
    coords: list[list[float]]
    max_points: int = 20000


class ThinOut(BaseModel):
    points: list[list[float]]
    total: int
    thinned: bool


class MolReq(BaseModel):
    dataset_id: int
    line_no: int


class SvgOut(BaseModel):
    svg: str
    smiles: str | None


class GridReq(BaseModel):
    dataset_id: int
    indices: list[int] = Field(default_factory=list)
    cols: int = 5


class GridOut(BaseModel):
    png_base64: str
    count: int


class CardOut(BaseModel):
    smiles: str | None
    svg: str
    props: dict[str, float] = Field(default_factory=dict)


def _spec_of(req: EmbedReq) -> EmbedSpec:
    return EmbedSpec(
        method=req.method, n_neighbors=req.n_neighbors,
        min_dist=req.min_dist, perplexity=req.perplexity, seed=req.seed,
    )


def _cache_key(dataset_row, spec: EmbedSpec) -> str:
    import hashlib

    raw = f"{dataset_row.sha256}:{spec.key()}"
    return "embed:" + hashlib.sha256(raw.encode()).hexdigest()[:16]


class ComputeEmbedding:
    SPEC = CapabilitySpec(
        id="CAP-RED-01", name="计算嵌入", version="1.0.0",
        input_model=EmbedReq, output_model=EmbedOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND),),
        side_effects="cache", idempotent=True, test_ids=("TC-RED-01-A",),
    )

    def run(self, req: EmbedReq, ctx: CapContext) -> EmbedOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        spec = _spec_of(req)
        key = _cache_key(row, spec)
        cached = ctx.cache.get(key)
        if cached is not None:
            return EmbedOut(coords=cached, n=len(cached), method=spec.method, cached=True)
        mc = _prepare(ctx, req.dataset_id, None)
        if mc.fp is None or mc.fp.shape[0] == 0:
            raise MBError(ErrorCode.INVALID_INPUT, "没有可用于降维的分子")
        coords = embed(mc.fp, spec)
        payload = coords.round(6).tolist()
        ctx.cache.set(key, payload)
        return EmbedOut(coords=payload, n=len(payload), method=spec.method, cached=False)


class ReadCachedEmbedding:
    SPEC = CapabilitySpec(
        id="CAP-RED-02", name="读取缓存嵌入", version="1.0.0",
        input_model=EmbedReq, output_model=EmbedOut,
        side_effects="none", idempotent=True, test_ids=("TC-RED-02-A",),
    )

    def run(self, req: EmbedReq, ctx: CapContext) -> EmbedOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        cached = ctx.cache.get(_cache_key(row, _spec_of(req)))
        coords = cached or []
        return EmbedOut(coords=coords, n=len(coords), method=req.method, cached=bool(cached))


class ThinPoints:
    SPEC = CapabilitySpec(
        id="CAP-RED-03", name="抽稀渲染", version="1.0.0",
        input_model=ThinReq, output_model=ThinOut,
        side_effects="none", idempotent=True, test_ids=("TC-RED-03-A",),
    )

    def run(self, req: ThinReq, ctx: CapContext) -> ThinOut:
        arr = np.asarray(req.coords, dtype=np.float32)
        if arr.size == 0:
            return ThinOut(points=[], total=0, thinned=False)
        kept, total, thinned = thin_points(arr, req.max_points)
        return ThinOut(points=kept.tolist(), total=total, thinned=thinned)


class MoleculeSvg:
    SPEC = CapabilitySpec(
        id="CAP-VIS-01", name="单分子 SVG", version="1.0.0",
        input_model=MolReq, output_model=SvgOut,
        error_codes=(str(ErrorCode.DATASET_NOT_FOUND), str(ErrorCode.INVALID_INPUT)),
        side_effects="cache", idempotent=True, test_ids=("TC-VIS-01-A", "TC-VIS-01-B"),
    )

    def run(self, req: MolReq, ctx: CapContext) -> SvgOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        report = parse_dataset(Path(row.path))
        for rec in report.records:
            if rec.line_no == req.line_no:
                return SvgOut(svg=mol_svg(rec.smiles or ""), smiles=rec.smiles)
        raise MBError(ErrorCode.INVALID_INPUT, f"行号越界：{req.line_no}")


class MoleculeGrid:
    SPEC = CapabilitySpec(
        id="CAP-VIS-02", name="分子网格图", version="1.0.0",
        input_model=GridReq, output_model=GridOut,
        side_effects="none", idempotent=True, test_ids=("TC-VIS-02-A",),
    )

    def run(self, req: GridReq, ctx: CapContext) -> GridOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        report = parse_dataset(Path(row.path))
        wanted = set(req.indices) if req.indices else None
        smiles = [r.smiles for r in report.records
                  if r.ok and r.smiles and (wanted is None or r.line_no in wanted)]
        data = grid_png(smiles, cols=req.cols)
        if not data:
            raise MBError(ErrorCode.INVALID_INPUT, "没有可绘制的分子")
        return GridOut(png_base64=base64.b64encode(data).decode("ascii"), count=len(smiles))


class HoverCard:
    SPEC = CapabilitySpec(
        id="CAP-VIS-03", name="悬停卡组装", version="1.0.0",
        input_model=MolReq, output_model=CardOut,
        side_effects="none", idempotent=True, test_ids=("TC-VIS-03-A",),
    )

    def run(self, req: MolReq, ctx: CapContext) -> CardOut:
        row = ctx.store.get_dataset(req.dataset_id)
        if row is None:
            raise MBError(ErrorCode.DATASET_NOT_FOUND, f"数据集不存在：{req.dataset_id}")
        report = parse_dataset(Path(row.path))
        for rec in report.records:
            if rec.line_no != req.line_no:
                continue
            if not rec.smiles:
                return CardOut(smiles=None, svg=mol_svg(""), props={})
            props = physical_properties(rec.smiles) or {}
            return CardOut(smiles=rec.smiles, svg=mol_svg(rec.smiles), props=props)
        raise MBError(ErrorCode.INVALID_INPUT, f"行号越界：{req.line_no}")
