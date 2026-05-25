"""watchdog 与 lark-cli alert 模块的单元测试。

覆盖：
- decide() 决策表：阈值门控、冷却窗口、恢复通知、新问题打断冷却
- send_alert(): 配置缺失、subprocess 成功、失败、找不到 binary
- start_watchdog(): 未启用 / 启用但缺收件方时不启动
- watchdog_loop 端到端：mock 探测与 send_alert，确认 stop_event 能停
"""

from __future__ import annotations

import asyncio
import subprocess

import pytest

from qmt_bridge.server.config import Settings
from qmt_bridge.server.health import alert as alert_mod
from qmt_bridge.server.health import watchdog as wd
from qmt_bridge.server.health.probe import HealthReport, ProbeResult


# ── 辅助构造 ──────────────────────────────────────────────────


def make_report(*, healthy: bool, issues: list[str] | None = None) -> HealthReport:
    if healthy:
        return HealthReport(
            miniqmt_process=True,
            probe=ProbeResult(basic=True, latest_data=True),
            issues=[],
        )
    return HealthReport(
        miniqmt_process=False,
        probe=ProbeResult(basic=False, latest_data=False, error="boom"),
        issues=issues or ["MiniQMT process not running", "xtdata connection failed"],
    )


# ── decide() 单元测试 ─────────────────────────────────────────


def test_decide_single_degraded_below_threshold_no_alert():
    state = wd.WatchdogState()
    d = wd.decide(
        make_report(healthy=False),
        state,
        threshold=2,
        dedup_window=1800,
        now=100.0,
    )
    assert d.action == "nothing"
    assert d.state.consecutive == 1
    assert d.state.in_alarm is False


def test_decide_threshold_reached_triggers_alert():
    state = wd.WatchdogState(consecutive=1)
    d = wd.decide(
        make_report(healthy=False),
        state,
        threshold=2,
        dedup_window=1800,
        now=100.0,
    )
    assert d.action == "alert"
    assert d.state.consecutive == 2
    assert d.state.in_alarm is True
    assert d.state.last_alert_ts == 100.0
    assert "🚨" in d.markdown
    assert "MiniQMT" in d.markdown


def test_decide_same_problem_within_dedup_window_suppressed():
    state = wd.WatchdogState(
        consecutive=5,
        in_alarm=True,
        last_alert_sig="MiniQMT process not running|xtdata connection failed",
        last_alert_ts=100.0,
    )
    d = wd.decide(
        make_report(healthy=False),
        state,
        threshold=2,
        dedup_window=1800,
        now=200.0,  # 100s 后，仍在窗口内
    )
    assert d.action == "nothing"
    assert d.state.consecutive == 6


def test_decide_same_problem_after_dedup_window_re_alerts():
    state = wd.WatchdogState(
        consecutive=5,
        in_alarm=True,
        last_alert_sig="MiniQMT process not running|xtdata connection failed",
        last_alert_ts=100.0,
    )
    d = wd.decide(
        make_report(healthy=False),
        state,
        threshold=2,
        dedup_window=1800,
        now=100.0 + 1801,  # 出窗口
    )
    assert d.action == "alert"
    assert d.state.last_alert_ts == 100.0 + 1801


def test_decide_new_problem_breaks_dedup():
    state = wd.WatchdogState(
        consecutive=5,
        in_alarm=True,
        last_alert_sig="old_issue",
        last_alert_ts=100.0,
    )
    d = wd.decide(
        make_report(healthy=False, issues=["something else"]),
        state,
        threshold=2,
        dedup_window=1800,
        now=150.0,  # 还在窗口里
    )
    assert d.action == "alert"
    assert d.state.last_alert_sig == "something else"


def test_decide_recovery_after_alarm():
    state = wd.WatchdogState(
        consecutive=5,
        in_alarm=True,
        last_alert_sig="some_issue",
        last_alert_ts=100.0,
    )
    d = wd.decide(
        make_report(healthy=True),
        state,
        threshold=2,
        dedup_window=1800,
        now=200.0,
    )
    assert d.action == "recovery"
    assert d.state.in_alarm is False
    assert d.state.consecutive == 0
    assert d.state.last_alert_sig is None
    assert "恢复" in d.markdown


def test_decide_healthy_when_never_alarmed_is_silent():
    state = wd.WatchdogState(consecutive=1)
    d = wd.decide(
        make_report(healthy=True),
        state,
        threshold=2,
        dedup_window=1800,
        now=200.0,
    )
    assert d.action == "nothing"
    assert d.state.consecutive == 0


def test_decide_probe_exception_counted_as_degraded():
    state = wd.WatchdogState(consecutive=1)
    d = wd.decide(
        None,  # probe 自身炸了
        state,
        threshold=2,
        dedup_window=1800,
        now=300.0,
    )
    assert d.action == "alert"
    assert "watchdog 探测异常" in d.markdown
    assert d.state.last_alert_sig == "probe_exception"


# ── send_alert() 测试 ────────────────────────────────────────


@pytest.mark.asyncio
async def test_send_alert_no_recipient_configured():
    settings = Settings(lark_cli_user_id="", lark_cli_chat_id="")
    ok = await alert_mod.send_alert(settings, "hi")
    assert ok is False


@pytest.mark.asyncio
async def test_send_alert_success(monkeypatch):
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        captured["timeout"] = kw.get("timeout")
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: "/usr/bin/lark-cli")

    settings = Settings(
        lark_cli_bin="lark-cli",
        lark_cli_user_id="ou_test",
        lark_cli_as="bot",
        lark_cli_timeout=10,
    )
    ok = await alert_mod.send_alert(settings, "**hi**")
    assert ok is True
    assert "im" in captured["cmd"]
    assert "+messages-send" in captured["cmd"]
    assert "--user-id" in captured["cmd"]
    assert "ou_test" in captured["cmd"]
    assert "--markdown" in captured["cmd"]
    assert "**hi**" in captured["cmd"]
    assert "--as" in captured["cmd"]
    assert "bot" in captured["cmd"]
    assert captured["timeout"] == 10


@pytest.mark.asyncio
async def test_send_alert_failed_returncode(monkeypatch):
    def fake_run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="token expired")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: "/usr/bin/lark-cli")
    settings = Settings(lark_cli_user_id="ou_x", lark_cli_timeout=5)
    ok = await alert_mod.send_alert(settings, "x")
    assert ok is False


@pytest.mark.asyncio
async def test_send_alert_binary_not_found(monkeypatch):
    def fake_run(cmd, **kw):
        raise FileNotFoundError("no such binary")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: None)
    settings = Settings(lark_cli_user_id="ou_x", lark_cli_timeout=5)
    ok = await alert_mod.send_alert(settings, "x")
    assert ok is False


@pytest.mark.asyncio
async def test_send_alert_timeout(monkeypatch):
    def fake_run(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout", 10))

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: "/usr/bin/lark-cli")
    settings = Settings(lark_cli_user_id="ou_x", lark_cli_timeout=1)
    ok = await alert_mod.send_alert(settings, "x")
    assert ok is False


def test_resolve_bin_prefers_cmd_on_windows(monkeypatch, tmp_path):
    """Windows 下 npm shim 有 .ps1 / .cmd / 无扩展三个版本，必须选 .cmd。"""
    monkeypatch.setattr(alert_mod.sys, "platform", "win32")
    ps1 = tmp_path / "lark-cli.ps1"
    cmd = tmp_path / "lark-cli.cmd"
    ps1.write_text("ps1")
    cmd.write_text("cmd")
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: str(ps1))
    resolved = alert_mod._resolve_lark_cli_bin("lark-cli")
    assert resolved == str(cmd)


def test_resolve_bin_keeps_unix_path(monkeypatch):
    monkeypatch.setattr(alert_mod.sys, "platform", "linux")
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: "/usr/bin/lark-cli")
    assert alert_mod._resolve_lark_cli_bin("lark-cli") == "/usr/bin/lark-cli"


def test_resolve_bin_not_found(monkeypatch):
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: None)
    # 找不到时回退到原始名（让 subprocess 自己再尝试一次或失败）
    assert alert_mod._resolve_lark_cli_bin("lark-cli") == "lark-cli"


@pytest.mark.asyncio
async def test_send_alert_uses_chat_id_when_no_user_id(monkeypatch):
    captured = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(alert_mod.shutil, "which", lambda x: "/usr/bin/lark-cli")
    settings = Settings(
        lark_cli_user_id="",
        lark_cli_chat_id="oc_group",
        lark_cli_timeout=5,
    )
    ok = await alert_mod.send_alert(settings, "x")
    assert ok is True
    assert "--chat-id" in captured["cmd"]
    assert "oc_group" in captured["cmd"]
    assert "--user-id" not in captured["cmd"]


# ── start_watchdog() 测试 ─────────────────────────────────────


@pytest.mark.asyncio
async def test_start_watchdog_disabled_returns_none():
    settings = Settings(watchdog_enabled=False, lark_cli_user_id="ou_x")
    assert wd.start_watchdog(settings) is None


@pytest.mark.asyncio
async def test_start_watchdog_missing_recipient_returns_none():
    settings = Settings(
        watchdog_enabled=True, lark_cli_user_id="", lark_cli_chat_id=""
    )
    assert wd.start_watchdog(settings) is None


@pytest.mark.asyncio
async def test_start_watchdog_creates_task_and_stops(monkeypatch):
    # 避免真的去跑探测
    async def fake_probe(settings):
        return make_report(healthy=True)

    monkeypatch.setattr(wd, "_probe_once", fake_probe)
    # 把循环 interval 下限和实际值都压到 0.05，方便快速验证
    monkeypatch.setattr(wd, "MIN_INTERVAL_SECONDS", 0.05)

    settings = Settings(
        watchdog_enabled=True,
        lark_cli_user_id="ou_x",
        watchdog_interval=0,
        watchdog_fail_threshold=2,
        watchdog_dedup_window=10,
    )
    result = wd.start_watchdog(settings)
    assert result is not None
    task, stop_event = result

    await asyncio.sleep(0.2)  # 让循环转几圈
    stop_event.set()
    await asyncio.wait_for(task, timeout=2)
    assert task.done()


# ── watchdog_loop 集成测试 ────────────────────────────────────


@pytest.mark.asyncio
async def test_watchdog_loop_alerts_after_threshold(monkeypatch):
    """连续 degraded 达到阈值后，send_alert 被调用一次。"""
    monkeypatch.setattr(wd, "MIN_INTERVAL_SECONDS", 0.01)

    reports = [
        make_report(healthy=False),
        make_report(healthy=False),
        make_report(healthy=True),  # 之后恢复
        make_report(healthy=True),
    ]
    idx = {"i": 0}

    async def fake_probe(settings):
        i = idx["i"]
        idx["i"] = min(i + 1, len(reports) - 1)
        return reports[i]

    sent: list[str] = []

    async def fake_send(settings, markdown):
        sent.append(markdown)
        return True

    monkeypatch.setattr(wd, "_probe_once", fake_probe)
    monkeypatch.setattr(wd, "send_alert", fake_send)

    settings = Settings(
        watchdog_enabled=True,
        lark_cli_user_id="ou_x",
        watchdog_interval=0,
        watchdog_fail_threshold=2,
        watchdog_dedup_window=10,
    )
    stop_event = asyncio.Event()
    task = asyncio.create_task(wd.watchdog_loop(settings, stop_event))
    await asyncio.sleep(0.2)
    stop_event.set()
    await asyncio.wait_for(task, timeout=2)

    assert len(sent) >= 2, sent
    assert any("🚨" in m for m in sent)
    assert any("恢复" in m for m in sent)
