"""MolBench —— 人工智能分子生成模型多维评测与基准对比软件。

只暴露版本号与顶层常量，避免包初始化时加载重依赖（rdkit / dash）。
"""

__version__ = "1.0.0"
APP_NAME = "MolBench"
APP_TITLE = "人工智能分子生成模型多维评测与基准对比软件"
APP_TITLE_FULL = f"{APP_TITLE}V1.0"
SCHEMA_VERSION = 1
