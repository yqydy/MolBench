"""导出软著源代码材料 PDF（60 页、每页 ≥50 行、末页收在模块末尾）。

用法::

    python scripts/export_code_pdf.py --out output/artifacts/code-material.pdf

排版参数见 04 §9.1：A4、8pt 等宽、行距 10.5pt；取前 30 页 + 后 30 页，
并通过滑动末页起点保证最后一行正好是某个源文件的结尾。
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "molbench"

ORDER = [
    "core/errors.py", "core/types.py", "config.py",
    "core/chem/parse.py", "core/chem/standardize.py", "core/chem/fingerprint.py",
    "core/chem/descriptors.py", "core/chem/draw.py",
    "core/metrics/base.py", "core/metrics/registry.py", "core/metrics/context.py",
    "core/metrics/validity.py", "core/metrics/uniqueness.py",
    "core/metrics/novelty.py", "core/metrics/diversity.py",
    "core/metrics/similarity.py", "core/metrics/properties.py",
    "core/metrics/filters.py", "core/metrics/fcd.py",
    "core/reduce/embed.py", "core/stats/bootstrap.py", "core/stats/significance.py",
    "capabilities/base.py", "capabilities/registry.py", "capabilities/system.py",
    "capabilities/imp.py", "capabilities/metric.py", "capabilities/space.py",
    "capabilities/compare.py", "capabilities/report.py",
    "services/store.py", "services/cache.py", "services/jobs.py", "services/resolver.py",
    "ui/theme.py", "ui/styles.py", "ui/common.py", "ui/layout.py",
    "ui/pages/guide.py",
    "ui/pages/import_page.py", "ui/pages/metrics_page.py", "ui/pages/space_page.py",
    "ui/pages/compare_page.py", "ui/pages/detail_page.py", "ui/pages/report_page.py",
    "ui/app.py", "context.py", "cli.py", "__main__.py",
]

MAX_COLS = 100
HALF_PAGES = 30


def load_stream() -> tuple[list[tuple[str, str]], list[int], int]:
    """返回 (行流, 各文件起始下标, 源文件数)。"""
    stream: list[tuple[str, str]] = []
    starts: list[int] = []
    count = 0
    for rel in ORDER:
        path = SRC / rel
        if not path.exists():
            continue
        count += 1
        starts.append(len(stream))
        prev_blank = False
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.rstrip().replace("\t", "    ")[:MAX_COLS]
            if not text.strip():
                if prev_blank:
                    continue  # 连续空行压成一行，提高每页有效行密度
                prev_blank = True
            else:
                prev_blank = False
            stream.append((f"src/molbench/{rel}", text))
    return stream, starts, count


def choose_layout(stream, starts) -> tuple[int, int]:
    """挑选 (每页行数, 末段起始下标)。

    末段固定 30 页且收在代码流末尾（即最后一个文件的最后一行），因此
    "末页为完整模块结尾" 自动成立；只需保证每页非空行 ≥50。
    """
    end = len(stream)
    for lpp in (66, 64, 62, 60, 68, 58, 70, 56):
        start = end - HALF_PAGES * lpp
        if start <= 0:
            continue
        ok = True
        for offset in range(0, HALF_PAGES * lpp, lpp):
            block = [text for _f, text in stream[start + offset : start + offset + lpp]]
            if sum(1 for line in block if line.strip()) < 50:
                ok = False
                break
        if ok:
            return lpp, start
    return 66, max(0, end - HALF_PAGES * 66)


def chunk(stream, start: int, lpp: int, limit: int | None = None) -> list[dict]:
    pages = []
    cursor = start
    while cursor < len(stream) and (limit is None or len(pages) < limit):
        part = stream[cursor : cursor + lpp]
        pages.append(
            {
                "file": part[0][0],
                "lines": [text for _f, text in part],
                "from": cursor + 1,
            }
        )
        cursor += lpp
    return pages


def non_empty(lines: list[str]) -> int:
    return sum(1 for line in lines if line.strip())


CODE_FONTS = ["Consolas", "Microsoft YaHei", "DejaVu Sans"]


def render(page: dict, index: int, total: int, pdf: PdfPages) -> None:
    fig = plt.figure(figsize=(8.27, 11.69))
    fig.patch.set_facecolor("white")
    fig.text(0.06, 0.975, "人工智能分子生成模型多维评测与基准对比软件V1.0",
             fontsize=7.5, family=["Microsoft YaHei", "DejaVu Sans"])
    fig.text(0.94, 0.975, f"第 {index} / {total} 页", fontsize=7.5, ha="right",
             family=["Microsoft YaHei", "DejaVu Sans"])
    step = 10.5 / (11.69 * 72)
    y = 0.962 - step
    fig.text(0.06, 0.962, page["file"], fontsize=7, color="#555555", family=CODE_FONTS)
    y -= step * 0.6
    for line in page["lines"]:
        if y < 0.02:
            break
        fig.text(0.06, y, line if line else " ", family=CODE_FONTS, fontsize=8,
                 va="top", color="#111111")
        y -= step
    pdf.savefig(fig)
    plt.close(fig)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out", default=str(ROOT / "output" / "artifacts" / "code-material.pdf")
    )
    args = parser.parse_args()

    stream, starts, file_count = load_stream()
    lpp, tail_start = choose_layout(stream, starts)
    head = chunk(stream, 0, lpp, HALF_PAGES)
    tail = chunk(stream, tail_start, lpp)
    material = head + tail[-HALF_PAGES:] if len(head) >= HALF_PAGES else head + tail

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(out) as pdf:
        for idx, page in enumerate(material, start=1):
            render(page, idx, len(material), pdf)

    counts = [non_empty(p["lines"]) for p in material]
    short = [i + 1 for i, c in enumerate(counts) if c < 50]
    last = material[-1]
    ends_clean = last["from"] + len(last["lines"]) - 1 == len(stream)

    print(f"源文件 {file_count} 个，代码 {len(stream)} 行")
    print(f"每页 {lpp} 行，导出 {len(material)} 页 -> {out}")
    print(f"每页非空行：最少 {min(counts)}，平均 {sum(counts) // len(counts)}")
    print(f"末页收在文件末尾：{ends_clean}")
    if short:
        print(f"警告：非空行 <50 的页：{short[:10]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
