@echo off
rem 双击启动中联银行演示（Windows）。Double-click to start the Central Union Bank demo on Windows.
rem Options are passed on to scripts\start.py: --local (this computer only), --port N, --rebuild.
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 if exist "%USERPROFILE%\.local\bin\uv.exe" set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 (
  echo 需要 uv（Python 工具，会自动准备 Python 3.11）。
  echo   uv ^(the Python tool; it fetches Python 3.11 itself^) is needed.
  set /p answer="现在用官方脚本安装吗？Install it now with the official script (astral.sh)? [y/N] "
  if /i "!answer!"=="y" (
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    set "PATH=%USERPROFILE%\.local\bin;!PATH!"
  ) else (
    echo 请先安装 uv：https://docs.astral.sh/uv/   Install uv first: https://docs.astral.sh/uv/
    pause
    exit /b 1
  )
)

uv run --project backend python scripts\start.py %*
pause
