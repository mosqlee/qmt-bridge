"""后台健康检查 watchdog —— 周期探测 + 飞书告警。

设计要点：
- 每 ``watchdog_interval`` 秒跑一次 ``full_health_report``
- 连续 ``watchdog_fail_threshold`` 次 degraded 才发告警，避免抖动误报
- 同一组 issues 在 ``watchdog_dedup_window`` 内只告警一次，避免刷屏
- 状态恢复（issues 空）时若之前是 degraded，发一条 "recovered" 通知
- 探测时持有 ``xtdata_lock``，与 API 请求互斥，避免并发调 xtdata
- 整个循环用 try/except 兜底；任何探测异常只记日志，不让循环挂掉
- 通过 ``stop_event`` 优雅退出，便于 lifespan 关闭阶段等待
- 决策逻辑拆为 ``decide`` 纯函数，方便单测
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from functools import partial
from typing import Literal, Optional

from ..config import Settings
from ..xtdata_lock import xtdata_lock
from .alert import send_alert
from .probe import HealthReport, full_health_report

logger = logging.getLogger("qmt_bridge.watchdog")

# 间隔下限，避免误配置打死自己；单测可 monkeypatch
MIN_INTERVAL_SECONDS = 30


# ── 格式化 ──────────────────────────────────────────────────


def _format_alert(report: HealthReport, consecutive: int) -> str:
    """把 HealthReport 渲染成飞书 markdown 告警文本。"""
    lines = [
        "**🚨 QMT Bridge 健康检查告警**",
        "",
        f"- MiniQMT 进程：{'✅ 运行中' if report.miniqmt_process else '❌ 已退出'}",
        f"- xtdata 基础调用：{'✅ ok' if report.probe.basic else '❌ 失败'}",
        f"- xtdata 数据新鲜度：{'✅ ok' if report.probe.latest_data else '❌ stale'}",
        f"- 连续异常次数：{consecutive}",
    ]
    if report.probe.error:
        lines.append(f"- xtdata error：`{report.probe.error}`")
    if report.issues:
        lines.append("")
        lines.append("**issues**：")
        for it in report.issues:
            lines.append(f"  - {it}")
    lines.append("")
    lines.append("处理建议：检查 QMT 客户端是否在线；必要时 POST /api/meta/restart-miniqmt 自愈。")
    return "\n".join(lines)


def _format_probe_exception_alert(consecutive: int) -> str:
    return (
        "**🚨 QMT Bridge watchdog 探测异常**\n\n"
        f"连续 {consecutive} 次 probe 自身抛异常，请查看 server 日志。"
    )


def _format_recovery() -> str:
    return "**✅ QMT Bridge 恢复正常**\n\n之前的 health 告警已恢复。"


def _issues_signature(report: HealthReport | None) -> str:
    """对 issues 做归一化指纹，用于判断"同一问题"是否已告警过。

    None 表示 probe 自身炸了，用专门的 signature 与有 report 的情况区分。
    """
    if report is None:
        return "probe_exception"
    return "|".join(sorted(report.issues))


# ── 状态与决策 ───────────────────────────────────────────────


@dataclass
class WatchdogState:
    """watchdog 在两次 tick 之间需要保留的状态。"""

    consecutive: int = 0                       # 当前连续 degraded 次数
    in_alarm: bool = False                     # 当前是否在告警态
    last_alert_sig: Optional[str] = None       # 上次告警的 issues 指纹
    last_alert_ts: float = 0.0                 # 上次告警时间（time.monotonic()）


@dataclass
class Decision:
    """单次 tick 的决策结果，便于单测断言。"""

    action: Literal["alert", "recovery", "nothing"]
    markdown: str = ""
    state: WatchdogState = field(default_factory=WatchdogState)


def decide(
    report: HealthReport | None,
    state: WatchdogState,
    *,
    threshold: int,
    dedup_window: int,
    now: float,
) -> Decision:
    """根据本次探测结果与历史状态，决定要不要发告警/恢复通知。

    Args:
        report: 本次探测结果；None 表示 probe 自身抛异常。
        state: 上一轮的状态。
        threshold: 连续多少次 degraded 才告警。
        dedup_window: 同 issues 指纹的最短重复告警间隔（秒）。
        now: 当前时间戳，外部传入便于测试。

    Returns:
        Decision —— 含 action、消息文本、更新后的新状态。
    """
    degraded = report is None or bool(report.issues)
    new_state = WatchdogState(
        consecutive=state.consecutive,
        in_alarm=state.in_alarm,
        last_alert_sig=state.last_alert_sig,
        last_alert_ts=state.last_alert_ts,
    )

    if degraded:
        new_state.consecutive += 1
        if new_state.consecutive >= threshold:
            sig = _issues_signature(report)
            same_problem = sig == state.last_alert_sig
            within_dedup = same_problem and (now - state.last_alert_ts) < dedup_window
            if not within_dedup:
                if report is not None:
                    markdown = _format_alert(report, new_state.consecutive)
                else:
                    markdown = _format_probe_exception_alert(new_state.consecutive)
                new_state.last_alert_sig = sig
                new_state.last_alert_ts = now
                new_state.in_alarm = True
                return Decision(action="alert", markdown=markdown, state=new_state)
        return Decision(action="nothing", state=new_state)

    # 健康分支
    if state.in_alarm:
        new_state.in_alarm = False
        new_state.last_alert_sig = None
        new_state.consecutive = 0
        return Decision(action="recovery", markdown=_format_recovery(), state=new_state)
    new_state.consecutive = 0
    return Decision(action="nothing", state=new_state)


# ── 探测与主循环 ─────────────────────────────────────────────


async def _probe_once(settings: Settings) -> HealthReport | None:
    """单次探测，失败返回 None。"""
    loop = asyncio.get_running_loop()
    try:
        # 与 API 请求争用同一把锁，避免并发调 xtdata 触发 BSON 崩溃
        async with xtdata_lock:
            return await loop.run_in_executor(
                None,
                partial(
                    full_health_report,
                    process_name=settings.mini_qmt_process_name,
                    timeout=settings.xtdata_probe_timeout,
                ),
            )
    except Exception:
        logger.exception("watchdog probe failed")
        return None


async def watchdog_loop(settings: Settings, stop_event: asyncio.Event) -> None:
    """主循环。被 lifespan 起为后台 task，stop_event 触发后退出。"""
    interval = max(MIN_INTERVAL_SECONDS, settings.watchdog_interval)
    threshold = max(1, settings.watchdog_fail_threshold)
    dedup = max(0, settings.watchdog_dedup_window)

    state = WatchdogState()
    logger.info(
        "watchdog 启动: interval=%ds threshold=%d dedup=%ds",
        interval, threshold, dedup,
    )

    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
            break  # stop_event 被 set
        except asyncio.TimeoutError:
            pass

        report = await _probe_once(settings)
        decision = decide(
            report,
            state,
            threshold=threshold,
            dedup_window=dedup,
            now=time.monotonic(),
        )
        state = decision.state

        if decision.action in ("alert", "recovery"):
            try:
                await send_alert(settings, decision.markdown)
            except Exception:
                logger.exception("watchdog send_alert failed")

    logger.info("watchdog 已停止")


def start_watchdog(settings: Settings) -> tuple[asyncio.Task, asyncio.Event] | None:
    """创建 watchdog task 与对应的 stop_event。

    返回 None 表示未启用或配置不全（不告警的 watchdog 没意义）。
    """
    if not settings.watchdog_enabled:
        return None
    if not settings.lark_cli_user_id and not settings.lark_cli_chat_id:
        logger.warning("watchdog_enabled=true 但未配置 lark_cli_user_id/chat_id，不启动")
        return None

    stop_event = asyncio.Event()
    task = asyncio.create_task(watchdog_loop(settings, stop_event), name="qmt-watchdog")
    return task, stop_event
