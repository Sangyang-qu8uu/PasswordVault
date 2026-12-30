@echo off
setlocal
title PasswordVault 一键安装
set "ROOT=%~dp0"

echo ================================================
echo    PasswordVault 本地密码库 - 一键安装
echo ================================================
echo.
echo 本程序会把 PasswordVault 安装为开机自动运行，
echo 并在桌面和开始菜单创建快捷方式。密码库数据只保存在本机。
echo.

set "PY_CMD="
py -3 -c "import sys" >nul 2>nul && set "PY_CMD=py -3"
if not defined PY_CMD (
  python -c "import sys" >nul 2>nul && set "PY_CMD=python"
)
if not defined PY_CMD goto :no_python

%PY_CMD% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto :old_python

if not exist "%ROOT%.venv\Scripts\python.exe" (
  echo [1/3] 首次运行，正在准备运行环境，大约需要 1 分钟，请稍候...
  %PY_CMD% -m venv "%ROOT%.venv"
  if errorlevel 1 goto :fail
) else (
  echo [1/3] 运行环境已就绪
)

echo [2/3] 正在检查并补齐所需组件...
"%ROOT%.venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "%ROOT%requirements.txt"
if errorlevel 1 goto :fail

echo [3/3] 正在创建开机自启与桌面快捷方式...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $root='%ROOT%'; $pyw=Join-Path $root '.venv\Scripts\pythonw.exe'; $ico=Join-Path $root 'vault\web\vault.ico'; $ws=New-Object -ComObject WScript.Shell; $items=@([pscustomobject]@{Dir=[Environment]::GetFolderPath('Startup');Extra=''},[pscustomobject]@{Dir=[Environment]::GetFolderPath('Desktop');Extra=' --open'},[pscustomobject]@{Dir=[Environment]::GetFolderPath('Programs');Extra=' --open'}); foreach($it in $items){ $lnk=Join-Path $it.Dir 'PasswordVault.lnk'; $s=$ws.CreateShortcut($lnk); $s.TargetPath=$pyw; $s.Arguments=[char]34+$root.TrimEnd('\')+'\main.py'+[char]34+$it.Extra; $s.WorkingDirectory=$root.TrimEnd('\'); $s.IconLocation=$ico+',0'; $s.Description='PasswordVault 本地密码库'; $s.Save() }; Write-Output 'OK'"
if errorlevel 1 goto :fail

echo.
echo ================================================
echo    安装完成！
echo ================================================
echo.
echo  以后开机自动在后台运行，不用再打开这个安装文件。
echo  按 Ctrl+Alt+P（若被占用会自动换键，以托盘提示为准）
echo  或双击桌面「PasswordVault」图标即可打开密码库。
echo  首次打开时输入你自己设定的主密码，即会创建密码库。
echo  详细用法请看项目里的《使用说明.md》或托盘右键菜单。
echo.
echo 正在为你打开一次密码库窗口...
start "" "%ROOT%.venv\Scripts\pythonw.exe" "%ROOT%main.py" --open
pause
exit /b 0

:no_python
echo [无法继续] 这台电脑还没有安装 Python 运行环境。
echo 请按下面步骤操作，完成后重新双击本文件：
echo   1. 打开 https://www.python.org/downloads/ 下载并安装 Python
echo   2. 安装时务必勾选 "Add Python to PATH"（添加到路径）
echo   3. 安装完成后重新运行 install_windows.bat
echo.
echo 已为你打开 Python 官方下载页面...
start "" "https://www.python.org/downloads/"
pause
exit /b 1

:old_python
echo [无法继续] 检测到的 Python 版本过旧，需要 Python 3.10 或更新版本。
echo 请到 https://www.python.org/downloads/ 安装最新版后重新运行本文件。
pause
exit /b 1

:fail
echo.
echo [安装失败] 可能是网络无法连接、权限不足或安全软件拦截。
echo 请检查网络后重新右键本文件，选择「以管理员身份运行」。
echo 若仍失败，请把窗口中的报错信息发给作者 Sangy。
echo.
pause
exit /b 1
