@echo off
REM ============================================================
REM  QMT Bridge 快速启动脚本（Windows）
REM
REM  用法：双击此文件，或在 cmd 里运行 serve.bat
REM        Ctrl+C 停止；关闭窗口即下线服务
REM
REM  做了什么：
REM   1. 激活 conda 环境 miniqmt（xtquant 依赖在这里面）
REM   2. 切到本仓库根目录（即本 .bat 所在目录）
REM   3. 杀掉已经占用 :8765 的旧进程（防止 "address already in use"）
REM   4. 启动 qmt-bridge API 服务，含 watchdog（如果 .env 启用）
REM ============================================================

setlocal
title QMT Bridge Server (port 8765)

REM ---- 配置区，按需改 ----
set "CONDA_ACTIVATE=C:\Users\89300\miniconda3\Scripts\activate.bat"
set "ENV_NAME=miniqmt"
set "PORT=8765"
set "LOG_LEVEL=info"
REM ------------------------

REM 切到本 bat 所在目录（项目根）
cd /d "%~dp0"

REM 激活 conda 环境
call "%CONDA_ACTIVATE%" %ENV_NAME%
if errorlevel 1 (
    echo [ERROR] 无法激活 conda 环境 "%ENV_NAME%"
    echo         请检查 CONDA_ACTIVATE 路径或 ENV_NAME 名称
    pause
    exit /b 1
)

REM 检查并清理占用 PORT 的旧进程
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%PORT% " ^| findstr "LISTENING"') do (
    echo [INFO] 端口 %PORT% 被 PID %%a 占用，正在终止...
    taskkill /F /PID %%a >nul 2>&1
)

echo ============================================================
echo  Starting QMT Bridge on port %PORT% (log-level=%LOG_LEVEL%)
echo  Working dir: %CD%
echo  Ctrl+C to stop
echo ============================================================
echo.

python -m qmt_bridge.server.cli --port %PORT% --log-level %LOG_LEVEL%

echo.
echo [INFO] qmt-bridge 已退出（exit code: %errorlevel%）
pause
