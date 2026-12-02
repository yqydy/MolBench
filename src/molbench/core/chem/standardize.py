"""标准化管线：去盐、取最大片段、去同位素、中和、规范化。

依赖 rdkit。对应 02 §3.2。管线顺序固定（保证可复现），只暴露开关。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from rdkit import Chem, RDLogger
from rdkit.Chem.MolStandardize import rdMolStandardize

from molbench.config import PipelineSettings

RDLogger.DisableLog("rdApp.*")

_FRAGMENT_CHOOSER = rdMolStandardize.LargestFragmentChooser()
_UNCHARGER = rdMolStandardize.Uncharger()


def _strip_salts(mol: Chem.Mol) -> Chem.Mol:
    """去盐：保留最大片段（RDKit 2026 起不再提供 SaltRemover，用片段选择等价实现）。"""
    try:
        return _FRAGMENT_CHOOSER.choose(mol)
    except Exception:  # noqa: BLE001
        return mol


@dataclass(frozen=True)
class Pipeline:
    """标准化开关集合。``pipeline_id`` 是稳定短哈希，进入缓存键与 manifest。"""

    desalt: bool = True
    keep_largest: bool = True
    neutralize: bool = False
    strip_isotope: bool = False
    canonical_isomeric: bool = True

    def pipeline_id(self) -> str:
        raw = (
            f"{int(self.desalt)}{int(self.keep_largest)}"
            f"{int(self.neutralize)}{int(self.strip_isotope)}"
            f"{int(self.canonical_isomeric)}"
        )
        return hashlib.blake2s(raw.encode("utf-8"), digest_size=6).hexdigest()

    @classmethod
    def from_settings(cls, settings: PipelineSettings) -> Pipeline:
        return cls(
            desalt=settings.desalt,
            keep_largest=settings.keep_largest,
            neutralize=settings.neutralize,
            strip_isotope=settings.strip_isotope,
            canonical_isomeric=settings.canonical_isomeric,
        )

    def describe(self) -> dict[str, bool]:
        return {
            "desalt": self.desalt,
            "keep_largest": self.keep_largest,
            "neutralize": self.neutralize,
            "strip_isotope": self.strip_isotope,
            "canonical_isomeric": self.canonical_isomeric,
        }


def _strip_isotopes(mol: Chem.Mol) -> Chem.Mol:
    for atom in mol.GetAtoms():
        atom.SetIsotope(0)
    return mol


def canonicalize(mol: Chem.Mol, pipeline: Pipeline) -> Chem.Mol | None:
    """按固定顺序标准化；任何一步失败返回 None。"""
    if mol is None:
        return None
    try:
        work = Chem.Mol(mol)
        if pipeline.desalt:
            work = _strip_salts(work)
            if work is None or work.GetNumAtoms() == 0:
                return None
        if pipeline.keep_largest and len(Chem.GetMolFrags(work)) > 1:
            work = _FRAGMENT_CHOOSER.choose(work)
            if work is None or work.GetNumAtoms() == 0:
                return None
        if pipeline.strip_isotope:
            work = _strip_isotopes(work)
        if pipeline.neutralize:
            work = _UNCHARGER.uncharge(work)
        smi = Chem.MolToSmiles(work, isomericSmiles=pipeline.canonical_isomeric)
        if not smi:
            return None
        return Chem.MolFromSmiles(smi)
    except Exception:  # noqa: BLE001 - RDKit 各类异常统一降级为 None
        return None


def canonical_smiles(mol: Chem.Mol, pipeline: Pipeline) -> str | None:
    """返回规范化 SMILES；失败返回 None。"""
    std = canonicalize(mol, pipeline)
    if std is None:
        return None
    return Chem.MolToSmiles(std, isomericSmiles=pipeline.canonical_isomeric)


def smiles_to_canonical(smiles: str, pipeline: Pipeline) -> str | None:
    """原始串 → 规范化串，供单分子能力使用。"""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    return canonical_smiles(mol, pipeline)


def scaffold_smiles(mol: Chem.Mol) -> str:
    """Murcko 骨架；无环分子返回空串。"""
    try:
        return Chem.MolToSmiles(Chem.Scaffolds.MurckoScaffold.GetScaffoldForMol(mol))
    except Exception:  # noqa: BLE001
        return ""
