"""KDBX 密码库读写与自动备份。

只负责加密数据库本身，不依赖 HTTP 或全局状态；将来做插件时可直接复用这一层。
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from pykeepass import PyKeePass, create_database

from . import config


def duplicate_key(title: str, username: str) -> tuple[str, str]:
    """导入去重键：网站名称 + 登录账号（忽略大小写）。"""
    return ((title or "").strip().casefold(), (username or "").strip().casefold())


def entry_payload(entry) -> dict:
    return {
        "uuid": str(entry.uuid),
        "title": entry.title or "",
        "username": entry.username or "",
        "url": entry.url or "",
        "notes": entry.notes or "",
        "group": entry.group.name if entry.group else config.DEFAULT_GROUP,
    }


class VaultStore:
    """封装一个已解锁的 KDBX 数据库句柄。"""

    def __init__(self, db_path: Path | None = None, backup_dir: Path | None = None):
        self.db_path = Path(db_path or config.DB_PATH)
        self.backup_dir = Path(backup_dir or config.BACKUP_DIR)
        self.kp: PyKeePass | None = None

    @property
    def is_open(self) -> bool:
        return self.kp is not None

    def unlock(self, password: str) -> None:
        """用主密码解锁现有库；不存在则创建空库。失败时不保留任何句柄。"""
        if not isinstance(password, str) or not password:
            raise ValueError("请输入主密码")
        self.close()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if self.db_path.exists():
            self.kp = PyKeePass(str(self.db_path), password=password)
        else:
            self.kp = create_database(str(self.db_path), password=password)

    def close(self) -> None:
        self.kp = None

    def _require_open(self) -> PyKeePass:
        if self.kp is None:
            raise RuntimeError("密码库尚未解锁")
        return self.kp

    def backup(self) -> Path | None:
        """修改数据库前复制一份带时间戳的备份。"""
        if not self.db_path.exists():
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = self.backup_dir / f"passwords-before-change-{stamp}.kdbx"
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.db_path, target)
        return target

    def save(self) -> None:
        self._require_open().save()

    def entries(self) -> list[dict]:
        return [entry_payload(e) for e in self._require_open().entries]

    def existing_keys(self) -> set[tuple[str, str]]:
        return {duplicate_key(e.title or "", e.username or "") for e in self._require_open().entries}

    def get_entry(self, uid):
        return next((e for e in self._require_open().entries if str(e.uuid) == str(uid)), None)

    def get_group(self, name: str):
        kp = self._require_open()
        name = (name or config.DEFAULT_GROUP).strip() or config.DEFAULT_GROUP
        group = next(
            (g for g in kp.groups if g.name == name and g.parentgroup is not None),
            None,
        )
        return group or kp.add_group(kp.root_group, name)

    def add_entry(self, data: dict) -> None:
        kp = self._require_open()
        title = str(data.get("title", "")).strip()
        if not title:
            raise ValueError("名称不能为空")
        self.backup()
        group = self.get_group(str(data.get("group", config.DEFAULT_GROUP)))
        kp.add_entry(
            group,
            title,
            str(data.get("username", "")),
            str(data.get("password", "")),
            url=str(data.get("url", "")),
            notes=str(data.get("notes", "")),
        )
        kp.save()

    def edit_entry(self, uid, data: dict) -> None:
        kp = self._require_open()
        entry = self.get_entry(uid)
        if entry is None:
            raise ValueError("记录不存在")
        title = str(data.get("title", "")).strip()
        if not title:
            raise ValueError("名称不能为空")
        self.backup()
        old_group = entry.group
        new_group = self.get_group(str(data.get("group", config.DEFAULT_GROUP)))
        entry.title = title
        entry.username = str(data.get("username", ""))
        # 编辑时密码留空表示保留原密码。
        if data.get("password"):
            entry.password = str(data["password"])
        entry.url = str(data.get("url", ""))
        entry.notes = str(data.get("notes", ""))
        if old_group != new_group:
            kp.move_entry(entry, new_group)
        kp.save()

    def reveal_password(self, uid) -> str:
        entry = self.get_entry(uid)
        if entry is None:
            raise ValueError("记录不存在")
        return entry.password or ""

    def delete_entry(self, uid) -> None:
        kp = self._require_open()
        entry = self.get_entry(uid)
        if entry is None:
            raise ValueError("记录不存在")
        self.backup()
        kp.delete_entry(entry)
        kp.save()

    def import_rows(self, rows: list[dict]) -> dict:
        """保存已预览的导入行；返回成功/跳过/失败统计。"""
        kp = self._require_open()
        if not rows:
            return {"success": 0, "skipped": 0, "failed": 0, "errors": []}
        self.backup()
        success = skipped = failed = 0
        errors = []
        for i, row in enumerate(rows, start=1):
            try:
                key = duplicate_key(row.get("title", ""), row.get("username", ""))
                if key in self.existing_keys():
                    skipped += 1
                    continue
                group = self.get_group(row.get("group", config.DEFAULT_GROUP))
                kp.add_entry(
                    group,
                    row["title"],
                    row.get("username", ""),
                    row.get("password", ""),
                    url=row.get("url", ""),
                    notes=row.get("notes", ""),
                )
                success += 1
            except Exception as exc:
                failed += 1
                errors.append(f"第 {i} 条：{type(exc).__name__}")
        try:
            kp.save()
        except Exception as exc:
            raise RuntimeError("保存数据库失败；请检查 backup 目录中的自动备份。") from exc
        return {"success": success, "skipped": skipped, "failed": failed, "errors": errors[:30]}
