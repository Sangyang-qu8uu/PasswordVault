"""路径与运行参数集中配置。

环境变量可用于覆盖数据目录与监听地址，便于测试或将来以插件方式嵌入宿主程序：
- PASSWORDVAULT_DATA_DIR / PASSWORDVAULT_BACKUP_DIR
- PASSWORDVAULT_HOST / PASSWORDVAULT_PORT
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("PASSWORDVAULT_DATA_DIR", ROOT / "data")).expanduser().resolve()
BACKUP_DIR = Path(os.environ.get("PASSWORDVAULT_BACKUP_DIR", ROOT / "backup")).expanduser().resolve()
DB_PATH = DATA_DIR / "passwords.kdbx"
WEB_DIR = Path(__file__).resolve().parent / "web"

HOST = os.environ.get("PASSWORDVAULT_HOST", "127.0.0.1")
PORT = int(os.environ.get("PASSWORDVAULT_PORT", "8765"))
AUTO_LOCK_SECONDS = 1800  # 30 分钟无认证活动自动锁定
MAX_BODY = 12 * 1024 * 1024  # 文件上传上限
MAX_JSON_BODY = 200_000
MAX_IMPORT_ROWS = 500
IMPORT_PREVIEW_TTL = 900  # 导入预览有效期（秒）
DEFAULT_GROUP = "未分类"


def ensure_dirs() -> None:
    """创建数据与备份目录（在启动时调用，导入模块不产生副作用）。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
