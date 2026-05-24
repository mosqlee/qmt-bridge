"""系统元数据路由模块 /api/meta/*。

提供市场列表、K线周期列表、证券列表、服务版本、连接状态等系统级元数据端点。
底层调用 xtquant.xtdata 的元数据接口，包括：
- xtdata.get_markets()                — 获取所有市场列表
- xtdata.get_period_list()            — 获取支持的 K 线周期列表
- xtdata.get_stock_list_in_sector()   — 按类别获取证券列表
- xtdata.get_market_last_trade_date() — 获取市场最近交易日
- xtdata.get_client()                 — 获取客户端连接对象
- xtdata.get_quote_server_status()    — 获取行情服务器状态
"""

import asyncio
from functools import partial

from fastapi import APIRouter, Depends, HTTPException, Query, status
from xtquant import xtdata

from .._xtcompat import HARDCODED_MARKETS, HARDCODED_PERIODS, safe_call
from ..config import Settings, get_settings
from ..health import full_health_report, restart_miniqmt
from ..helpers import _numpy_to_python
from ..security import require_api_key

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("/markets")
def get_markets():
    """获取所有支持的市场列表。

    xtquant 不暴露 get_markets 接口，使用 hardcoded 常量返回。
    """
    raw = safe_call(xtdata, "get_markets", default=None)
    if raw is None:
        return {"markets": list(HARDCODED_MARKETS)}
    return {"markets": _numpy_to_python(raw)}


@router.get("/period_list")
def get_period_list():
    """获取所有支持的 K 线周期列表。

    xtquant 不暴露 get_period_list 接口，使用 hardcoded 常量返回。
    """
    raw = safe_call(xtdata, "get_period_list", default=None)
    if raw is None:
        return {"periods": list(HARDCODED_PERIODS)}
    return {"periods": _numpy_to_python(raw)}


@router.get("/stock_list")
def get_stock_list(
    category: str = Query(
        ...,
        description="证券类别，如 沪深A股 / 上证A股 / 深证A股 / 北证A股 / 沪深ETF / 沪深指数",
    ),
):
    """按类别获取证券代码列表。

    Args:
        category: 证券类别名称（即板块名称），如 "沪深A股"、"沪深ETF"。

    Returns:
        category: 查询的类别名称。
        count: 证券数量。
        stocks: 证券代码列表。

    底层调用: xtdata.get_stock_list_in_sector(category)
    """
    stock_list = xtdata.get_stock_list_in_sector(category)
    return {"category": category, "count": len(stock_list), "stocks": stock_list}


@router.get("/last_trade_date")
def get_last_trade_date(
    market: str = Query(..., description="市场代码，如 SH / SZ"),
):
    """获取指定市场的最近交易日。

    xtquant 不暴露 get_market_last_trade_date，
    通过 get_trading_dates(market, count=1) 派生。
    """
    direct = safe_call(xtdata, "get_market_last_trade_date", market, default=None)
    if direct is not None:
        return {"market": market, "last_trade_date": direct}
    dates = safe_call(xtdata, "get_trading_dates", market, count=1, default=[]) or []
    dates_py = _numpy_to_python(dates)
    return {
        "market": market,
        "last_trade_date": dates_py[-1] if dates_py else None,
    }


# ---------------------------------------------------------------------------
# 系统状态监控端点
# ---------------------------------------------------------------------------


@router.get("/version")
def get_server_version():
    """获取 QMT Bridge 服务端版本号。

    Returns:
        version: 服务端版本字符串。
    """
    from ..._version import __version__

    return {"version": __version__}


@router.get("/xtdata_version")
def get_xtdata_version():
    """获取 xtquant/xtdata 库版本号。

    Returns:
        xtdata_version: xtquant 库的版本字符串，获取失败时返回 "unknown"。
    """
    try:
        import xtquant
        version = getattr(xtquant, "__version__", "unknown")
    except Exception:
        version = "unknown"
    return {"xtdata_version": version}


@router.get("/connection_status")
def get_connection_status():
    """检查 xtdata 与行情服务器的连接状态。

    Returns:
        connected: 布尔值，表示是否已连接。
        error: 连接异常时的错误信息（可选）。

    底层调用: xtdata.get_client().get_connect_status()
    """
    try:
        status = xtdata.get_client().get_connect_status()
        return {"connected": status}
    except Exception as e:
        return {"connected": False, "error": str(e)}


@router.get("/health")
async def health_check(settings: Settings = Depends(get_settings)):
    """健康检查端点。

    校验 MiniQMT 主进程、xtdata 基础连接与数据新鲜度，
    返回结构化诊断信息供监控系统消费。

    Returns:
        status: "ok" 表示全部健康；"degraded" 表示存在问题。
        miniqmt_process: "running" / "dead"
        xtdata_basic: "ok" / "failed"
        xtdata_latest_data: "ok" / "stale"
        issues: 不健康项的列表（健康时为空）
        xtdata_error: xtdata 调用异常或超时信息（可选）

    向后兼容：旧版仅返回 ``{"status": "ok"}``，新版保留同名字段
    （healthy 时仍为 "ok"），原有探活脚本无需修改。
    """
    loop = asyncio.get_running_loop()
    report = await loop.run_in_executor(
        None,
        partial(
            full_health_report,
            process_name=settings.mini_qmt_process_name,
            timeout=settings.xtdata_probe_timeout,
        ),
    )
    return report.to_legacy_dict()


@router.post("/restart-miniqmt")
async def restart_miniqmt_endpoint(
    settings: Settings = Depends(get_settings),
    _api_key: str = Depends(require_api_key),
):
    """重启 MiniQMT 客户端并执行自动登录恢复 xtdata 连接。

    用于 xtquant C 扩展状态损坏（如 BSON 断言崩溃）后的自愈：
    1. taskkill 现有 XtMiniQmt.exe
    2. 启动 MiniQMT 主程序
    3. 调用 scripts/auto_login.py 自动登录
    4. 探测 xtdata 验证恢复

    需要服务端配置 ``QMT_BRIDGE_API_KEY`` 与 ``QMT_BRIDGE_MINI_QMT_EXE``。
    密码可选：配置 ``QMT_BRIDGE_QMT_PASSWORD`` 后会自动登录，否则只启动。

    Returns:
        success: 重启与恢复是否成功
        steps: 每一步的执行结果（即使失败也返回，便于排错）
        xtdata_basic / xtdata_latest_data: 重启后的探测结果
        error: 失败原因（成功时为 null）

    Raises:
        HTTPException 400: ``mini_qmt_exe`` 未配置
        HTTPException 401/503: API Key 校验失败
    """
    if not settings.mini_qmt_exe:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QMT_BRIDGE_MINI_QMT_EXE 未配置，无法执行重启",
        )
    report = await restart_miniqmt(settings)
    return report.to_dict()


@router.get("/quote_server_status")
def get_quote_server_status():
    """获取行情服务器的详细连接状态。

    xtquant 不一定暴露 get_quote_server_status，缺失时降级用
    ``client.get_server_tag()`` 与 ``client.is_connected()`` 派生。
    """
    if hasattr(xtdata, "get_quote_server_status"):
        try:
            status = xtdata.get_quote_server_status()
            return {"available": True, "data": _numpy_to_python(status)}
        except Exception as e:
            return {"available": True, "error": str(e)}
    try:
        client = xtdata.get_client()
        return {
            "available": False,
            "data": {
                "connected": client.is_connected() if hasattr(client, "is_connected") else None,
                "server_tag": client.get_server_tag() if hasattr(client, "get_server_tag") else None,
            },
        }
    except Exception as e:
        return {"available": False, "error": str(e)}
