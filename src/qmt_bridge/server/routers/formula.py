"""公式计算路由模块 /api/formula/*。

提供技术指标公式调用、批量计算、自定义指数生成等端点。
新增公式管理端点（create / import / delete / list）。
"""

from fastapi import APIRouter, Query
from xtquant import xtdata

from .._xtcompat import safe_call
from ..helpers import _numpy_to_python, ok_response
from ..models import (
    CallFormulaBatchRequest,
    CallFormulaRequest,
    CreateFormulaRequest,
    GenerateIndexDataRequest,
    ImportFormulaRequest,
)

router = APIRouter(prefix="/api/formula", tags=["formula"])


def _call_xtdata_or_client(fn_name: str, client_method: str | None, *args, **kwargs):
    """优先调 xtdata.<fn>，缺失时尝试 xtdata.get_client().<method>。"""
    if hasattr(xtdata, fn_name):
        result = safe_call(xtdata, fn_name, *args, default=None, **kwargs)
        return {"available": True, "data": _numpy_to_python(result)}
    if client_method:
        try:
            client = xtdata.get_client()
            method = getattr(client, client_method, None)
            if method is not None:
                return {"available": True, "data": _numpy_to_python(method(*args, **kwargs))}
        except Exception:
            pass
    return {"available": False, "data": None}


@router.post("/call")
def call_formula(req: CallFormulaRequest):
    """对单只股票调用公式计算（xtquant 不暴露模块级 call_formula 时降级用 client.callFormula）。"""
    return _call_xtdata_or_client(
        "call_formula", "callFormula",
        req.formula_name, req.stock_code,
        req.period, req.start_time, req.end_time,
        req.count, req.dividend_type, **req.params,
    )


@router.post("/call_batch")
def call_formula_batch(req: CallFormulaBatchRequest):
    """对多只股票批量调用公式计算（缺失时 available=false）。"""
    return _call_xtdata_or_client(
        "call_formula_batch", None,
        req.formula_name, req.stock_codes,
        req.period, req.start_time, req.end_time,
        req.count, req.dividend_type, **req.params,
    )


@router.post("/generate_index_data")
def generate_index_data(req: GenerateIndexDataRequest):
    """生成自定义指数数据（缺失时 available=false）。"""
    return _call_xtdata_or_client(
        "generate_index_data", None,
        req.index_code, req.stock_list, req.weights,
        req.period, req.start_time, req.end_time,
    )


# ---------------------------------------------------------------------------
# 公式管理端点（新增）
# ---------------------------------------------------------------------------


def _formula_admin(fn_name: str, *args, **kwargs):
    """公式管理类 API 在多数 xtquant 版本不存在，统一降级。"""
    if not hasattr(xtdata, fn_name):
        return ok_response(None, available=False)
    result = safe_call(xtdata, fn_name, *args, default=None, **kwargs)
    return ok_response(_numpy_to_python(result), available=True)


@router.post("/create")
def create_formula(req: CreateFormulaRequest):
    """创建公式（xtquant 通常不暴露此接口，缺失时 available=false）。"""
    return _formula_admin("create_formula", req.formula_name, req.formula_file, req.formula_type)


@router.post("/import")
def import_formula(req: ImportFormulaRequest):
    """导入公式（同上，缺失时 available=false）。"""
    return _formula_admin("import_formula", req.formula_file)


@router.delete("/delete")
def del_formula(
    formula_name: str = Query(..., description="公式名称"),
):
    """删除公式（同上，缺失时 available=false）。"""
    return _formula_admin("del_formula", formula_name)


@router.get("/list")
def get_formulas():
    """获取公式列表（同上，缺失时 available=false 且 data=null）。"""
    return _formula_admin("get_formulas")
