"""xtquant.xtdata mock module（移植自 miniqmt-data，按 qmt-bridge 需求精简）。

测试时通过 ``conftest.py`` 把本模块注入 ``sys.modules["xtquant.xtdata"]``，
让所有 ``from xtquant import xtdata`` 都拿到这份 mock，
从而不依赖真实的 MiniQMT 终端。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# ── 测试控制开关 ──────────────────────────────────────────────


# 让 probe_xtdata 走"失败"分支：basic 不通过
_basic_should_fail = False
# 让 probe_xtdata 走"卡死"分支：调用直接 sleep 久一些
_basic_should_hang = False
# 让 get_trading_calendar 返回空，模拟数据不新鲜
_calendar_should_be_empty = False


def reset_flags() -> None:
    global _basic_should_fail, _basic_should_hang, _calendar_should_be_empty
    _basic_should_fail = False
    _basic_should_hang = False
    _calendar_should_be_empty = False


# ── 基础接口 mock ────────────────────────────────────────────


def get_instrument_detail(stock_code, iscomplete=False):
    if _basic_should_hang:
        import time

        time.sleep(30)  # 超过 probe 默认 timeout
    if _basic_should_fail:
        return None
    return {
        "InstrumentID": stock_code,
        "InstrumentName": "Mock Stock",
        "ExchangeID": "SH" if ".SH" in stock_code else "SZ",
    }


def get_trading_calendar(market, start_time="", end_time=""):
    if _calendar_should_be_empty:
        return []
    return ["20260101", "20260102", "20260103"]


def get_markets():
    return ["SH", "SZ"]


def get_period_list():
    return ["1d", "1m", "tick"]


def get_stock_list_in_sector(sector):
    return ["000001.SZ", "600519.SH"]


def get_market_last_trade_date(market):
    return "20260523"


class _Client:
    def get_connect_status(self):
        return True


def get_client():
    return _Client()


def get_quote_server_status():
    return {"connected": True}


# ── 其它接口（按 qmt-bridge router 实际调用按需补齐） ──


def get_full_tick(codes):
    return {code: {"lastPrice": 10.5} for code in codes}


def get_market_data(stock_list, period, start_time="", end_time="", count=-1,
                    dividend_type="none", field_list=None, fill_data=True):
    if period == "tick":
        dtype = [("time", "i8"), ("price", "f8")]
        return {s: np.array([(93000000, 10.5)], dtype=dtype) for s in stock_list}
    times = ["20260101", "20260102"]
    fields = {
        "time": [20260101, 20260102],
        "open": [10.0, 10.5],
        "close": [10.5, 11.0],
    }
    return {
        f: pd.DataFrame([v for _ in stock_list], index=stock_list, columns=times)
        for f, v in fields.items()
    }


def download_history_data(stock_code, period, start_time="", end_time="", incrementally=None):
    pass
