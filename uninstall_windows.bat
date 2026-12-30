@echo off
setlocal
title PasswordVault 卸载

echo ================================================
echo    PasswordVault 卸载快捷方式
echo ================================================
echo.
echo 本操作只移除桌面、开始菜单和开机自启的快捷方式，
echo 不会删除你的密码库、备份和运行环境，数据可以放心。
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "$dirs=@([Environment]::GetFolderPath('Startup'),[Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs')); foreach($d in $dirs){ $lnk=Join-Path $d 'PasswordVault.lnk'; if(Test-Path -LiteralPath $lnk){ Remove-Item -LiteralPath $lnk -Force; Write-Output ('Removed: '+$lnk) } }"
if errorlevel 1 (
  echo [操作失败] 请右键本文件，选择「以管理员身份运行」后重试。
  pause
  exit /b 1
)

echo.
echo 已完成。如果密码库窗口还开着，请右键屏幕右下角托盘图标选择「退出」。
echo 日后想重新使用，双击 install_windows.bat 即可再次安装。
echo.
pause
