"""health 模块与 /api/meta/health 端点的测试。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings
from qmt_bridge.server.health import probe as probe_mod
from qmt_bridge.server.health.probe import HealthReport, ProbeResult, probe_xtdata


@pytest.fixture
def client(monkeypatch):
    """启用 mock xtdata 的 FastAPI TestClient。"""
    reset_settings(
        Settings(
            mini_qmt_process_name="NeverRuns.exe",
            xtdata_probe_timeout=3,
        )
    )
    app = create_app()
    yield TestClient(app)
    reset_settings(None)


# ── probe_xtdata 单元测试 ──────────────────────────────────────


def test_probe_xtdata_healthy(mock_xtdata):
    result = probe_xtdata(timeout=3)
    assert result.basic is True
    assert result.latest_data is True
    assert result.error is None


def test_probe_xtdata_basic_failed(mock_xtdata):
    mock_xtdata._basic_should_fail = True
    result = probe_xtdata(timeout=3)
    assert result.basic is False
    assert result.latest_data is True  # calendar 仍然成功


def test_probe_xtdata_stale_calendar(mock_xtdata):
    mock_xtdata._calendar_should_be_empty = True
    result = probe_xtdata(timeout=3)
    assert result.basic is True
    assert result.latest_data is False


def test_probe_xtdata_timeout(mock_xtdata):
    mock_xtdata._basic_should_hang = True
    result = probe_xtdata(timeout=1)
    assert result.error == "xtdata call timed out"


# ── HealthReport.to_legacy_dict 单元测试 ─────────────────────


def test_legacy_dict_healthy():
    report = HealthReport(
        miniqmt_process=True,
        probe=ProbeResult(basic=True, latest_data=True),
        issues=[],
    )
    d = report.to_legacy_dict()
    assert d["status"] == "ok"
    assert d["miniqmt_process"] == "running"
    assert d["issues"] == []


def test_legacy_dict_degraded():
    report = HealthReport(
        miniqmt_process=False,
        probe=ProbeResult(basic=False, latest_data=False, error="boom"),
        issues=["MiniQMT process not running", "xtdata connection failed"],
    )
    d = report.to_legacy_dict()
    assert d["status"] == "degraded"
    assert d["miniqmt_process"] == "dead"
    assert d["xtdata_basic"] == "failed"
    assert d["xtdata_error"] == "boom"
    assert len(d["issues"]) == 2


# ── /api/meta/health 端点契约测试 ────────────────────────────


def test_health_endpoint_degraded_when_process_dead(client):
    """默认 fixture：进程名故意写成不存在的 NeverRuns.exe，应 degraded。"""
    resp = client.get("/api/meta/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["miniqmt_process"] == "dead"
    assert "MiniQMT process not running" in body["issues"]
    # xtdata mock 是健康的
    assert body["xtdata_basic"] == "ok"
    assert body["xtdata_latest_data"] == "ok"


def test_health_endpoint_backward_compat_status_ok(client, monkeypatch):
    """全部健康时 status 必须仍是 'ok'（向后兼容旧探活脚本）。"""
    monkeypatch.setattr(probe_mod, "is_process_running", lambda name: True)
    resp = client.get("/api/meta/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["issues"] == []


def test_health_endpoint_reports_stale_data(client, monkeypatch, mock_xtdata):
    monkeypatch.setattr(probe_mod, "is_process_running", lambda name: True)
    mock_xtdata._calendar_should_be_empty = True
    resp = client.get("/api/meta/health")
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["xtdata_latest_data"] == "stale"
    assert "xtdata cannot fetch latest trading calendar" in body["issues"]
