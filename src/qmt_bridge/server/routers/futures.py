"""期货数据路由模块 /api/futures/*。

提供期货主力合约和次主力合约的查询端点。
底层调用 xtquant.xtdata 的期货接口，包括：
- xtdata.get_main_contract()      — 获取主力合约（按持仓量/成交量确定）
- xtdata.get_sec_main_contract()  — 获取次主力合约
"""

from fastapi import APIRouter, Query
from xtquant import xtdata

from .._xtcompat import safe_call
from ..helpers import _numpy_to_python

router = APIRouter(prefix="/api/futures", tags=["futures"])


@router.get("/main_contract")
def get_main_contract(
    code_market: str = Query(..., description="品种市场代码，如 IF.CFE"),
    start_time: str = Query("", description="开始时间（部分 xtquant 版本不支持，已忽略）"),
    end_time: str = Query("", description="结束时间（同上）"),
):
    """获取期货品种的主力合约。

    本机 xtquant.get_main_contract(code_market) 只接 1 个参数，
    start_time / end_time 仅供向后兼容，不会传入底层。
    """
    raw = xtdata.get_main_contract(code_market)
    return {"code_market": code_market, "data": _numpy_to_python(raw)}


@router.get("/sec_main_contract")
def get_sec_main_contract(
    code_market: str = Query(..., description="品种市场代码，如 IF.CFE"),
    start_time: str = Query("", description="开始时间"),
    end_time: str = Query("", description="结束时间"),
):
    """获取次主力合约。

    多数 xtquant 版本不暴露此接口，缺失时返回 available=false。
    """
    if not hasattr(xtdata, "get_sec_main_contract"):
        return {"code_market": code_market, "available": False, "data": None}
    raw = safe_call(xtdata, "get_sec_main_contract", code_market, default=None)
    return {"code_market": code_market, "available": True, "data": _numpy_to_python(raw)}
