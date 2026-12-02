# MolBench

**人工智能分子生成模型多维评测与基准对比软件 V1.0**

把多个分子生成模型的输出文件（SMILES）变成可横向比较、可复算、可出报告的一组标准化指标与图表。
软件不训练也不生成分子，只做评测：解析 → 标准化 → 指纹 → 指标 → 统计检验 → 报告归档。

## 功能

| 模块 | 能力 |
| --- | --- |
| 数据导入 | 编码探测、列映射、七类无效归因、重复检测、预览、子集另存 |
| 指标计算 | 18 项指标（有效性/唯一性/新颖性/骨架新颖性/IntDiv/SNN/Frag/Scaf/FCD/QED/SA/Lipinski/PAINS/KL/Wasserstein 等） |
| 化学空间 | UMAP / t-SNE / PCA 降维、抽稀渲染、单分子结构 |
| 多模型对比 | 可比性检查、等量抽样、归一化矩阵、显著性矩阵、结论生成 |
| 报告档案 | 自包含 HTML、Excel 多表、PNG 图表、zip 打包、历史批次 |

## 安装

```powershell
cd projects/molbench
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r requirements.lock
pip install -e ".[dev]"
```

需要 FCD（可选，需 ChemNet 权重）：`pip install -e ".[fcd]"`。

## 运行

```powershell
python -m molbench --check          # 环境自检
python -m molbench                  # 启动界面（默认 127.0.0.1:8050）
python -m molbench --port 8057      # 指定端口
```

## 命令行

```powershell
python -m molbench.cli list-caps                       # 列出 45 项原子能力
python -m molbench.cli cap CAP-MET-06 --payload '{"key":"validity"}'
python -m molbench.cli demo --input data/molbench/samples/model_a_good.txt \
    --ref data/molbench/samples/ref.txt --report
```

## 架构

```text
ui/            页面与回调（只调能力，不碰 rdkit）
capabilities/  45 项原子能力：一个 SPEC + 一个 run()，可 CLI 单独调用
core/          纯计算：解析、标准化、指纹、指标、降维、统计
services/      基础设施：SQLite（单写者）、缓存、任务池、报告、导出
```

分层契约由 `import-linter` 保证（L1–L7）；能力清单与测试用例的对应关系见
`docs/capabilities.csv` 与 `tests/tc_table.py`。

## 测试与验收

```powershell
pytest -q                                    # 全部用例
pytest --cov=molbench --cov-report=term-missing
python scripts/check_capabilities.py          # K1–K3：能力清单/粒度/用例对应
python scripts/make_samples.py --n 400        # 生成示例数据
```

## 目录

```text
src/molbench/       应用代码
tests/              测试（含 tc_table 能力-用例对照表）
scripts/            样例数据生成、能力校验、代码材料导出
data/molbench/      示例数据
docs/               能力清单
```

## 已知限制

- FCD 需要自备 ChemNet 权重与 torch，缺省时该指标显示“未启用”，不影响其余 17 项。
- 不支持 SDF / 三维构象类指标（V1.1 规划）。
- 只支持 Chromium 内核浏览器。