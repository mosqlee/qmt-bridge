"""xtdata 连接探测与 MiniQMT 进程健康检查。

设计要点：
- 使用 ``threading.Thread`` + ``join(timeout)`` 进行 xtdata 调用兜底，
  因为 xtquant C 扩展在异常状态下可能完全卡死，
  asyncio.wait_for() 包装 run_in_executor 无法真正取消线程池里的任务。
  daemon 线程在超时后留给进程退出时自然回收。
- 进程探测调用 Windows ``tasklist``；非 Windows 平台直接视为 True
  （xtquant 也只在 Windows 下能跑，跨平台分支只为保证 import 不炸）。
- 不在本模块直接调用 xtdata，由调用方决定是否要先获取 ``xtdata_lock``。
"""

from __future__ import annotations

import datetime
import logging
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("qmt_bridge")


@dataclass
class ProbeResult:
    """xtdata 探测结果。

    Attributes:
        basic: 基础调用（``get_instrument_detail``）是否成功
        latest_data: 能否拿到最近一段时间的交易日历，反映数据是否新鲜
        error: 探测过程中的异常信息（含超时），健康时为 None
    """

    basic: bool = False
    latest_data: bool = False
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"basic": self.basic, "latest_data": self.latest_data, "error": self.error}


def probe_xtdata(timeout: int = 8) -> ProbeResult:
    """阻塞式探测 xtdata 基础连接和数据新鲜度。

    探测项：
    1. ``xtdata.get_instrument_detail("000001.SZ")`` —— 基础调用是否返回非 None
    2. ``xtdata.get_trading_calendar("SH", 30天前, 今天)`` —— 数据是否同步到最近

    实际执行放在 daemon 子线程，主线程 ``join(timeout)`` 兜底；
    超时返回的 ProbeResult.error 为 "xtdata call timed out"。

    Args:
        timeout: 子线程最大等待秒数。

    Returns:
        ProbeResult：包含 basic、latest_data 与可选 error。
    """
    result = ProbeResult()

    def _run() -> None:
        try:
            from xtquant import xtdata  # 延迟导入：避免非 Windows 环境 import 阶段报错

            detail = xtdata.get_instrument_detail("000001.SZ")
            result.basic = detail is not None

            today = datetime.date.today().strftime("%Y%m%d")
            last_month = (datetime.date.today() - datetime.timedelta(days=30)).strftime("%Y%m%d")
            cal = xtdata.get_trading_calendar("SH", last_month, today)
            if cal and len(cal) > 0:
                result.latest_data = True
        except Exception as exc:
            result.error = str(exc)

    t = threading.Thread(target=_run, daemon=True, name="xtdata-probe")
    t.start()
    t.join(timeout=timeout)
    if t.is_alive():
        result.error = "xtdata call timed out"
    return result


def is_process_running(name: str) -> bool:
    """通过 Windows ``tasklist`` 检查指定进程是否在运行。

    Args:
        name: 进程映像名，如 ``XtMiniQmt.exe``。

    Returns:
        True 表示进程存在；非 Windows 平台始终返回 True
        （xtquant 只在 Windows 下可用，此分支仅为保证测试在 Linux/Mac 不炸）。
    """
    if sys.platform != "win32":
        return True
    try:
        result = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return name.lower() in (result.stdout or "").lower()
    except Exception as exc:
        logger.warning("检查进程 %s 失败: %s", name, exc)
        return False


@dataclass
class HealthReport:
    """``/api/meta/health`` 端点的结构化诊断结果。"""

    miniqmt_process: bool
    probe: ProbeResult
    issues: list[str] = field(default_factory=list)

    def to_legacy_dict(self) -> dict[str, Any]:
        """转为兼容旧版的扁平 dict。

        旧版 ``/api/meta/health`` 只返回 ``{"status": "ok"}``，
        新版始终保留 ``status`` 字段（healthy 时为 "ok"，否则为 "degraded"），
        并附加诊断字段供外部 watchdog/监控按需消费。
        """
        status_str = "ok" if not self.issues else "degraded"
        data: dict[str, Any] = {
            "status": status_str,
            "miniqmt_process": "running" if self.miniqmt_process else "dead",
            "xtdata_basic": "ok" if self.probe.basic else "failed",
            "xtdata_latest_data": "ok" if self.probe.latest_data else "stale",
            "issues": list(self.issues),
        }
        if self.probe.error:
            data["xtdata_error"] = self.probe.error
        return data


def full_health_report(
    process_name: str = "XtMiniQmt.exe",
    timeout: int = 8,
) -> HealthReport:
    """组合进程探测与 xtdata 探测，返回完整健康诊断。

    本函数本身是阻塞的，调用方应放进线程池执行（``run_in_executor``）。

    Args:
        process_name: MiniQMT 主进程映像名，默认 ``XtMiniQmt.exe``。
        timeout: xtdata 探测超时秒数。

    Returns:
        HealthReport：包含进程状态、xtdata 探测结果与 issues 列表。
    """
    process_alive = is_process_running(process_name)
    probe = probe_xtdata(timeout=timeout)

    issues: list[str] = []
    if not process_alive:
        issues.append("MiniQMT process not running")
    if not probe.basic:
        issues.append("xtdata connection failed")
    if not probe.latest_data:
        issues.append("xtdata cannot fetch latest trading calendar")

    return HealthReport(miniqmt_process=process_alive, probe=probe, issues=issues)
