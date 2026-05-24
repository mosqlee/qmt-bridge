"""/api/tick/* 路由测试。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


@pytest.mark.parametrize("endpoint", [
    "l2_quote",
    "l2_order",
    "l2_transaction",
    "l2_thousand_quote",
    "l2_thousand_orderbook",
    "l2_thousand_trade",
])
def test_l2_endpoints(client, endpoint):
    r = client.get(f"/api/tick/{endpoint}", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    body = r.json()
    assert body["stock"] == "000001.SZ"
    assert "data" in body


@pytest.mark.parametrize("endpoint", ["l2_thousand_queue", "broker_queue", "order_rank"])
def test_extra_endpoints(client, endpoint):
    r = client.get(f"/api/tick/{endpoint}", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    assert r.json()["stock"] == "000001.SZ"
