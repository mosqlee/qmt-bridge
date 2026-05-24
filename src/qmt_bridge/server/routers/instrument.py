"""合约信息路由模块 /api/instrument/*。

提供合约详情、合约类型、IPO 信息、指数权重、ST 历史等端点。
底层调用 xtquant.xtdata 的合约信息接口，包括：
- xtdata.get_instrument_detail_list()  — 批量获取合约详情
- xtdata.get_instrument_type()         — 获取合约类型
- xtdata.get_ipo_info()                — 获取新股 IPO 信息
- xtdata.get_index_weight()            — 获取指数成分股权重
- xtdata.get_his_st_data()             — 获取历史 ST 状态数据
"""

from fastapi import APIRouter, Query
from xtquant import xtdata

from .._xtcompat import safe_call
from ..helpers import _numpy_to_python

router = APIRouter(prefix="/api/instrument", tags=["instrument"])


@router.get("/detail_list")
def get_instrument_detail_list(
    stocks: str = Query(..., description="股票代码列表，逗号分隔"),
    iscomplete: bool = Query(False, description="是否返回完整信息"),
):
    """批量获取合约详情信息。

    xtquant 不暴露 get_instrument_detail_list，
    通过循环 get_instrument_detail 实现。
    """
    stock_list = [s.strip() for s in stocks.split(",")]
    raw = safe_call(xtdata, "get_instrument_detail_list", stock_list, iscomplete=iscomplete, default=None)
    if raw is None:
        raw = {s: xtdata.get_instrument_detail(s, iscomplete) for s in stock_list}
    return {"data": _numpy_to_python(raw)}


@router.get("/type")
def get_instrument_type(
    stock: str = Query(..., description="股票代码，如 600000.SH"),
):
    """获取合约类型。

    Args:
        stock: 股票代码。

    Returns:
        stock: 股票代码。
        type: 合约类型字符串（如 stock、index、fund 等）。

    底层调用: xtdata.get_instrument_type(stock)
    """
    raw = xtdata.get_instrument_type(stock)
    return {"stock": stock, "type": raw}


@router.get("/ipo_info")
def get_ipo_info(
    start_time: str = Query("", description="开始时间"),
    end_time: str = Query("", description="结束时间"),
):
    """获取新股 IPO 信息（xtquant 版本不一定暴露此接口，缺失时返回 available=false）。"""
    if not hasattr(xtdata, "get_ipo_info"):
        return {"available": False, "data": []}
    raw = safe_call(xtdata, "get_ipo_info", start_time=start_time, end_time=end_time, default=[])
    return {"available": True, "data": _numpy_to_python(raw)}


@router.get("/index_weight")
def get_index_weight(
    index_code: str = Query(..., description="指数代码，如 000300.SH"),
):
    """获取指数成分股权重。

    Args:
        index_code: 指数代码，如 000300.SH（沪深300）。

    Returns:
        index_code: 指数代码。
        data: 成分股权重数据。

    底层调用: xtdata.get_index_weight(index_code)
    """
    raw = xtdata.get_index_weight(index_code)
    return {"index_code": index_code, "data": _numpy_to_python(raw)}


@router.get("/his_st_data")
def get_his_st_data(
    stock: str = Query(..., description="股票代码"),
):
    """获取股票的历史 ST 状态数据（xtquant 版本不一定暴露，缺失时 available=false）。"""
    if not hasattr(xtdata, "get_his_st_data"):
        return {"stock": stock, "available": False, "data": None}
    raw = safe_call(xtdata, "get_his_st_data", stock, default=None)
    return {"stock": stock, "available": True, "data": _numpy_to_python(raw)}
