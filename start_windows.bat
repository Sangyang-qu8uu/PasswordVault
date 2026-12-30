@echo off
setlocal
title PasswordVault 启动
set "ROOT=%~dp0"

echo 正在启动 PasswordVault 本地密码库，请稍候...

set "PY_CMD="
py -3 -c "import sys" >nul 2>nul && set "PY_CMD=py -3"
if not defined PY_CMD (
  python -c "import sys" >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD goto :no_python

if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo 首次运行，正在准备运行环境，大约需要 1 分钟...
  %PY_CMD% -m venv "%ROOT%.venv"
  if errorlevel 1 goto :fail
)

"%ROOT%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%ROOT%requirements.txt"
if errorlevel 1 goto :fail

start "" "%ROOT%.venv\Scripts\pythonw.exe" "%ROOT%main.py" --open
echo 已启动，请稍等片刻，密码库窗口会自动打开。
echo 若想以后开机自动运行，请双击 install_windows.bat 完成一次安装。
pause
exit /b 0

:no_python
echo [无法启动] 这台电脑还没有安装 Python。
echo 请先到 https://www.python.org/downloads/ 安装，并勾选 "Add Python to PATH"。
echo 已为你打开下载页面，装好后重新双击本文件。
start "" "https://www.python.org/downloads/"
pause
exit /b 1

:fail
echo [启动失败] 请检查网络后重试，或右键本文件选择「以管理员身份运行」。
pause
exit /b 1
