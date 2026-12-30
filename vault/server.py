"""本机 HTTP 服务与 API 路由（仅监听 127.0.0.1）。

这是核心能力的传输适配层；将来做插件时可直接复用 vault.storage / vault.session，
或把本模块提供的本地 API 作为 native messaging 后端。
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

from . import config, importer
from .session import SessionManager

INDEX_HTML = (Path(__file__).resolve().parent / "web" / "index.html").read_text(encoding="utf-8")
SESSION = SessionManager()


def json_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "PasswordVault"
    sys_version = ""

    def log_message(self, fmt, *args):
        # 不记录请求体、主密码或 URL 查询参数。
        print(f"[{self.log_date_time_string()}] {self.address_string()} {fmt % args}")

    def send_bytes(self, status, content: bytes, content_type: str, extra_headers: dict | None = None):
        self.send_response(status)
        headers = {
            "Content-Type": content_type,
            "Content-Length": str(len(content)),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'"
            ),
        }
        if extra_headers:
            headers.update(extra_headers)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, obj, cookie: str | None = None):
        extra = {"Set-Cookie": cookie} if cookie else None
        self.send_bytes(status, json_bytes(obj), "application/json; charset=utf-8", extra)

    def read_body(self, limit: int = config.MAX_BODY) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("请求长度无效") from exc
        if length <= 0 or length > limit:
            raise ValueError("请求内容为空或超过大小限制")
        return self.rfile.read(length)

    def read_json(self) -> dict:
        try:
            data = json.loads(self.read_body(config.MAX_JSON_BODY).decode("utf-8"))
        except Exception as exc:
            raise ValueError("请求数据格式无效") from exc
        if not isinstance(data, dict):
            raise ValueError("请求数据格式无效")
        return data

    def require_session(self, csrf: bool = False) -> bool:
        if SESSION.authenticate(
            raw_cookie=self.headers.get("Cookie", ""),
            csrf_token=self.headers.get("X-CSRF-Token", ""),
            origin=self.headers.get("Origin"),
            require_csrf=csrf,
        ):
            return True
        self.send_json(401, {"error": "密码库已锁定或会话已失效，请重新解锁。"}, SessionManager.expired_cookie())
        return False

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            self.send_bytes(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/api/session":
            if not self.require_session():
                return
            self.send_json(200, {"csrf": SESSION.csrf}, SESSION.session_cookie())
            return
        if path == "/api/entries":
            if not self.require_session():
                return
            with SESSION.guard:
                entries = SESSION.store.entries()
                cookie = SESSION.session_cookie()
            self.send_json(200, {"entries": entries}, cookie)
            return
        if path == "/api/template":
            try:
                content = importer.build_template()
                filename = quote("PasswordVault-Excel-Template.xlsx")
                self.send_bytes(
                    200,
                    content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    {"Content-Disposition": "attachment; filename*=UTF-8''" + filename},
                )
            except ImportError:
                self.send_json(500, {"error": "未安装 openpyxl。请在 .venv 环境运行：python -m pip install openpyxl"})
            except Exception:
                self.send_json(500, {"error": "生成 Excel 模板失败，请检查 PowerShell 服务窗口中的错误信息。"})
            return
        self.send_json(404, {"error": "未找到"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/unlock":
            try:
                password = self.read_json().get("password", "")
                csrf = SESSION.unlock(password)
                self.send_json(200, {"csrf": csrf}, SESSION.session_cookie())
            except Exception:
                # 不泄露数据库是否存在或主密码是否错误。
                self.send_json(400, {"error": "无法解锁。请检查主密码，或确认数据库文件可用。"})
            return

        if path == "/api/lock":
            if not self.require_session(csrf=True):
                return
            SESSION.lock()
            self.send_json(200, {"ok": True}, SessionManager.expired_cookie())
            return

        if not self.require_session(csrf=True):
            return

        try:
            with SESSION.guard:
                if path == "/api/import-preview":
                    ctype = self.headers.get("Content-Type", "")
                    if "multipart/form-data" not in ctype:
                        raise ValueError("请使用文件上传方式")
                    filename, uploaded = importer.parse_multipart(ctype, self.read_body())
                    rows, invalid = importer.parse_import_file(filename, uploaded)
                    new_rows, duplicates = importer.filter_duplicates(rows, SESSION.store.existing_keys())
                    token = SESSION.save_import(new_rows)
                    self.send_json(
                        200,
                        {
                            "token": token,
                            "total": len(rows) + len(invalid),
                            "new_count": len(new_rows),
                            "duplicate_count": duplicates,
                            "invalid_count": len(invalid),
                        },
                        SESSION.session_cookie(),
                    )
                    return

                data = self.read_json()
                store = SESSION.store
                if path == "/api/add":
                    store.add_entry(data)
                elif path == "/api/edit":
                    store.edit_entry(data.get("uuid", ""), data)
                elif path == "/api/reveal":
                    self.send_json(200, {"password": store.reveal_password(data.get("uuid", ""))}, SESSION.session_cookie())
                    return
                elif path == "/api/delete":
                    store.delete_entry(data.get("uuid", ""))
                elif path == "/api/import-commit":
                    rows = SESSION.pop_import(str(data.get("token", "")))
                    if rows is None:
                        raise ValueError("导入预览已过期，请重新选择文件并预览")
                    self.send_json(200, store.import_rows(rows), SESSION.session_cookie())
                    return
                else:
                    self.send_json(404, {"error": "未找到"})
                    return

                self.send_json(200, {"ok": True}, SESSION.session_cookie())
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except Exception as exc:
            print(f"请求处理异常：{type(exc).__name__}: {exc}")
            self.send_json(500, {"error": "操作失败。请检查 PowerShell 服务窗口；修改前会自动备份数据库。"})

    def do_OPTIONS(self):
        self.send_json(405, {"error": "不支持此请求"})


def run():
    config.ensure_dirs()
    print("PasswordVault 本地密码管理器")
    print(f"数据库：{config.DB_PATH}")
    print(f"备份目录：{config.BACKUP_DIR}")
    print(f"本地地址：http://{config.HOST}:{config.PORT}")
    print("仅监听本机回环地址；空闲 30 分钟自动锁定。")
    print("按 Ctrl+C 停止服务。")
    server = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止服务…")
    finally:
        SESSION.lock()
        server.server_close()
