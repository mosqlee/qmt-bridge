"""recovery 模块与 /api/meta/restart-miniqmt 端点的测试。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings
from qmt_bridge.server.health import probe as probe_mod
from qmt_bridge.server.health import recovery as recovery_mod
from qmt_bridge.server.health.recovery import restart_miniqmt


@pytest.fixture
def fake_exe(tmp_path):
    exe = tmp_path / "FakeQMT.exe"
    exe.write_text("dummy")
    return exe


@pytest.fixture
def mocked_subprocess(monkeypatch):
    """记录所有 subprocess 调用并提供可控的 login 返回值。"""
    calls = {"taskkill": [], "start": [], "login": []}
    login_returncode = {"value": 0}

    def fake_taskkill(name):
        calls["taskkill"].append(name)

    def fake_start(exe):
        calls["start"].append(exe)

    def fake_login(script, python_exe, window, ratio, retry, password, timeout):
        calls["login"].append({
            "script": str(script),
            "window": window,
            "ratio": ratio,
            "retry": retry,
            "password_len": len(password),
            "timeout": timeout,
        })
        return (login_returncode["value"], "ok", "")

    monkeypatch.setattr(recovery_mod, "_taskkill", fake_taskkill)
    monkeypatch.setattr(recovery_mod, "_start_miniqmt", fake_start)
    monkeypatch.setattr(recovery_mod, "_run_login_script_sync", fake_login)
    monkeypatch.setattr(probe_mod, "is_process_running", lambda name: True)

    return {"calls": calls, "login_returncode": login_returncode}


# ── restart_miniqmt 单元测试 ─────────────────────────────────


def test_restart_missing_exe_config():
    settings = Settings(mini_qmt_exe="")
    report = asyncio.run(restart_miniqmt(settings))
    assert report.success is False
    assert "未配置" in (report.error or "")


def test_restart_exe_not_found(tmp_path):
    settings = Settings(mini_qmt_exe=str(tmp_path / "does_not_exist.exe"))
    report = asyncio.run(restart_miniqmt(settings))
    assert report.success is False
    assert "不存在" in (report.error or "")


def test_restart_happy_path(fake_exe, mocked_subprocess):
    fake_script = Path(__file__).parent.parent / "scripts" / "auto_login.py"
    settings = Settings(
        mini_qmt_exe=str(fake_exe),
        qmt_password="pwd",
        qmt_login_script=str(fake_script),
        qmt_startup_wait=0,
        xtdata_probe_timeout=2,
    )
    report = asyncio.run(restart_miniqmt(settings))
    assert report.success is True
    assert report.xtdata_basic is True
    assert report.xtdata_latest_data is True
    assert any("killed existing" in s for s in report.steps)
    assert any("started MiniQMT" in s for s in report.steps)
    assert any("login script" in s for s in report.steps)

    calls = mocked_subprocess["calls"]
    assert calls["taskkill"] == ["XtMiniQmt.exe"]
    assert calls["start"] == [str(fake_exe)]
    assert calls["login"][0]["password_len"] == 3


def test_restart_skips_login_without_password(fake_exe, mocked_subprocess):
    settings = Settings(
        mini_qmt_exe=str(fake_exe),
        qmt_password="",  # 无密码
        qmt_startup_wait=0,
        xtdata_probe_timeout=2,
    )
    report = asyncio.run(restart_miniqmt(settings))
    assert any("skipped login" in s for s in report.steps)
    assert mocked_subprocess["calls"]["login"] == []
    # xtdata 仍然能通过探测，最终 success
    assert report.success is True


def test_restart_failed_when_xtdata_stale(fake_exe, mocked_subprocess, mock_xtdata):
    mock_xtdata._calendar_should_be_empty = True
    settings = Settings(
        mini_qmt_exe=str(fake_exe),
        qmt_password="",
        qmt_startup_wait=0,
        xtdata_probe_timeout=2,
    )
    report = asyncio.run(restart_miniqmt(settings))
    assert report.success is False
    assert report.xtdata_latest_data is False


# ── /api/meta/restart-miniqmt 端点测试 ───────────────────────


@pytest.fixture
def client(fake_exe, mocked_subprocess):
    fake_script = Path(__file__).parent.parent / "scripts" / "auto_login.py"
    reset_settings(
        Settings(
            api_key="test-key",
            mini_qmt_exe=str(fake_exe),
            qmt_password="pwd",
            qmt_login_script=str(fake_script),
            qmt_startup_wait=0,
            xtdata_probe_timeout=2,
        )
    )
    app = create_app()
    yield TestClient(app)
    reset_settings(None)


def test_endpoint_requires_api_key(client):
    resp = client.post("/api/meta/restart-miniqmt")
    assert resp.status_code in (401, 503)


def test_endpoint_returns_400_when_exe_unconfigured():
    reset_settings(Settings(api_key="test-key", mini_qmt_exe=""))
    app = create_app()
    c = TestClient(app)
    resp = c.post("/api/meta/restart-miniqmt", headers={"X-API-Key": "test-key"})
    assert resp.status_code == 400
    reset_settings(None)


def test_endpoint_happy_path(client):
    resp = client.post("/api/meta/restart-miniqmt", headers={"X-API-Key": "test-key"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["xtdata_basic"] is True
    assert isinstance(body["steps"], list) and len(body["steps"]) >= 3
