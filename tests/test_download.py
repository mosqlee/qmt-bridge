"""/api/download/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


def test_history_data2(client):
    """走 downloader.download_history_data2_safe，不直接命中 mock 计数。"""
    r = client.post(
        "/api/download/history_data2",
        json={"stocks": ["000001.SZ"], "period": "1d"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "000001.SZ" in body["result"]


def test_financial_data(client, mock_xtdata):
    r = client.post(
        "/api/download/financial_data",
        json={"stocks": ["000001.SZ"], "tables": ["Balance"]},
    )
    assert r.status_code == 200
    assert any(c["name"] == "download_financial_data" for c in mock_xtdata.calls["download"])


def test_financial_data2(client, mock_xtdata):
    r = client.post(
        "/api/download/financial_data2",
        json={"stocks": ["000001.SZ"], "tables": ["Balance"]},
    )
    assert r.status_code == 200
    assert any(c["name"] == "download_financial_data2" for c in mock_xtdata.calls["download"])


@pytest.mark.parametrize("endpoint,name", [
    ("sector_data", "download_sector_data"),
    ("index_weight", "download_index_weight"),
    ("etf_info", "download_etf_info"),
    ("cb_data", "download_cb_data"),
    ("history_contracts", "download_history_contracts"),
    ("metatable_data", "download_metatable_data"),
    ("holiday_data", "download_holiday_data"),
])
def test_parameterless_downloads(client, mock_xtdata, endpoint, name):
    r = client.post(f"/api/download/{endpoint}")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert any(c["name"] == name for c in mock_xtdata.calls["download"])


def test_his_st_data(client, mock_xtdata):
    r = client.post(
        "/api/download/his_st_data",
        json={"stocks": ["000001.SZ"], "period": "1d"},
    )
    assert r.status_code == 200
    assert any(c["name"] == "download_his_st_data" for c in mock_xtdata.calls["download"])


def test_tabular_data(client, mock_xtdata):
    r = client.post(
        "/api/download/tabular_data",
        json={"tables": ["Balance"]},
    )
    assert r.status_code == 200
    assert any(c["name"] == "download_tabular_data" for c in mock_xtdata.calls["download"])
