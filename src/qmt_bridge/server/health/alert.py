"""通过 @larksuite/cli (lark-cli) 子进程发飞书告警。

设计要点：
- 用 subprocess 调用 ``lark-cli im +messages-send``，不引入 SDK 依赖
- 文本走 ``--markdown``，飞书侧会自动转换为富文本卡片
- 失败（找不到 binary / token 过期 / 网络错）只记 logger.warning，不让 watchdog 主循环挂掉
- 子进程同步 IO 包到 ``run_in_executor``，避免阻塞事件循环
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from functools import partial

from ..config import Settings

logger = logging.getLogger("qmt_bridge.watchdog")


def _resolve_lark_cli_bin(bin_path: str) -> str:
    """解析 lark-cli 可执行文件路径。

    Windows 下 npm 全局安装会生成 ``lark-cli`` / ``lark-cli.cmd`` / ``lark-cli.ps1``
    三个 shim。``shutil.which`` 可能返回 ``.ps1``，但 PowerShell shim 在 Python
    ``subprocess`` 调用时参数传递不稳定（``+messages-send`` 这类带 ``+`` 的子命令
    会被吃掉部分参数）。优先选 ``.cmd`` 最稳。
    """
    resolved = shutil.which(bin_path)
    if resolved is None:
        return bin_path

    # 非 Windows 直接用解析结果
    if sys.platform != "win32":
        return resolved

    # Windows：如果解析到了 .ps1 或者无扩展名，尝试切到 .cmd
    base, ext = os.path.splitext(resolved)
    if ext.lower() == ".cmd":
        return resolved
    cmd_path = base + ".cmd"
    if os.path.exists(cmd_path):
        return cmd_path
    return resolved


def _send_sync(
    bin_path: str,
    identity: str,
    user_id: str,
    chat_id: str,
    markdown: str,
    timeout: int,
) -> tuple[int, str]:
    """同步：调用 lark-cli im +messages-send 发送一条 markdown 消息。

    Returns:
        (returncode, stderr 或 stdout 摘要)
    """
    cmd = [
        bin_path,
        "im",
        "+messages-send",
        "--as", identity,
        "--markdown", markdown,
    ]
    if user_id:
        cmd += ["--user-id", user_id]
    elif chat_id:
        cmd += ["--chat-id", chat_id]
    else:
        return -1, "neither user_id nor chat_id configured"

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            # Windows 下 lark-cli 可能是 .cmd shim，shell=False 时 PATH 解析靠 Python
            shell=False,
        )
    except FileNotFoundError:
        return -2, f"lark-cli not found at: {bin_path}"
    except subprocess.TimeoutExpired:
        return -3, f"lark-cli timed out after {timeout}s"
    except Exception as exc:  # noqa: BLE001 — subprocess 各种系统错误兜底
        return -4, f"lark-cli unexpected error: {exc}"

    if result.returncode != 0:
        # lark-cli 失败时 stderr 一般含 OAuth/scope/网络错误信息
        msg = (result.stderr or result.stdout or "").strip()
        return result.returncode, msg[:500]
    return 0, ""


async def send_alert(settings: Settings, markdown: str) -> bool:
    """异步：发送一条飞书告警消息。

    Args:
        settings: 应用配置，读取 lark_cli_* 字段。
        markdown: 消息正文（飞书 markdown 格式）。

    Returns:
        True 表示发送成功；False 表示失败（已记 warning，不抛异常）。
    """
    if not settings.lark_cli_user_id and not settings.lark_cli_chat_id:
        logger.warning("watchdog alert dropped: lark_cli_user_id/chat_id 均未配置")
        return False

    # 优先按完整路径找；找不到时再交给 PATH（subprocess 自己查）
    bin_path = _resolve_lark_cli_bin(settings.lark_cli_bin or "lark-cli")

    loop = asyncio.get_running_loop()
    rc, msg = await loop.run_in_executor(
        None,
        partial(
            _send_sync,
            bin_path,
            settings.lark_cli_as or "bot",
            settings.lark_cli_user_id,
            settings.lark_cli_chat_id,
            markdown,
            settings.lark_cli_timeout,
        ),
    )

    if rc == 0:
        logger.info("watchdog alert sent via lark-cli")
        return True
    logger.warning("watchdog alert failed (rc=%s): %s", rc, msg)
    return False
