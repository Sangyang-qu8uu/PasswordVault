"""Windows 托盘常驻与全局热键（Ctrl+Alt+P 唤起密码库）。

依赖 pystray + Pillow；Win32 热键使用标准库 ctypes，无需额外包。
后台常驻只表示服务在等待主密码，解锁状态仍受 30 分钟自动锁定约束。
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from ctypes import wintypes
from http.server import ThreadingHTTPServer
from pathlib import Path

import pystray
from PIL import Image

from . import config
from .server import Handler, SESSION

ICON_PATH = Path(__file__).resolve().parent / "web" / "vault.ico"
GUIDE_PATH = Path(__file__).resolve().parent.parent / "使用说明.md"

HOTKEY_ID = 1
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
VK_P = 0x50
VK_V = 0x56
HOTKEY_CANDIDATES = [
    (MOD_CONTROL | MOD_ALT, VK_P, "Ctrl+Alt+P"),
    (MOD_CONTROL | MOD_ALT, VK_V, "Ctrl+Alt+V"),
    (MOD_CONTROL | 0x0004, VK_P, "Ctrl+Shift+P"),  # MOD_SHIFT
]
WM_HOTKEY = 0x0312
WM_APP_EXIT = 0x8001
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

_EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def _find_edge() -> str | None:
    found = shutil.which("msedge")
    if found:
        return found
    for path in _EDGE_PATHS:
        if Path(path).exists():
            return path
    return None


def open_vault() -> None:
    """以 Edge 独立窗口打开本机密码库；未装 Edge 时回退到默认浏览器。"""
    url = f"http://{config.HOST}:{config.PORT}"
    edge = _find_edge()
    if edge:
        subprocess.Popen(
            [edge, f"--app={url}"],
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
    else:
        webbrowser.open(url)


def lock_vault() -> None:
    SESSION.lock()


def open_guide() -> None:
    """用系统记事本打开面向普通使用者的说明文档。"""
    if GUIDE_PATH.exists():
        subprocess.Popen(
            ["notepad", str(GUIDE_PATH)],
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )


# --- Win32 全局热键（仅 Windows 生效） --------------------------------------

_user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


if _user32 is not None:
    _user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
    _user32.RegisterClassW.restype = wintypes.ATOM
    _user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    _user32.CreateWindowExW.restype = wintypes.HWND
    _user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.DefWindowProcW.restype = _LRESULT
    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]

_HOTKEY_HWND = None
_HOTKEY_LABEL = None
_HOTKEY_CALLBACK = None
_WND_PROC_REF = None  # 防止回调被垃圾回收


def _wnd_proc(hwnd, msg, wparam, lparam):
    if msg == WM_HOTKEY and wparam == HOTKEY_ID and _HOTKEY_CALLBACK:
        _HOTKEY_CALLBACK()
        return 0
    if msg == WM_APP_EXIT:
        _user32.PostQuitMessage(0)
        return 0
    return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _hotkey_loop(callback) -> None:
    global _HOTKEY_HWND, _HOTKEY_LABEL, _HOTKEY_CALLBACK, _WND_PROC_REF
    if _user32 is None:
        return
    _HOTKEY_CALLBACK = callback
    _WND_PROC_REF = _WNDPROC(_wnd_proc)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    hmod = kernel32.GetModuleHandleW(None)

    class_name = "PasswordVaultHotkeyWindow"
    wc = _WNDCLASSW()
    wc.lpfnWndProc = _WND_PROC_REF
    wc.hInstance = hmod
    wc.lpszClassName = class_name
    if not _user32.RegisterClassW(ctypes.byref(wc)):
        err = ctypes.get_last_error()
        if err != 1410:  # ERROR_CLASS_ALREADY_EXISTS
            return

    # 创建不可见的顶层窗口承载全局热键（不显示任何界面）。
    hwnd = _user32.CreateWindowExW(0, class_name, "PasswordVault", 0, 0, 0, 0, 0, None, None, hmod, None)
    if not hwnd:
        return
    _HOTKEY_HWND = hwnd

    for modifiers, vk, label in HOTKEY_CANDIDATES:
        if _user32.RegisterHotKey(hwnd, HOTKEY_ID, modifiers, vk):
            _HOTKEY_LABEL = label
            break
    if not _HOTKEY_LABEL:
        print("提示：全局热键均被其他程序占用，仍可通过托盘图标打开密码库。")

    msg = wintypes.MSG()
    while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        _user32.TranslateMessage(ctypes.byref(msg))
        _user32.DispatchMessageW(ctypes.byref(msg))

    if _HOTKEY_LABEL:
        _user32.UnregisterHotKey(hwnd, HOTKEY_ID)
    _user32.DestroyWindow(hwnd)
    _HOTKEY_HWND = None
    _HOTKEY_LABEL = None


def start_hotkey(callback) -> None:
    threading.Thread(target=_hotkey_loop, args=(callback,), daemon=True, name="passwordvault-hotkey").start()


def stop_hotkey() -> None:
    if _HOTKEY_HWND:
        _user32.PostMessageW(_HOTKEY_HWND, WM_APP_EXIT, 0, 0)


# --- 托盘主循环 -------------------------------------------------------------

def run_tray(open_on_start: bool = False) -> None:
    """启动本机 HTTP 服务并进入 Windows 托盘常驻。"""
    config.ensure_dirs()
    try:
        server = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    except OSError:
        print(f"端口 {config.PORT} 已被占用，可能 PasswordVault 已在运行；直接打开密码库窗口。")
        open_vault()
        return

    threading.Thread(target=server.serve_forever, daemon=True, name="passwordvault-http").start()
    start_hotkey(open_vault)
    time.sleep(0.2)  # 等待热键注册完成
    hotkey_label = _HOTKEY_LABEL or "托盘菜单"

    icon = pystray.Icon(
        "PasswordVault",
        Image.open(ICON_PATH),
        f"PasswordVault 本地密码库（{hotkey_label} 打开）",
    )
    icon.menu = pystray.Menu(
        pystray.MenuItem(f"打开密码库 ({hotkey_label})", lambda: open_vault(), default=True),
        pystray.MenuItem("立即锁定", lambda: lock_vault()),
        pystray.MenuItem("使用说明", lambda: open_guide()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出", lambda: icon.stop()),
    )
    print(f"PasswordVault 已常驻：http://{config.HOST}:{config.PORT}  热键 {hotkey_label}")
    if open_on_start:
        open_vault()
    try:
        icon.run()
    finally:
        SESSION.lock()
        stop_hotkey()
        server.shutdown()
        server.server_close()
