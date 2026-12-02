"""输入解析：编码探测、逐行分类、无效样本归因。

依赖 rdkit（解析）与标准库（csv / hashlib）。对应 02 §3.1。
归因不依赖 RDKit 的日志输出（C++ 层写 stderr，不可靠），改用确定性规则判定。
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from rdkit import Chem, RDLogger

from molbench.core.errors import ErrorCode, MBError
from molbench.core.types import ProgressFn, Record, noop_progress

RDLogger.DisableLog("rdApp.*")

MAX_LINE_CHARS = 1000
SLOW_PARSE_MS = 50.0
SLOW_ALERT_COUNT = 10

EMPTY = "EMPTY"
TOO_LONG = "TOO_LONG"
PLACEHOLDER = "PLACEHOLDER"
UNCLOSED_RING = "UNCLOSED_RING"
BAD_ELEMENT = "BAD_ELEMENT"
VALENCE = "VALENCE"
SYNTAX = "SYNTAX"
AROMATIC = "AROMATIC"
UNKNOWN = "UNKNOWN"

ERROR_LABELS: dict[str, str] = {
    EMPTY: "空行",
    TOO_LONG: "超长串",
    PLACEHOLDER: "占位符",
    UNCLOSED_RING: "环未闭合",
    BAD_ELEMENT: "非法元素符号",
    VALENCE: "价态不合法",
    SYNTAX: "语法错误",
    AROMATIC: "芳香性解析失败",
    UNKNOWN: "未分类错误",
}

_PLACEHOLDER_RE = re.compile(r"^(<unk>|n/?a|null|none|nan|\.|-)$", re.IGNORECASE)
_ELEMENT_RE = re.compile(r"(?<![a-z])([A-Z][a-z]?)")
_RING_RE = re.compile(r"%\d{2}|\d")

_ELEMENTS = {
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si",
    "P", "S", "Cl", "Ar", "K", "Ca", "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni",
    "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr", "Nb",
    "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe",
    "Cs", "Ba", "La", "Ce", "Pr", "Nd", "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho",
    "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np",
    "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm", "Md", "No", "Lr", "Rf", "Db", "Sg",
    "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og", "D",
    "T",
}

_ENCODING_CANDIDATES = ("utf-8", "gb18030", "latin-1")
_HEADER_HINTS = ("smiles", "smi", "mol", "structure", "canonical")


@dataclass(frozen=True)
class ParseReport:
    """一次解析的完整结果。records 为轻量记录，不含分子对象。"""

    path: Path
    sha256: str
    encoding: str
    header_skipped: bool
    total: int
    n_valid: int
    n_unique: int
    n_blank: int
    records: tuple[Record, ...]
    error_hist: dict[str, int] = field(default_factory=dict)
    slow_lines: tuple[int, ...] = ()


def detect_encoding(path: Path) -> str:
    """按 BOM → utf-8 → gb18030 → latin-1 顺序探测。"""
    path = Path(path)
    try:
        head = path.open("rb").read(65536)
    except OSError as exc:
        raise MBError(
            ErrorCode.INVALID_INPUT, f"文件无法读取：{path.name}", detail=str(exc)
        ) from exc
    if head.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise MBError(ErrorCode.ENCODING_UNKNOWN, "不支持 UTF-16 编码，请另存为 UTF-8")
    for enc in _ENCODING_CANDIDATES:
        try:
            head.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def _has_bad_element(smiles: str) -> bool:
    return any(token not in _ELEMENTS for token in _ELEMENT_RE.findall(smiles))


def _ring_unbalanced(smiles: str) -> bool:
    digits = [d for d in _RING_RE.findall(smiles) if d != "0"]
    if not digits:
        return False
    counts: dict[str, int] = {}
    for token in digits:
        counts[token] = counts.get(token, 0) + 1
    return any(v % 2 for v in counts.values())


def classify_error(smiles: str) -> str:
    """在 RDKit 解析失败后，按确定性规则给出归因。"""
    if _has_bad_element(smiles):
        return BAD_ELEMENT
    if _ring_unbalanced(smiles):
        return UNCLOSED_RING
    return SYNTAX


def _sanitize_failure(smiles: str) -> str | None:
    """MolFromSmiles(sanitize=False) 成功但 sanitize 失败时返回归因码。"""
    mol = Chem.MolFromSmiles(smiles, sanitize=False)
    if mol is None:
        return None
    try:
        Chem.SanitizeMol(mol)
    except Exception as exc:  # noqa: BLE001 - RDKit 抛裸异常
        text = str(exc).lower()
        if "valence" in text:
            return VALENCE
        if "kekul" in text or "aromatic" in text:
            return AROMATIC
        return UNKNOWN
    return None


def parse_smiles(smiles: str) -> tuple[bool, str | None, str | None]:
    """解析单个 SMILES。

    Returns:
        (是否成功, 归因码, 细节)。成功时归因码为 None。
    """
    try:
        mol = Chem.MolFromSmiles(smiles)
    except Exception as exc:  # noqa: BLE001
        return False, classify_error(smiles), str(exc)[:200]
    if mol is None:
        code = _sanitize_failure(smiles) or classify_error(smiles)
        return False, code, None
    return True, None, None


def _classify_line(line: str) -> tuple[str, str | None]:
    """空行 / 超长 / 占位符的前置判定，返回 (归因码, 空串或 None)。"""
    if not line.strip():
        return EMPTY, None
    if len(line) > MAX_LINE_CHARS:
        return TOO_LONG, None
    if _PLACEHOLDER_RE.match(line.strip()):
        return PLACEHOLDER, None
    return "", line.strip()


def _read_rows(
    path: Path, encoding: str, column: str | None
) -> tuple[list[str], bool, int]:
    """读出行列表，返回 (行, 是否跳过表头, 表头行号)。"""
    text = path.read_text(encoding=encoding, errors="replace")
    suffix = path.suffix.lower()
    if suffix not in {".csv", ".tsv"}:
        return text.splitlines(), False, -1

    sample = text[:8192]
    delimiter = "\t" if suffix == ".tsv" else ","
    if suffix == ".csv" and sample.count(";") > sample.count(","):
        delimiter = ";"
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [r for r in reader if r]
    if not rows:
        return [], False, -1

    header = [c.strip() for c in rows[0]]
    lowered = [c.lower() for c in header]
    looks_header = any(any(h in c for h in _HEADER_HINTS) for c in lowered)
    index = 0
    if column:
        if column.isdigit():
            index = int(column)
        elif column.strip().lower() in lowered:
            index = lowered.index(column.strip().lower())

    body = rows[1:] if looks_header else rows
    values: list[str] = []
    for row in body:
        values.append(row[index] if index < len(row) else "")
    return values, looks_header, (0 if looks_header else -1)


def parse_dataset(
    path: Path,
    *,
    column: str | None = None,
    encoding: str | None = None,
    limit: int | None = None,
    progress: ProgressFn = noop_progress,
    ignore_blank: bool = False,
) -> ParseReport:
    """解析数据文件，产出带归因的轻量记录表。

    Args:
        path: 文件路径。
        column: CSV 取列（列名或列号），None 表示首列。
        encoding: 指定编码；None 则自动探测。
        limit: 最多读取行数，None 表示全部。
        progress: 进度回调。
        ignore_blank: True 时空行不计入 total。

    Raises:
        MBError: 文件不可读（MB-1005）或编码不可识别（MB-1002）。
    """
    path = Path(path)
    if not path.exists():
        raise MBError(ErrorCode.INVALID_INPUT, f"文件不存在：{path.name}")
    raw_bytes = path.read_bytes()
    digest = hashlib.sha256(raw_bytes).hexdigest()
    enc = encoding or detect_encoding(path)
    try:
        lines, header_skipped, _ = _read_rows(path, enc, column)
    except (UnicodeDecodeError, OSError) as exc:
        raise MBError(
            ErrorCode.ENCODING_UNKNOWN, f"无法按 {enc} 解码文件", detail=str(exc)
        ) from exc

    if limit is not None and limit > 0:
        lines = lines[:limit]

    records: list[Record] = []
    hist: dict[str, int] = {}
    valid_smiles: set[str] = set()
    slow: list[int] = []
    blank = 0
    total_steps = max(len(lines), 1)

    for idx, line in enumerate(lines, start=1):
        started = time.perf_counter()
        code, payload = _classify_line(line)
        if code == EMPTY:
            blank += 1
            if ignore_blank:
                continue
            records.append(Record(line_no=idx, raw=line, smiles=None, ok=False, error=EMPTY))
            hist[EMPTY] = hist.get(EMPTY, 0) + 1
            continue
        if code:
            records.append(
                Record(line_no=idx, raw=line, smiles=None, ok=False, error=code)
            )
            hist[code] = hist.get(code, 0) + 1
            continue

        assert payload is not None
        ok, err, detail = parse_smiles(payload)
        records.append(
            Record(line_no=idx, raw=line, smiles=payload if ok else None, ok=ok,
                   error=err, detail=detail)
        )
        if ok:
            valid_smiles.add(payload)
        else:
            hist[err or UNKNOWN] = hist.get(err or UNKNOWN, 0) + 1
        elapsed_ms = (time.perf_counter() - started) * 1000
        if elapsed_ms > SLOW_PARSE_MS:
            slow.append(idx)
        if idx % 500 == 0:
            progress("解析输入", idx / total_steps)

    progress("解析输入", 1.0)
    return ParseReport(
        path=path,
        sha256=digest,
        encoding=enc,
        header_skipped=header_skipped,
        total=len(records),
        n_valid=sum(1 for r in records if r.ok),
        n_unique=len(valid_smiles),
        n_blank=blank,
        records=tuple(records),
        error_hist=hist,
        slow_lines=tuple(slow),
    )
