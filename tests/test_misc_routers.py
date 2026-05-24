"""零碎 router 测试：option / etf / cb / bond / futures / hk / utility / legacy / tabular / formula。"""

import pytest
from fastapi.testclient import TestClient

from qmt_bridge.server.app import create_app
from qmt_bridge.server.config import Settings, reset_settings


@pytest.fixture
def client():
    reset_settings(Settings())
    yield TestClient(create_app())
    reset_settings(None)


# ── option ───────────────────────────────────────────────


def test_option_detail(client):
    r = client.get("/api/option/detail", params={"option_code": "10003001.SH"})
    assert r.status_code == 200


def test_option_chain(client):
    r = client.get("/api/option/chain", params={"undl_code": "000300.SH"})
    assert r.status_code == 200


def test_option_list(client):
    r = client.get("/api/option/list", params={"undl_code": "000300.SH", "dedate": "20260319"})
    assert r.status_code == 200


def test_option_his_option_list(client):
    r = client.get("/api/option/his_option_list", params={"undl_code": "000300.SH", "dedate": "20240319"})
    assert r.status_code == 200


# ── etf ──────────────────────────────────────────────────


def test_etf_list(client):
    r = client.get("/api/etf/list")
    assert r.status_code == 200
    assert r.json()["count"] > 0


def test_etf_info(client):
    r = client.get("/api/etf/info", params={"stock": "510300.SH"})
    assert r.status_code == 200
    body = r.json()
    assert body["stock"] == "510300.SH"
    assert body["component_count"] == 2


# ── cb ───────────────────────────────────────────────────


def test_cb_list(client):
    r = client.get("/api/cb/list")
    assert r.status_code == 200
    assert r.json()["count"] > 0


def test_cb_info(client):
    r = client.get("/api/cb/info", params={"stock": "113008.SH"})
    assert r.status_code == 200


# ── bond ─────────────────────────────────────────────────


def test_bond_list(client):
    r = client.get("/api/bond/list")
    assert r.status_code == 200
    assert isinstance(r.json()["stocks"], list)


def test_bond_detail(client):
    r = client.get("/api/bond/detail", params={"stock": "019733.SH"})
    assert r.status_code == 200


# ── futures ──────────────────────────────────────────────


def test_main_contract(client):
    r = client.get("/api/futures/main_contract", params={"code_market": "IF.CFE"})
    assert r.status_code == 200


def test_sec_main_contract(client):
    r = client.get("/api/futures/sec_main_contract", params={"code_market": "IF.CFE"})
    assert r.status_code == 200


# ── hk ───────────────────────────────────────────────────


def test_hk_stock_list(client):
    r = client.get("/api/hk/stock_list")
    assert r.status_code == 200


def test_hk_connect_stocks_north(client):
    r = client.get("/api/hk/connect_stocks", params={"connect_type": "north"})
    assert r.status_code == 200
    assert r.json()["connect_type"] == "north"


def test_hk_connect_stocks_south(client):
    r = client.get("/api/hk/connect_stocks", params={"connect_type": "south"})
    assert r.status_code == 200


def test_hk_broker_dict(client):
    r = client.get("/api/hk/broker_dict")
    assert r.status_code == 200


# ── utility ──────────────────────────────────────────────


def test_stock_name(client):
    r = client.get("/api/utility/stock_name", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    assert "Mock" in r.json()["name"]


def test_batch_stock_name(client):
    r = client.get("/api/utility/batch_stock_name", params={"stocks": "000001.SZ,600000.SH"})
    assert r.status_code == 200
    assert "000001.SZ" in r.json()["data"]


def test_code_to_market(client):
    r = client.get("/api/utility/code_to_market", params={"stock": "000001.SZ"})
    assert r.status_code == 200
    assert r.json()["market"] == "SZ"


def test_search(client):
    r = client.get("/api/utility/search", params={"keyword": "000001"})
    assert r.status_code == 200


# ── legacy ───────────────────────────────────────────────


def test_legacy_history(client):
    r = client.get("/api/history", params={"stock": "000001.SZ", "count": 10})
    assert r.status_code == 200
    assert r.json()["stock"] == "000001.SZ"


def test_legacy_batch_history(client):
    r = client.get("/api/batch_history", params={"stocks": "000001.SZ,600000.SH"})
    assert r.status_code == 200


def test_legacy_full_tick(client):
    r = client.get("/api/full_tick", params={"stocks": "000001.SH"})
    assert r.status_code == 200


def test_legacy_sector_stocks(client):
    r = client.get("/api/sector_stocks", params={"sector": "沪深A股"})
    assert r.status_code == 200


def test_legacy_instrument_detail(client):
    r = client.get("/api/instrument_detail", params={"stock": "000001.SZ"})
    assert r.status_code == 200


# ── tabular ──────────────────────────────────────────────


def test_tabular_data(client):
    r = client.get("/api/tabular/data", params={"table_name": "Balance"})
    assert r.status_code == 200


def test_tabular_tables(client):
    r = client.get("/api/tabular/tables")
    assert r.status_code == 200
    assert isinstance(r.json()["tables"], list)


def test_tabular_formula(client):
    r = client.get("/api/tabular/formula", params={"table_name": "MyFormula"})
    assert r.status_code == 200


# ── formula ──────────────────────────────────────────────


def test_formula_call(client):
    r = client.post(
        "/api/formula/call",
        json={"formula_name": "MA", "stock_code": "000001.SZ"},
    )
    assert r.status_code == 200


def test_formula_call_batch(client):
    r = client.post(
        "/api/formula/call_batch",
        json={"formula_name": "MA", "stock_codes": ["000001.SZ", "600000.SH"]},
    )
    assert r.status_code == 200


def test_formula_generate_index(client):
    r = client.post(
        "/api/formula/generate_index_data",
        json={
            "index_code": "MYIDX",
            "stocks": ["000001.SZ"],
            "weights": [1.0],
            "period": "1d",
        },
    )
    assert r.status_code == 200


def test_formula_create(client, mock_xtdata):
    r = client.post(
        "/api/formula/create",
        json={"formula_name": "MA20", "formula_file": "/tmp/MA20.exp"},
    )
    assert r.status_code == 200
    assert any(c[0] == "create" for c in mock_xtdata.calls["formula_write"])


def test_formula_import(client, mock_xtdata):
    r = client.post("/api/formula/import", json={"formula_file": "/tmp/f.exp"})
    assert r.status_code == 200
    assert any(c[0] == "import" for c in mock_xtdata.calls["formula_write"])


def test_formula_delete(client, mock_xtdata):
    r = client.delete("/api/formula/delete", params={"formula_name": "MA20"})
    assert r.status_code == 200
    assert any(c[0] == "delete" for c in mock_xtdata.calls["formula_write"])


def test_formula_list(client):
    r = client.get("/api/formula/list")
    assert r.status_code == 200
