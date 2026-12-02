"""__main__.py —— 启动器：--check 自检、选端口、开浏览器、启动 Dash

职责：解析参数 → 装配配置与能力上下文 → 驱动 ``ui.app.build_app`` 并 ``run``。
依赖：dash（经 ui.app）、molbench.config、molbench.context（经 ui.app）。
对应：04 §3.4 环境自检、§5.1 T0-10、§11 F-01。
"""

from __future__ import annotations

import argparse
import json
import socket
import tempfile
import threading
import webbrowser
from pathlib import Path

from molbench import __version__
from molbench.config import AppSettings, load_settings


def resolve_settings(args: argparse.Namespace) -> AppSettings:
    """按命令行参数装配配置；默认数据目录不可写时回退到临时目录。

    沙箱或受限账户下 ``~/.molbench`` 可能不可写，此时启动器不应直接崩掉，
    而是改用系统临时目录并在控制台给出提示（数据仍在，位置变了）。

    Args:
        args: 已解析的命令行参数。

    Returns:
        生效的 ``AppSettings``。
    """
    overrides: dict[str, object] = {}
    if args.home:
        overrides["home"] = Path(args.home)
    if args.host:
        overrides["host"] = args.host
    settings = load_settings(overrides=overrides or None)
    if args.home:
        return settings
    try:
        settings.home.mkdir(parents=True, exist_ok=True)
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "molbench-home"
        print(f"提示：默认数据目录不可写，改用 {fallback}")
        settings = settings.model_copy(update={"home": fallback})
    return settings


def find_free_port(settings: AppSettings, preferred: int | None = None) -> int:
    """选一个可绑定端口：优先命令行指定，否则在配置区间里找空闲端口。

    Args:
        settings: 应用配置，提供 ``port_range`` 与 ``host``。
        preferred: 命令行显式指定的端口。

    Returns:
        可用端口号；区间全被占用时返回区间下界（由 Dash 报错提示）。
    """
    if preferred:
        return preferred
    low, high = settings.port_range
    for port in range(low, high + 1):
        with socket.socket() as probe:
            try:
                probe.bind((settings.host, port))
                return port
            except OSError:
                continue
    return low


def run_check(settings: AppSettings) -> int:
    """执行 CAP-SYS-01 环境自检，打印 JSON 报告。"""
    from molbench.context import AppContext

    context = AppContext.build(settings)
    try:
        report = context.caps.invoke("CAP-SYS-01", {}, context.cap_ctx)
    finally:
        context.close()
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report.get("ok") else 1


def build_parser() -> argparse.ArgumentParser:
    """命令行参数：与 ``python -m molbench --check`` 的验收命令保持一致。"""
    parser = argparse.ArgumentParser(
        prog="molbench", description=f"MolBench {__version__} Web 界面"
    )
    parser.add_argument("--home", help="数据目录，默认 ~/.molbench")
    parser.add_argument("--host", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, help="监听端口，默认自动选择")
    parser.add_argument("--check", action="store_true", help="只做环境自检后退出")
    parser.add_argument(
        "--no-browser", action="store_true", help="启动后不自动打开浏览器"
    )
    parser.add_argument("--debug", action="store_true", help="以调试模式启动")
    return parser


def main(argv: list[str] | None = None) -> int:
    """入口：``--check`` 走自检，否则起 Web 服务并打开浏览器。"""
    args = build_parser().parse_args(argv)
    settings = resolve_settings(args)

    if args.check:
        return run_check(settings)

    from molbench.ui.app import build_app

    port = find_free_port(settings, args.port)
    app = build_app(settings)
    url = f"http://{settings.host}:{port}/"
    print(f"MolBench {__version__} 已启动：{url}")
    print(f"数据目录：{settings.home}")
    if not args.no_browser and not args.debug:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        app.run(
            host=settings.host,
            port=port,
            debug=args.debug,
            dev_tools_hot_reload=args.debug,
        )
    except KeyboardInterrupt:
        print("已停止。")
    finally:
        context = getattr(app, "molbench_context", None)
        if context is not None:
            context.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
