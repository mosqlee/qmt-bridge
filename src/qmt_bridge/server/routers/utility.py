"""工具类路由模块 /api/utility/*。

提供股票名称查询、代码归属市场判断、股票搜索等实用工具端点。
底层调用 xtquant.xtdata 的合约信息接口，包括：
- xtdata.get_instrument_detail()      — 获取单个合约详情（提取中文名称）
- xtdata.get_instrument_detail_list() — 批量获取合约详情
- xtdata.get_instrument_type()        — 获取合约类型
- xtdata.get_stock_list_in_sector()   — 获取板块成分股（用于搜索）
"""

from fastapi import APIRouter, Query
from xtquant import xtdata

from ..helpers import _numpy_to_python

router = APIRouter(prefix="/api/utility", tags=["utility"])


@router.get("/stock_name")
def get_stock_name(
    stock: str = Query(..., description="股票代码"),
):
    """获取股票的中文名称。

    Args:
        stock: 股票代码。

    Returns:
        stock: 股票代码。
        name: 股票中文名称。

    底层调用: xtdata.get_instrument_detail(stock)
    """
    detail = xtdata.get_instrument_detail(stock)
    # 从合约详情中提取 InstrumentName 字段作为中文名称
    name = detail.get("InstrumentName", "") if isinstance(detail, dict) else ""
    return {"stock": stock, "name": name}


@router.get("/batch_stock_name")
def get_batch_stock_name(
    stocks: str = Query(..., description="股票代码列表，逗号分隔"),
):
    """批量获取多只股票的中文名称。

    xtquant 不暴露 get_instrument_detail_list，循环 get_instrument_detail 实现。
    """
    stock_list = [s.strip() for s in stocks.split(",")]
    result: dict[str, str] = {}
    for code in stock_list:
        try:
            detail = xtdata.get_instrument_detail(code)
        except Exception:
            detail = None
        if isinstance(detail, dict):
            result[code] = detail.get("InstrumentName", "")
        else:
            result[code] = ""
    return {"data": result}


@router.get("/code_to_market")
def code_to_market(
    stock: str = Query(..., description="股票代码"),
):
    """判断股票代码所属的市场。

    通过代码后缀（如 .SH、.SZ）和合约类型判断市场归属。

    Args:
        stock: 股票代码。

    Returns:
        stock: 股票代码。
        market: 市场代码（如 SH、SZ）。
        type: 合约类型。

    底层调用: xtdata.get_instrument_type(stock)
    """
    instrument_type = xtdata.get_instrument_type(stock)
    # 从代码后缀中提取市场代码
    market = stock.split(".")[-1] if "." in stock else ""
    return {"stock": stock, "market": market, "type": instrument_type}


@router.get("/search")
def search_stocks(
    keyword: str = Query(..., description="搜索关键字（代码或名称）"),
    category: str = Query("沪深A股", description="搜索范围"),
    limit: int = Query(20, description="返回条数上限"),
):
    """按关键字搜索股票代码。

    在指定板块（类别）范围内，按代码前缀匹配搜索股票。

    Args:
        keyword: 搜索关键字（股票代码前缀或名称片段）。
        category: 搜索范围板块名称，默认 "沪深A股"。
        limit: 最多返回的结果数量。

    Returns:
        keyword: 搜索关键字。
        count: 匹配结果数量（受 limit 限制）。
        stocks: 匹配的股票代码列表。

    底层调用: xtdata.get_stock_list_in_sector(category)
    """
    # 获取指定板块的全部股票列表
    all_stocks = xtdata.get_stock_list_in_sector(category)
    keyword_upper = keyword.upper()
    # 在代码中进行大小写不敏感的关键字匹配
    matches = [s for s in all_stocks if keyword_upper in s.upper()]
    return {"keyword": keyword, "count": len(matches[:limit]), "stocks": matches[:limit]}
