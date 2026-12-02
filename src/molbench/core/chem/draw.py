"""二维分子结构绘制：单分子 SVG 与网格 PNG。

依赖 rdkit。对应 02 §4.5 与 §5.3 的悬停卡需求。
"""

from __future__ import annotations

import base64
import io

from rdkit import Chem
from rdkit.Chem import Draw
from rdkit.Chem.Draw import rdMolDraw2D


def mol_svg(smiles: str, *, width: int = 260, height: int = 200) -> str:
    """返回单分子 SVG 字符串；无法解析时返回占位 SVG。"""
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is None:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
            f'height="{height}"><text x="12" y="{height // 2}" '
            'font-size="12" fill="#888">无法解析结构</text></svg>'
        )
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    opts = drawer.drawOptions()
    opts.clearBackground = True
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    return drawer.GetDrawingText()


def mol_png_bytes(smiles: str, *, size: int = 200) -> bytes:
    """单分子 PNG 字节，供报告与详情卡使用。"""
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is None:
        return b""
    image = Draw.MolToImage(mol, size=(size, size))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def mol_data_uri(smiles: str, *, size: int = 200) -> str:
    """内联 data URI，报告自包含时使用。"""
    data = mol_png_bytes(smiles, size=size)
    if not data:
        return ""
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def grid_png(
    smiles: list[str], *, cols: int = 5, cell: int = 200, max_mols: int = 50
) -> bytes:
    """分子网格图 PNG；超过 max_mols 截断。"""
    mols = [m for m in (Chem.MolFromSmiles(s) for s in smiles[:max_mols]) if m is not None]
    if not mols:
        return b""
    rows = (len(mols) + cols - 1) // cols
    image = Draw.MolsToGridImage(
        mols,
        molsPerRow=cols,
        subImgSize=(cell, cell),
        useSVG=False,
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    _ = rows
    return buffer.getvalue()
