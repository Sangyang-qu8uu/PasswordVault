"""PasswordVault 启动入口。

默认以 Windows 托盘常驻方式运行（配合 install_windows.bat 开机自启）：
    python main.py / pythonw main.py
启动后同时打开密码库窗口（桌面快捷方式 / 手动启动用）：
    pythonw main.py --open
仅控制台运行服务（调试用）：
    python main.py --console
"""

from __future__ import annotations

import argparse


def main():
    parser = argparse.ArgumentParser(description="PasswordVault 本地密码管理器")
    parser.add_argument("--console", action="store_true", help="不显示托盘，仅控制台运行服务")
    parser.add_argument("--open", action="store_true", help="启动后自动打开密码库窗口")
    args = parser.parse_args()

    if args.console:
        from vault.server import run
        run()
    else:
        from vault.tray import run_tray
        run_tray(open_on_start=args.open)


if __name__ == "__main__":
    main()
