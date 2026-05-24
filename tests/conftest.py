"""qmt-bridge 测试通用 fixtures 与 mock 注入。

关键技巧：在导入 ``qmt_bridge.server`` 之前用 ``sys.modules`` 把
``xtquant`` / ``xtquant.xtdata`` / ``xtquant.xtbson`` 全部替换为 mock，
让全套测试不依赖真实的 MiniQMT 终端。

借鉴自 miniqmt-data/tests/conftest.py 的实现策略。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

# 把 tests/ 加入 sys.path 以便 mock_xtdata 能被普通 import
sys.path.insert(0, str(Path(__file__).parent))

import mock_xtdata as _mock_xtdata  # noqa: E402


def _install_xtquant_mock() -> None:
    """把 mock_xtdata 注入到 xtquant 命名空间。"""
    fake_xtbson = types.ModuleType("xtbson")

    class _BSON:
        @staticmethod
        def encode(obj):
            return b""

        @staticmethod
        def decode(data):
            return {}

    fake_xtbson.BSON = _BSON
    fake_xtbson.encode = lambda *a, **kw: b""
    fake_xtbson.decode = lambda *a, **kw: {}

    xtquant_pkg = types.ModuleType("xtquant")
    xtquant_pkg.xtdata = _mock_xtdata
    xtquant_pkg.xtbson = fake_xtbson
    xtquant_pkg.__version__ = "1.0-mock"

    sys.modules["xtquant"] = xtquant_pkg
    sys.modules["xtquant.xtdata"] = _mock_xtdata
    sys.modules["xtquant.xtbson"] = fake_xtbson


_install_xtquant_mock()


@pytest.fixture(autouse=True)
def _reset_mock_flags():
    """每个用例运行前重置 mock 行为开关。"""
    _mock_xtdata.reset_flags()
    yield
    _mock_xtdata.reset_flags()


@pytest.fixture
def mock_xtdata():
    """暴露 mock 模块给用例做状态切换。"""
    return _mock_xtdata
