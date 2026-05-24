"""MiniQMT 进程重启与自动登录恢复流程。

恢复步骤：
1. 若旧进程残留，``taskkill`` 强杀
2. ``subprocess.Popen`` 启动 MiniQMT，等待窗口渲染
3. 调用 ``scripts/auto_login.py`` 完成自动登录
4. 调用 ``probe_xtdata`` 验证 xtdata 恢复

设计要点：
- 全程 await + ``run_in_executor`` 把阻塞调用扔给线程池
- 全局 ``_recovery_lock`` 保证同一时刻只跑一次恢复，避免重入
- 密码通过环境变量传给 auto_login.py 子进程，不出现在 argv/进程列表
- 不集成飞书等通知，关键节点用 logger.info 输出便于外部 watchdog 监控
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

from ..config import Settings
from .probe import is_process_running, probe_xtdata

logger = logging.getLogger("qmt_bridge")

# 全局恢复锁，防止 /restart-miniqmt 被并发触发导致重入
_recovery_lock = asyncio.Lock()


@dataclass
class RecoveryReport:
    """重启流程报告。

    success 为 True 表示重启后 xtdata 基础调用与数据新鲜度都通过。
    无论成功失败，steps 都记录每一步的结果，便于排错。
    """

    success: bool
    steps: list[str] = field(default_factory=list)
    xtdata_basic: bool = False
    xtdata_latest_data: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ── 子工具 ──────────────────────────────────────────────────────


def _default_login_script() -> Path:
    """返回包内默认的 auto_login.py 路径（项目根目录下 scripts/）。"""
    # health/recovery.py -> server -> qmt_bridge -> src -> 项目根
    return Path(__file__).resolve().parents[4] / "scripts" / "auto_login.py"


def _taskkill(process_name: str) -> None:
    """同步：调用 Windows taskkill 强杀进程。"""
    if sys.platform != "win32":
        logger.info("非 Windows 平台，跳过 taskkill")
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/IM", process_name],
            capture_output=True,
            timeout=15,
        )
    except Exception as exc:
        logger.warning("taskkill %s 失败: %s", process_name, exc)


def _start_miniqmt(exe_path: str) -> None:
    """同步：启动 MiniQMT 子进程（不等待退出）。"""
    cwd = os.path.dirname(exe_path) or None
    subprocess.Popen([exe_path], cwd=cwd)


def _run_login_script_sync(
    script: Path,
    python_exe: str,
    window_title: str,
    button_y_ratio: float,
    retry: int,
    password: str,
    timeout: int,
) -> tuple[int, str, str]:
    """同步：以子进程运行 auto_login.py，密码走环境变量。

    Returns:
        (returncode, stdout, stderr) 元组。
    """
    env = {**os.environ, "QMT_BRIDGE_QMT_PASSWORD": password}
    cmd = [
        python_exe,
        str(script),
        "--window-title", window_title,
        "--button-y-ratio", f"{button_y_ratio}",
        "--retry", str(retry),
    ]
    result = subprocess.run(
        cmd,
        cwd=str(script.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
    )
    return result.returncode, result.stdout or "", result.stderr or ""


# ── 主流程 ──────────────────────────────────────────────────────


async def _run_blocking(func, *args, timeout: float | None = None):
    loop = asyncio.get_running_loop()
    coro = loop.run_in_executor(None, partial(func, *args))
    if timeout is None:
        return await coro
    return await asyncio.wait_for(coro, timeout=timeout)


async def restart_miniqmt(settings: Settings) -> RecoveryReport:
    """执行一次完整的 MiniQMT 重启与自动登录流程。

    Args:
        settings: 应用配置；至少要求 ``mini_qmt_exe`` 已配置。

    Returns:
        RecoveryReport：含 success/steps/xtdata 探测结果/error。
    """
    if not settings.mini_qmt_exe:
        return RecoveryReport(
            success=False,
            steps=[],
            error="QMT_BRIDGE_MINI_QMT_EXE 未配置",
        )
    if not os.path.exists(settings.mini_qmt_exe):
        return RecoveryReport(
            success=False,
            steps=[],
            error=f"MiniQMT 可执行文件不存在: {settings.mini_qmt_exe}",
        )

    async with _recovery_lock:
        report = RecoveryReport(success=False)
        logger.info("=== 开始重启 MiniQMT ===")

        # 1. 若旧进程仍在，先 taskkill
        process_name = settings.mini_qmt_process_name
        alive = await _run_blocking(is_process_running, process_name, timeout=15)
        if alive:
            logger.info("检测到残留 %s 进程，正在终止", process_name)
            await _run_blocking(_taskkill, process_name, timeout=20)
            await asyncio.sleep(2)
            report.steps.append(f"killed existing process: {process_name}")
        else:
            report.steps.append(f"no existing process: {process_name}")

        # 2. 启动 MiniQMT
        logger.info("启动 MiniQMT: %s", settings.mini_qmt_exe)
        try:
            await _run_blocking(_start_miniqmt, settings.mini_qmt_exe, timeout=15)
        except Exception as exc:
            logger.exception("启动 MiniQMT 失败")
            report.error = f"启动 MiniQMT 失败: {exc}"
            report.steps.append(report.error)
            return report
        report.steps.append("started MiniQMT")
        await asyncio.sleep(settings.qmt_startup_wait)

        # 3. 运行登录脚本（可选）
        if not settings.qmt_password:
            logger.warning("未配置 QMT_BRIDGE_QMT_PASSWORD，跳过自动登录")
            report.steps.append("skipped login: no password configured")
        else:
            script = (
                Path(settings.qmt_login_script)
                if settings.qmt_login_script
                else _default_login_script()
            )
            if not script.exists():
                report.error = f"登录脚本不存在: {script}"
                report.steps.append(report.error)
                logger.error(report.error)
                return report

            python_exe = settings.qmt_login_python or sys.executable
            logger.info("执行登录脚本: %s (python=%s)", script, python_exe)
            try:
                rc, out, err = await _run_blocking(
                    _run_login_script_sync,
                    script,
                    python_exe,
                    settings.qmt_login_window_title,
                    settings.qmt_login_button_y_ratio,
                    settings.qmt_login_retry,
                    settings.qmt_password,
                    settings.qmt_login_timeout,
                    timeout=settings.qmt_login_timeout + 5,
                )
            except asyncio.TimeoutError:
                report.error = "登录脚本执行超时"
                report.steps.append(report.error)
                logger.error(report.error)
                return report
            except Exception as exc:
                report.error = f"登录脚本执行异常: {exc}"
                report.steps.append(report.error)
                logger.exception("登录脚本执行异常")
                return report

            login_ok = rc == 0
            report.steps.append(f"login script: rc={rc} ({'ok' if login_ok else 'failed'})")
            if out.strip():
                logger.info("[login:stdout] %s", out.strip()[-500:])
            if err.strip():
                logger.warning("[login:stderr] %s", err.strip()[-500:])

        # 4. 验证 xtdata 恢复
        await asyncio.sleep(2)
        logger.info("验证 xtdata 恢复...")
        probe = await _run_blocking(
            probe_xtdata, settings.xtdata_probe_timeout,
            timeout=settings.xtdata_probe_timeout + 2,
        )
        report.xtdata_basic = probe.basic
        report.xtdata_latest_data = probe.latest_data
        report.steps.append(
            f"verify: basic={probe.basic} latest_data={probe.latest_data}"
        )

        if probe.basic and probe.latest_data:
            report.success = True
            logger.info("=== MiniQMT 重启成功 ===")
        else:
            report.error = probe.error or "xtdata 探测未通过"
            logger.warning("=== MiniQMT 重启后验证失败: %s ===", report.error)

        return report
