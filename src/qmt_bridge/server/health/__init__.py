"""健康检查与自愈模块。

本包提供两类能力：

1. ``probe`` —— 探测 MiniQMT 进程、xtdata 连接状态与数据新鲜度
2. ``recovery`` —— 杀掉异常进程、重启 MiniQMT、自动登录、验证恢复

供 ``/api/meta/health`` 与 ``/api/meta/restart-miniqmt`` 端点使用。
"""

from .alert import send_alert
from .probe import ProbeResult, full_health_report, is_process_running, probe_xtdata
from .recovery import RecoveryReport, restart_miniqmt
from .watchdog import start_watchdog, watchdog_loop

__all__ = [
    "ProbeResult",
    "RecoveryReport",
    "full_health_report",
    "is_process_running",
    "probe_xtdata",
    "restart_miniqmt",
    "send_alert",
    "start_watchdog",
    "watchdog_loop",
]
