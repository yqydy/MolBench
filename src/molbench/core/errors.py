"""错误码与统一异常。

设计要点：
- 每个错误码对应一句用户可读提示和一个建议动作（见 02 §7.1）。
- 异常消息面向用户，堆栈只进日志；调用方不得把 ``str(exc)`` 直接拼进技术日志。
"""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    """全部错误码。前缀 MB 为软件代号，四段数字见 02 §7.1。"""

    # 输入类
    FILE_TOO_LARGE = "MB-1001"
    ENCODING_UNKNOWN = "MB-1002"
    NO_VALID_MOLECULE = "MB-1003"
    REFERENCE_MISSING = "MB-1004"
    INVALID_INPUT = "MB-1005"

    # 计算类
    METRIC_FAILED = "MB-2001"
    WEIGHTS_MISSING = "MB-2002"
    SMALL_SAMPLE = "MB-2003"
    FCD_UNAVAILABLE = "MB-2004"

    # 任务类
    JOB_CANCELLED = "MB-3001"
    JOB_DUPLICATE = "MB-3002"
    JOB_STATE = "MB-3003"
    JOB_NOT_FOUND = "MB-3004"

    # 存储与导出类
    IO_NOT_WRITABLE = "MB-4001"
    REPORT_RENDER_FAILED = "MB-4002"
    EXPORT_FAILED = "MB-4003"
    DB_WRITE_FAILED = "MB-4004"

    # 环境与契约类
    ENV_INCOMPATIBLE = "MB-5001"
    CONTRACT_VIOLATION = "MB-5002"
    DUPLICATE_DATASET = "MB-5003"
    CAPABILITY_NOT_FOUND = "MB-5004"
    DATASET_NOT_FOUND = "MB-5005"
    PROJECT_NOT_FOUND = "MB-5006"


_HINTS: dict[ErrorCode, str] = {
    ErrorCode.FILE_TOO_LARGE: "请拆分文件后重试，或调大 max_upload_mb 配置",
    ErrorCode.ENCODING_UNKNOWN: "请将文件另存为 UTF-8 后重试",
    ErrorCode.NO_VALID_MOLECULE: "请确认文件内容为 SMILES，每行一个",
    ErrorCode.REFERENCE_MISSING: "请在数据导入页绑定参考集",
    ErrorCode.INVALID_INPUT: "请检查参数取值范围",
    ErrorCode.METRIC_FAILED: "可仅重算该指标，其余结果不受影响",
    ErrorCode.WEIGHTS_MISSING: "请将 chemnet.pt 放入 weights 目录后重启",
    ErrorCode.SMALL_SAMPLE: "增大样本量可让结果更稳定",
    ErrorCode.FCD_UNAVAILABLE: "安装 fcd 组件后可用",
    ErrorCode.JOB_CANCELLED: "可重新提交任务",
    ErrorCode.JOB_DUPLICATE: "等待当前任务结束后再提交",
    ErrorCode.JOB_STATE: "刷新页面后重试",
    ErrorCode.JOB_NOT_FOUND: "任务可能已过期，请重新提交",
    ErrorCode.IO_NOT_WRITABLE: "请更换输出目录",
    ErrorCode.REPORT_RENDER_FAILED: "检查模板与图表数据是否完整",
    ErrorCode.EXPORT_FAILED: "检查磁盘空间与文件占用",
    ErrorCode.DB_WRITE_FAILED: "检查磁盘空间；如持续出现请重建档案库",
    ErrorCode.ENV_INCOMPATIBLE: "按 README 重新创建环境",
    ErrorCode.CONTRACT_VIOLATION: "这是软件内部错误，请提交日志",
    ErrorCode.DUPLICATE_DATASET: "可选择覆盖或保留两份",
    ErrorCode.CAPABILITY_NOT_FOUND: "检查能力 ID 是否拼写正确",
    ErrorCode.DATASET_NOT_FOUND: "请重新导入数据",
    ErrorCode.PROJECT_NOT_FOUND: "请先新建项目",
}


class MBError(Exception):
    """统一业务异常。

    Args:
        code: 错误码。
        message: 面向用户的一句话说明（不含类名、不含堆栈）。
        hint: 建议动作，缺省时取错误码内置提示。
        detail: 仅进日志的技术细节。
    """

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        hint: str | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint or _HINTS.get(code, "")
        self.detail = detail

    def user_text(self) -> str:
        """拼成"发生了什么 + 怎么办"的一行提示。"""
        return f"{self.message}；{self.hint}" if self.hint else self.message

    def __str__(self) -> str:  # pragma: no cover - 仅用于日志
        return f"[{self.code}] {self.message}"

    def to_dict(self) -> dict[str, str]:
        return {"code": str(self.code), "message": self.message, "hint": self.hint}
