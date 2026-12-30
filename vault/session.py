"""内存会话：解锁状态、HttpOnly Cookie、CSRF 校验与空闲自动锁定。

所有凭据只存在于进程内存，服务进程退出即失效。
"""

from __future__ import annotations

import secrets
import threading
import time

from . import config
from .storage import VaultStore


class SessionManager:
    def __init__(self, store: VaultStore | None = None):
        self.store = store or VaultStore()
        self._lock = threading.RLock()
        self._session: str | None = None
        self._csrf: str | None = None
        self._last: float = 0.0
        self._imports: dict[str, dict] = {}

    def lock(self) -> None:
        """清除内存中的解锁状态与待确认导入。"""
        with self._lock:
            self.store.close()
            self._session = None
            self._csrf = None
            self._last = 0.0
            self._imports.clear()

    def unlock(self, password: str) -> str:
        """解锁并签发新的会话令牌，返回 CSRF 令牌。"""
        with self._lock:
            self.lock()
            self.store.unlock(password)
            self._session = secrets.token_urlsafe(32)
            self._csrf = secrets.token_urlsafe(32)
            self._last = time.monotonic()
            return self._csrf

    @property
    def csrf(self) -> str | None:
        return self._csrf

    @property
    def guard(self) -> threading.RLock:
        """供 HTTP 层在访问解锁状态时持锁。"""
        return self._lock

    @property
    def store_open(self) -> bool:
        return self.store.is_open

    def session_cookie(self) -> str:
        with self._lock:
            return (
                f"vault_session={self._session}; HttpOnly; SameSite=Strict; "
                f"Path=/; Max-Age={config.AUTO_LOCK_SECONDS}"
            )

    @staticmethod
    def expired_cookie() -> str:
        return "vault_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"

    def _get_cookie(self, raw_cookie: str) -> str:
        for part in raw_cookie.split(";"):
            name, sep, value = part.strip().partition("=")
            if sep and name == "vault_session":
                return value
        return ""

    def _origin_ok(self, origin: str | None) -> bool:
        return origin == f"http://{config.HOST}:{config.PORT}"

    def authenticate(
        self,
        raw_cookie: str,
        csrf_token: str = "",
        origin: str | None = None,
        require_csrf: bool = False,
    ) -> bool:
        """校验会话、空闲超时，以及写操作所需的 CSRF + Origin。"""
        with self._lock:
            if not self.store.is_open:
                return False
            if time.monotonic() - self._last >= config.AUTO_LOCK_SECONDS:
                self.lock()
                return False
            if not secrets.compare_digest(self._get_cookie(raw_cookie), self._session or ""):
                return False
            if require_csrf:
                if not self._origin_ok(origin):
                    return False
                if not secrets.compare_digest(csrf_token, self._csrf or ""):
                    return False
            # 滑动超时：通过认证的操作会续期。
            self._last = time.monotonic()
            # 顺带清理过期的导入预览。
            now = time.monotonic()
            self._imports = {
                k: v for k, v in self._imports.items()
                if now - v["created"] <= config.IMPORT_PREVIEW_TTL
            }
            return True

    def save_import(self, rows: list[dict]) -> str:
        with self._lock:
            token = secrets.token_urlsafe(24)
            self._imports[token] = {"rows": rows, "created": time.monotonic()}
            return token

    def pop_import(self, token: str) -> list[dict] | None:
        with self._lock:
            pending = self._imports.pop(token, None)
            if not pending or time.monotonic() - pending["created"] > config.IMPORT_PREVIEW_TTL:
                return None
            return pending["rows"]
