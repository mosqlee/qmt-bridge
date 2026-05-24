"""MiniQMT 自动登录脚本（Windows 专用）。

通过 Win32 user32 API 定位 MiniQMT 登录窗口，键盘输入密码、鼠标点击登录按钮，
完成自动登录。零第三方依赖，直接走 ctypes 调用 Windows API。

使用方式
========

1. 作为独立 CLI 调用（recovery 模块通过 subprocess 触发）::

    python scripts/auto_login.py
    python scripts/auto_login.py --retry 3 --button-y-ratio 0.85
    python scripts/auto_login.py --window-title MiniQmt --password 200606

2. 作为模块 import::

    from auto_login import auto_login
    ok = auto_login(password="200606", retry=2)

密码来源（按优先级）
==================
1. ``--password`` 命令行参数
2. 环境变量 ``QMT_BRIDGE_QMT_PASSWORD``
3. 环境变量 ``QMT_PASS``（兼容 miniqmt-data 老脚本）

⚠️ 建议密码走环境变量传递，避免出现在进程列表。
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    # 切到 UTF-8 输出，避免 Windows 终端 GBK 卡字
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

logger = logging.getLogger("qmt_bridge.auto_login")


# ── Win32 常量与导入 ──────────────────────────────────────────────


def _import_user32():
    """延迟导入 user32，使非 Windows 平台 import 本模块时不炸。"""
    if sys.platform != "win32":
        raise RuntimeError("auto_login 仅支持 Windows 平台")
    import ctypes
    from ctypes import wintypes

    return ctypes, wintypes, ctypes.windll.user32


SW_RESTORE = 9
SW_SHOW = 5
KEYEVENTF_KEYUP = 0x0002
VK_TAB = 0x09
VK_DELETE = 0x2E
VK_CTRL = 0x11
VK_A = 0x41
VK_SHIFT = 0x10
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


# ── 窗口/键鼠工具 ────────────────────────────────────────────────


def _find_windows(title_sub: str) -> list[tuple[int, str, str]]:
    """枚举所有可见窗口，返回标题含 ``title_sub`` 的列表。"""
    ctypes, wintypes, user32 = _import_user32()
    results: list[tuple[int, str, str]] = []
    proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if title_sub.lower() in buf.value.lower():
                cls = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, cls, 256)
                results.append((hwnd, cls.value, buf.value))
        return True

    user32.EnumWindows(proc_type(_cb), 0)
    return results


def _activate_window(hwnd: int) -> tuple[int, int, int, int]:
    """激活窗口并返回 (left, top, width, height)。"""
    ctypes, wintypes, user32 = _import_user32()
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.ShowWindow(hwnd, SW_SHOW)
    user32.SetForegroundWindow(hwnd)
    time.sleep(2)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def _press(vk: int) -> None:
    """按下并释放虚拟键码。"""
    _ctypes, _wt, user32 = _import_user32()
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.05)


def _type_text(text: str) -> None:
    """逐字符模拟键盘输入（自动处理 Shift 键）。"""
    _ctypes, _wt, user32 = _import_user32()
    for ch in str(text):
        vk_code = user32.VkKeyScanW(ord(ch))
        vk = vk_code & 0xFF
        shift = (vk_code >> 8) & 1
        if shift:
            user32.keybd_event(VK_SHIFT, 0, 0, 0)
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        if shift:
            user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.05)


def _click(x: int, y: int) -> None:
    """移动鼠标到 (x, y) 并执行单击。"""
    _ctypes, _wt, user32 = _import_user32()
    user32.SetCursorPos(x, y)
    time.sleep(0.1)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.1)


def _select_all_and_delete() -> None:
    """Ctrl+A 全选后 Delete 清空当前输入框。"""
    _ctypes, _wt, user32 = _import_user32()
    user32.keybd_event(VK_CTRL, 0, 0, 0)
    user32.keybd_event(VK_A, 0, 0, 0)
    user32.keybd_event(VK_A, 0, KEYEVENTF_KEYUP, 0)
    user32.keybd_event(VK_CTRL, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.1)
    _press(VK_DELETE)


# ── 主流程 ──────────────────────────────────────────────────────


def _attempt_login(
    password: str,
    window_title: str,
    button_y_ratio: float,
) -> bool:
    """单次登录尝试。成功返回 True。"""
    _ctypes, _wt, user32 = _import_user32()

    logger.info("查找窗口标题包含 %r 的可见窗口...", window_title)
    matches = _find_windows(window_title)
    if not matches:
        logger.warning("未找到窗口 %r", window_title)
        return False

    hwnd, cls_name, title = matches[0]
    logger.info("找到窗口: hwnd=%s class=%s title=%s", hwnd, cls_name, title)

    left, top, w, h = _activate_window(hwnd)
    logger.info("窗口尺寸: %dx%d 起点: (%d,%d)", w, h, left, top)

    # 1. Tab 切到密码框
    logger.info("按 Tab 定位密码框")
    _press(VK_TAB)
    time.sleep(2)

    # 2. 清空原有内容、输入密码
    _select_all_and_delete()
    logger.info("输入密码 (长度 %d)", len(password))
    _type_text(password)
    time.sleep(2)

    # 3. 点击登录按钮（按窗口高度比例定位）
    btn_x = left + w // 2
    btn_y = top + int(h * button_y_ratio)
    logger.info("点击登录按钮 (%d, %d)，y_ratio=%.2f", btn_x, btn_y, button_y_ratio)
    _click(btn_x, btn_y)
    time.sleep(2)

    # 4. 判断窗口是否还可见，不可见即视为登录成功
    still_visible = user32.IsWindowVisible(hwnd)
    if still_visible:
        logger.warning("登录窗口仍可见 (hwnd=%s)，可能密码错误或需要验证码", hwnd)
        return False
    logger.info("登录窗口已关闭，判定为登录成功")
    return True


def auto_login(
    password: str,
    window_title: str = "XtMiniQmt",
    button_y_ratio: float = 0.82,
    retry: int = 2,
    retry_delay: int = 5,
) -> bool:
    """对 MiniQMT 登录窗口执行自动登录。

    Args:
        password: 登录密码。
        window_title: 登录窗口标题子串，默认 ``XtMiniQmt``。
        button_y_ratio: 登录按钮相对窗口顶部的纵向比例，默认 0.82。
        retry: 失败重试次数（包含首次外的额外尝试次数）。
        retry_delay: 重试之间的等待秒数。

    Returns:
        True 表示登录成功；False 表示用尽 retry 仍失败。
    """
    if sys.platform != "win32":
        logger.error("auto_login 仅支持 Windows 平台")
        return False
    if not password:
        logger.error("未提供密码，拒绝登录")
        return False

    attempts = retry + 1
    for i in range(1, attempts + 1):
        logger.info("=== 第 %d/%d 次登录尝试 ===", i, attempts)
        try:
            if _attempt_login(password, window_title, button_y_ratio):
                return True
        except Exception:
            logger.exception("登录过程异常")
        if i < attempts:
            logger.info("等待 %ds 后重试", retry_delay)
            time.sleep(retry_delay)
    logger.error("自动登录用尽全部 %d 次尝试仍失败", attempts)
    return False


# ── CLI 入口 ────────────────────────────────────────────────────


def _resolve_password(arg_password: str | None) -> str:
    """按优先级解析密码：CLI > QMT_BRIDGE_QMT_PASSWORD > QMT_PASS"""
    if arg_password:
        return arg_password
    pwd = os.environ.get("QMT_BRIDGE_QMT_PASSWORD") or os.environ.get("QMT_PASS") or ""
    return pwd


def _configure_logging(log_file: Path | None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
        force=True,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MiniQMT 自动登录")
    parser.add_argument(
        "--password",
        help="登录密码；不传则读 QMT_BRIDGE_QMT_PASSWORD 或 QMT_PASS",
    )
    parser.add_argument(
        "--window-title",
        default="XtMiniQmt",
        help="登录窗口标题子串（默认 XtMiniQmt）",
    )
    parser.add_argument(
        "--button-y-ratio",
        type=float,
        default=0.82,
        help="登录按钮相对窗口顶部的纵向比例（默认 0.82）",
    )
    parser.add_argument(
        "--retry",
        type=int,
        default=2,
        help="失败重试次数（默认 2，即最多 3 次尝试）",
    )
    parser.add_argument(
        "--retry-delay",
        type=int,
        default=5,
        help="重试之间的等待秒数（默认 5）",
    )
    parser.add_argument(
        "--log-file",
        default=str(Path(__file__).parent.parent / "logs" / "auto_login.log"),
        help="日志文件路径；传空字符串可关闭文件日志",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="仅校验参数与环境，不实际执行登录（用于干跑/CI）",
    )
    args = parser.parse_args(argv)

    log_file = Path(args.log_file) if args.log_file else None
    _configure_logging(log_file)

    password = _resolve_password(args.password)
    if not password:
        logger.error("未提供密码（--password / QMT_BRIDGE_QMT_PASSWORD / QMT_PASS 均为空）")
        return 2

    logger.info(
        "auto_login 参数: window=%s button_y_ratio=%.2f retry=%d password_len=%d log=%s",
        args.window_title,
        args.button_y_ratio,
        args.retry,
        len(password),
        log_file,
    )

    if args.check:
        logger.info("--check 模式：参数解析通过，不执行登录")
        return 0

    ok = auto_login(
        password=password,
        window_title=args.window_title,
        button_y_ratio=args.button_y_ratio,
        retry=args.retry,
        retry_delay=args.retry_delay,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
