"""港股通路由模块 /api/hk/*。

提供港股通（沪港通、深港通）相关股票列表查询端点。
底层调用 xtquant.xtdata 的板块查询接口获取港股通标的列表：
- xtdata.get_stock_list_in_sector("沪港通")  — 获取沪港通标的
- xtdata.get_stock_list_in_sector("深港通")  — 获取深港通标的
- xtdata.get_stock_list_in_sector("港股通")  — 获取港股通标的（南向）
- xtdata.get_stock_list_in_sector("沪股通")  — 获取沪股通标的（北向）
- xtdata.get_stock_list_in_sector("深股通")  — 获取深股通标的（北向）
"""

from fastapi import APIRouter, Query
from xtquant import xtdata

from .._xtcompat import safe_call
from ..helpers import _numpy_to_python

router = APIRouter(prefix="/api/hk", tags=["hk"])


def _safe_sector_stocks(*sectors: str) -> list[str]:
    out: list[str] = []
    for s in sectors:
        try:
            out.extend(xtdata.get_stock_list_in_sector(s) or [])
        except Exception:
            continue
    return out


@router.get("/stock_list")
def get_hk_stock_list():
    """获取全部港股通标的列表（沪港通 + 深港通），板块不存在时返回空。"""
    stock_list = _safe_sector_stocks("沪港通", "深港通")
    return {"count": len(stock_list), "stocks": stock_list}


@router.get("/connect_stocks")
def get_hk_connect_stocks(
    connect_type: str = Query("north", description="通道类型: north(北向)/south(南向)"),
):
    """按通道方向获取互联互通标的列表，板块不存在时返回空。"""
    if connect_type == "south":
        stock_list = _safe_sector_stocks("港股通")
    else:
        stock_list = _safe_sector_stocks("沪股通", "深股通")
    return {"connect_type": connect_type, "count": len(stock_list), "stocks": stock_list}


@router.get("/broker_dict")
def get_hk_broker_dict():
    """港股经纪商字典 → xtdata.get_hk_broker_dict()（缺失时 available=false）。"""
    if not hasattr(xtdata, "get_hk_broker_dict"):
        return {"available": False, "data": None}
    raw = safe_call(xtdata, "get_hk_broker_dict", default=None)
    return {"available": True, "data": _numpy_to_python(raw)}
