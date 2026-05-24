"""xtquant.xtdata 全量 mock 模块。

按 qmt_bridge.server.routers 所有非交易 router 调用的 xtdata 接口进行覆盖。
返回的数据结构尽量接近真实 xtquant 的形状（DataFrame / numpy.ndarray / dict），
让 routers 的 helpers 转换函数能正确工作。

测试控制开关
============
- _basic_should_fail: 让 get_instrument_detail 返回 None
- _basic_should_hang: 让 get_instrument_detail 永远阻塞（测探测超时）
- _calendar_should_be_empty: 让 get_trading_calendar 返回空列表

通过 ``mock_xtdata`` fixture 在测试用例里切换。
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd


# ── 测试控制开关 ──────────────────────────────────────────────


_basic_should_fail = False
_basic_should_hang = False
_calendar_should_be_empty = False

# 写操作调用记录（用例可断言）
calls: dict[str, list] = {
    "download": [],
    "sector_write": [],
    "formula_write": [],
}


def reset_flags() -> None:
    global _basic_should_fail, _basic_should_hang, _calendar_should_be_empty
    _basic_should_fail = False
    _basic_should_hang = False
    _calendar_should_be_empty = False
    for k in calls:
        calls[k].clear()


# ── 基础接口 ────────────────────────────────────────────────


def get_instrument_detail(stock_code, iscomplete=False):
    if _basic_should_hang:
        time.sleep(30)
    if _basic_should_fail:
        return None
    return {
        "InstrumentID": stock_code,
        "InstrumentName": f"Mock-{stock_code}",
        "ExchangeID": "SH" if ".SH" in stock_code else "SZ",
        "OpenDate": "20200101",
        "ExpireDate": "29991231",
    }


def get_instrument_detail_list(stock_list, iscomplete=False):
    return {s: get_instrument_detail(s, iscomplete) for s in stock_list}


def get_instrument_type(stock_code):
    return {"stock": True, "index": False, "fund": False}


def get_markets():
    return ["SH", "SZ", "BJ", "CFE", "DCE", "SHFE", "CZCE"]


def get_period_list():
    return ["tick", "1m", "5m", "15m", "30m", "60m", "1d", "1w", "1mon"]


def get_stock_list_in_sector(sector, real_timetag=-1):
    presets = {
        "沪深A股": ["000001.SZ", "600000.SH", "600519.SH"],
        "沪深ETF": ["510300.SH", "159919.SZ"],
        "沪深指数": ["000001.SH", "399001.SZ"],
        "沪深转债": ["113008.SH", "128127.SZ"],
        "沪深债券": ["019733.SH", "111000.SH"],
        "沪市债券": ["019733.SH"],
        "深市债券": ["111000.SH"],  # 用真实存在的避免重复
        "沪港通": ["00700.HK"],
        "深港通": ["00388.HK"],
        "港股通": ["00700.HK", "00388.HK"],
        "沪股通": ["600519.SH"],
        "深股通": ["000001.SZ"],
    }
    return presets.get(sector, ["000001.SZ", "600000.SH"])


def get_market_last_trade_date(market):
    return "20260523"


def get_trading_calendar(market, start_time="", end_time=""):
    if _calendar_should_be_empty:
        return []
    return ["20260101", "20260102", "20260103"]


def get_trading_dates(market, start_time="", end_time="", count=-1):
    return [1735660800000, 1735747200000, 1735833600000]


def get_holidays():
    return ["20260101", "20260202", "20260203"]


def get_trading_period(stock):
    return [("09:30:00", "11:30:00"), ("13:00:00", "15:00:00")]


# ── client 对象 ─────────────────────────────────────────────


class _Client:
    def get_connect_status(self):
        return True

    def is_connected(self):
        return True

    def get_etf_info(self, code):
        return {
            "name": f"Mock ETF {code}",
            "nav": 1.234,
            "stocks": {
                "000001.SZ": {"componentVolume": 1000},
                "600000.SH": {"componentVolume": 2000},
            },
        }

    def supply_history_data2(self, stock_list, period, start_time, end_time, bson_param, callback):
        # 模拟同步完成：触发回调通知完成
        for s in stock_list:
            callback({"finished": 1, "total": 1, "stockcode": s, "message": ""})
        return False  # False 走回调分支


def get_client():
    return _Client()


def get_quote_server_status():
    return {"connected": True, "ip": "127.0.0.1"}


# ── 行情数据 ─────────────────────────────────────────────────


def _kline_df_dict(stock_list, fields=None):
    fields = fields or ["open", "high", "low", "close", "volume"]
    times = ["20260101", "20260102"]
    values = {
        "open": [10.0, 10.5], "high": [11.0, 11.2], "low": [9.5, 10.1],
        "close": [10.5, 11.0], "volume": [1000, 1100],
    }
    return {
        f: pd.DataFrame([values.get(f, [0, 0])] * len(stock_list), index=stock_list, columns=times)
        for f in fields
    }


def _stock_df_dict(stock_list):
    """{stock: DataFrame} 格式。"""
    return {
        s: pd.DataFrame(
            {"open": [10.0, 10.5], "close": [10.5, 11.0], "volume": [1000, 1100]},
            index=["20260101", "20260102"],
        )
        for s in stock_list
    }


def get_market_data(stock_list, period, start_time="", end_time="", count=-1,
                    dividend_type="none", field_list=None, fill_data=True):
    if period == "tick":
        dt = [("time", "i8"), ("price", "f8")]
        return {s: np.array([(93000000, 10.5)], dtype=dt) for s in stock_list}
    return _kline_df_dict(stock_list, field_list)


def get_market_data_ex(field_list, stock_list, period, start_time="", end_time="",
                       count=-1, dividend_type="none", fill_data=True):
    return _stock_df_dict(stock_list)


def get_market_data3(field_list, stock_list, period, start_time="", end_time="",
                     count=-1, dividend_type="none", fill_data=True):
    return _stock_df_dict(stock_list)


def get_local_data(field_list, stock_list, period, start_time="", end_time="",
                   count=-1, dividend_type="none", fill_data=True):
    return _stock_df_dict(stock_list)


def get_full_tick(code_list):
    return {c: {"lastPrice": 10.5, "volume": 1000, "askVol": [100], "bidVol": [200]} for c in code_list}


def get_full_kline(stock, period="1d", start_time="", end_time=""):
    return {"time": [20260101, 20260102], "close": [10.5, 11.0]}


def get_divid_factors(stock, start_time="", end_time=""):
    return pd.DataFrame({"factor": [1.0, 0.95]}, index=["20260101", "20260102"])


def get_fullspeed_orderbook(stock, start_time="", end_time=""):
    return {"bid": [10.4, 10.3], "ask": [10.5, 10.6]}


def get_transactioncount(stock, start_time="", end_time=""):
    return {"count": 12345}


# ── L2 数据 ────────────────────────────────────────────────


def _l2_array():
    return np.array(
        [(93000000, 10.5, 100), (93003000, 10.55, 200)],
        dtype=[("time", "i8"), ("price", "f8"), ("vol", "i8")],
    )


def get_l2_quote(field_list, stock_code, start_time="", end_time="", count=-1):
    return _l2_array()


def get_l2_order(field_list, stock_code, start_time="", end_time="", count=-1):
    return _l2_array()


def get_l2_transaction(field_list, stock_code, start_time="", end_time="", count=-1):
    return _l2_array()


def get_l2_thousand_quote(field_list, stock_code, start_time="", end_time="", count=-1):
    return _l2_array()


def get_l2_thousand_orderbook(field_list, stock_code, start_time="", end_time="", count=-1):
    return _l2_array()


def get_l2_thousand_trade(field_list, stock_code, start_time="", end_time="", count=-1):
    return _l2_array()


def get_l2thousand_queue(stock):
    return {"queue": [10, 20, 30]}


def get_broker_queue_data(stock):
    return {"brokers": ["B1", "B2"]}


def get_order_rank(stock):
    return {"rank": [1, 2, 3]}


# ── 板块写操作 ─────────────────────────────────────────────


def get_sector_list():
    return ["沪深A股", "沪深ETF", "沪深指数", "沪深转债"]


def get_sector_info(sector_name=""):
    return {"name": sector_name, "parent": "全部"}


def create_sector_folder(folder_name):
    calls["sector_write"].append(("create_folder", folder_name))
    return True


def create_sector(sector_name, parent_node):
    calls["sector_write"].append(("create", sector_name, parent_node))
    return True


def add_sector(sector_name, stocks):
    calls["sector_write"].append(("add", sector_name, list(stocks)))
    return True


def remove_stock_from_sector(sector_name, stocks):
    calls["sector_write"].append(("remove_stocks", sector_name, list(stocks)))
    return True


def remove_sector(sector_name):
    calls["sector_write"].append(("remove_sector", sector_name))
    return True


def reset_sector(sector_name, stocks):
    calls["sector_write"].append(("reset", sector_name, list(stocks)))
    return True


# ── 财务数据 ────────────────────────────────────────────────


def get_financial_data(stock_list, table_list=None, start_time="", end_time="",
                       report_type="report_time"):
    tables = table_list or ["Balance"]
    return {
        s: {
            t: pd.DataFrame([{"m_anReportDate": 20240331, "totalAssets": 1_000_000.0}])
            for t in tables
        }
        for s in stock_list
    }


def get_financial_data_ori(stock_list, table_list=None, start_time="", end_time="",
                           report_type="report_time"):
    return {s: {"raw": [1, 2, 3]} for s in stock_list}


def get_financial_table_list():
    return ["Balance", "Income", "CashFlow"]


def get_tabular_formula(stock_list, table_name, start_time="", end_time=""):
    return {"table": table_name, "rows": [{"a": 1}]}


# ── instrument 扩展 ────────────────────────────────────────


def get_ipo_info(start_time="", end_time=""):
    return [{"stock_code": "301234.SZ", "issuePrice": 30.0}]


def get_index_weight(index_code):
    return {"000001.SZ": 0.05, "600519.SH": 0.10}


def get_his_st_data(stock):
    return [{"start_date": "20200101", "end_date": "20201231"}]


# ── option ──────────────────────────────────────────────────


def get_option_detail_data(option_code):
    return {"strikePrice": 3.5, "expireDate": "20260319"}


def get_option_undl_data(undl_code):
    return [{"option_code": "10003001.SH"}]


def get_option_list(undl_code, dedate, opttype="", isavailavle=False):
    return ["10003001.SH", "10003002.SH"]


def get_his_option_list(undl_code, dedate):
    return ["10001234.SH"]


# ── futures ─────────────────────────────────────────────────


def get_main_contract(code_market, start_time="", end_time=""):
    return [{"date": "20260101", "contract": "IF2601.CFE"}]


def get_sec_main_contract(code_market, start_time="", end_time=""):
    return [{"date": "20260101", "contract": "IF2602.CFE"}]


# ── HK ──────────────────────────────────────────────────────


def get_hk_broker_dict():
    return {"6800": "BrokerA", "6900": "BrokerB"}


# ── cb ──────────────────────────────────────────────────────


def get_cb_info(stock):
    return {"conv_price": 100.0, "maturity_date": "20300101"}


# ── 公式 ────────────────────────────────────────────────────


def call_formula(formula_name, stock_code, period, start_time, end_time, count, dividend_type, **kwargs):
    return {"result": [1.0, 2.0, 3.0]}


def call_formula_batch(formula_name, stock_codes, period, start_time, end_time, count, dividend_type, **kwargs):
    return {s: {"result": [1.0]} for s in stock_codes}


def generate_index_data(index_code, stock_list, weights, period, start_time, end_time):
    return {"index": index_code, "values": [100.0, 101.0]}


def create_formula(name, file, type_):
    calls["formula_write"].append(("create", name, file, type_))
    return True


def import_formula(file):
    calls["formula_write"].append(("import", file))
    return True


def del_formula(name):
    calls["formula_write"].append(("delete", name))
    return True


def get_formulas():
    return ["MA", "MACD"]


# ── 下载接口 ────────────────────────────────────────────────


def _rec(name, **kwargs):
    calls["download"].append({"name": name, **kwargs})


def download_history_data(stock_code, period, start_time="", end_time="", incrementally=None):
    _rec("download_history_data", stock_code=stock_code, period=period)


def download_history_data2(stock_list, period, start_time="", end_time="", callback=None):
    _rec("download_history_data2", stocks=list(stock_list), period=period)
    if callback:
        for s in stock_list:
            callback({"finished": 1, "total": len(stock_list), "stockcode": s})


def download_financial_data(stock_list, table_list=None, start_time="", end_time=""):
    _rec("download_financial_data", stocks=list(stock_list))
    return True


def download_financial_data2(stock_list, table_list=None):
    _rec("download_financial_data2", stocks=list(stock_list))
    return True


def download_sector_data():
    _rec("download_sector_data")


def download_holiday_data():
    _rec("download_holiday_data")


def download_history_contracts():
    _rec("download_history_contracts")


def download_index_weight():
    _rec("download_index_weight")


def download_etf_info():
    _rec("download_etf_info")


def download_cb_data():
    _rec("download_cb_data")


def download_metatable_data():
    _rec("download_metatable_data")


def download_his_st_data(stock_list, period="1d", start_time="", end_time=""):
    _rec("download_his_st_data", stocks=list(stock_list))
    return {"ok": list(stock_list)}


def download_tabular_data(table_list):
    _rec("download_tabular_data", tables=list(table_list))
    return {"ok": list(table_list)}
