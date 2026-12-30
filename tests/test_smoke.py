"""冒烟测试：使用临时目录，绝不触碰真实密码库与备份目录。"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer
from pathlib import Path

_TMP_ROOT = tempfile.TemporaryDirectory(prefix="passwordvault-test-")
os.environ["PASSWORDVAULT_DATA_DIR"] = str(Path(_TMP_ROOT.name) / "data")
os.environ["PASSWORDVAULT_BACKUP_DIR"] = str(Path(_TMP_ROOT.name) / "backup")

from vault import config, importer  # noqa: E402
from vault.storage import VaultStore  # noqa: E402
from vault.server import Handler, SESSION  # noqa: E402

MASTER = "Test-Master-Password-2026"


def use_isolated_dir():
    """为单个用例创建独立的临时数据/备份目录，并临时改写 config 路径。"""
    tmp = tempfile.TemporaryDirectory(prefix="passwordvault-case-", dir=_TMP_ROOT.name)
    original = (config.DATA_DIR, config.BACKUP_DIR, config.DB_PATH)
    config.DATA_DIR = Path(tmp.name) / "data"
    config.BACKUP_DIR = Path(tmp.name) / "backup"
    config.DB_PATH = config.DATA_DIR / "passwords.kdbx"
    config.ensure_dirs()
    return tmp, original


def restore_dir(original):
    config.DATA_DIR, config.BACKUP_DIR, config.DB_PATH = original


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp, self._original = use_isolated_dir()
        self.store = VaultStore()
        self.store.unlock(MASTER)

    def tearDown(self):
        self.store.close()
        restore_dir(self._original)
        self._tmp.cleanup()

    def test_add_edit_reveal_delete_and_backup(self):
        self.store.add_entry({"title": "示例站", "username": "user1", "password": "pwd1", "group": "工作"})
        entries = self.store.entries()
        self.assertEqual(len(entries), 1)
        uid = entries[0]["uuid"]
        self.assertEqual(entries[0]["group"], "工作")
        self.assertEqual(self.store.reveal_password(uid), "pwd1")

        self.store.edit_entry(uid, {"title": "示例站2", "username": "user1", "password": "", "group": "生活"})
        updated = self.store.get_entry(uid)
        self.assertEqual(updated.title, "示例站2")
        self.assertEqual(updated.password, "pwd1")  # 留空保留原密码
        self.assertEqual(updated.group.name, "生活")

        self.store.delete_entry(uid)
        self.assertEqual(self.store.entries(), [])
        backups = list(config.BACKUP_DIR.glob("passwords-before-change-*.kdbx"))
        self.assertGreaterEqual(len(backups), 3)

    def test_reopen_with_master_password(self):
        self.store.add_entry({"title": "持久化验证", "username": "u", "password": "p"})
        reopened = VaultStore()
        reopened.unlock(MASTER)
        self.assertEqual(len(reopened.entries()), 1)
        reopened.close()


class ImporterTests(unittest.TestCase):
    def test_parse_csv_and_dedup(self):
        raw = "网站名称,登录账号,密码,分类,备注\n示例A,alice,p1,工作,注1\n示例B,bob,p2,生活,\n,carol,p3,工作,缺名称\n".encode("utf-8")
        rows, invalid = importer.parse_import_file("demo.csv", raw)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(invalid), 1)
        self.assertEqual(rows[0]["group"], "工作")
        new_rows, duplicates = importer.filter_duplicates(rows, {("示例a", "alice")})
        self.assertEqual(len(new_rows), 1)
        self.assertEqual(duplicates, 1)

    def test_build_template(self):
        data = importer.build_template()
        self.assertTrue(data.startswith(b"PK"))

    @unittest.skipUnless(os.name == "nt", "仅 Windows 托盘模式")
    def test_tray_icon_asset(self):
        from PIL import Image
        from vault import tray
        self.assertTrue(tray.ICON_PATH.exists())
        with Image.open(tray.ICON_PATH) as img:
            self.assertEqual(img.format, "ICO")


class UserFacingFilesTests(unittest.TestCase):
    """面向零基础使用者的入口文件必须齐全且含关键引导。"""

    def test_installer_and_guide(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("install_windows.bat", "start_windows.bat", "uninstall_windows.bat",
                     "使用说明.md", "README.md", "vault/web/vault.ico",
                     ".github/workflows/release.yml"):
            self.assertTrue((root / name).exists(), f"缺少 {name}")
        for name in ("install_windows.bat", "start_windows.bat", "uninstall_windows.bat"):
            raw = (root / name).read_bytes()
            self.assertEqual(raw.count(b"\r\n"), raw.count(b"\n"), f"{name} 必须使用 CRLF")
            text = raw.decode("gbk")  # 中文 Windows cmd 原生解析最稳定
            self.assertIn("@echo off", text)
        install = (root / "install_windows.bat").read_bytes().decode("gbk")
        self.assertIn("requirements.txt", install)
        self.assertIn("Add Python to PATH", install)
        guide = (root / "使用说明.md").read_text(encoding="utf-8")
        self.assertIn("主密码", guide)
        self.assertIn("backup", guide)

    def test_requirements_is_tracked(self):
        """requirements.txt 必须随源码发布，不能被 *.txt 忽略规则误伤。"""
        root = Path(__file__).resolve().parent.parent
        tracked = subprocess.check_output(
            ["git", "ls-files"], cwd=root, text=True, encoding="utf-8"
        ).splitlines()
        self.assertIn("requirements.txt", tracked)


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp, cls._original = use_isolated_dir()
        SESSION.lock()
        cls.server = ThreadingHTTPServer((config.HOST, 0), Handler)
        cls._original_port = config.PORT
        config.PORT = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://{config.HOST}:{config.PORT}"
        cls.cookiejar = CookieJar()
        cls.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cls.cookiejar))
        cls.csrf = ""

    @classmethod
    def tearDownClass(cls):
        SESSION.lock()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        config.PORT = cls._original_port
        restore_dir(cls._original)
        cls._tmp.cleanup()

    def request(self, path, method="GET", data=None, csrf=True):
        headers = {"Origin": self.base}
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
            if csrf:
                headers["X-CSRF-Token"] = self.csrf
        req = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw.startswith("{") else raw)
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def unlock(self):
        status, body = self.request("/api/unlock", "POST", {"password": MASTER}, csrf=False)
        self.assertEqual(status, 200)
        self.csrf = body["csrf"]

    def test_full_flow(self):
        status, html = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn("PasswordVault", html)

        status, body = self.request("/api/entries")
        self.assertEqual(status, 401)

        self.unlock()

        status, body = self.request("/api/add", "POST", {"title": "HTTP测试", "username": "u", "password": "p"})
        self.assertEqual(status, 200)
        status, body = self.request("/api/entries")
        self.assertEqual(len(body["entries"]), 1)
        uid = body["entries"][0]["uuid"]

        status, body = self.request("/api/reveal", "POST", {"uuid": uid})
        self.assertEqual(body["password"], "p")

        status, body = self.request("/api/delete", "POST", {"uuid": uid})
        self.assertEqual(status, 200)
        status, body = self.request("/api/entries")
        self.assertEqual(len(body["entries"]), 0)

        status, body = self.request("/api/lock", "POST", {})
        self.assertEqual(status, 200)
        status, _ = self.request("/api/entries")
        self.assertEqual(status, 401)

    def test_import_preview_and_commit(self):
        self.unlock()
        boundary = "----PasswordVaultTestBoundary"
        content = (
            "网站名称,登录账号,密码,分类\r\n"
            "批量站点A,userA,passA,工作\r\n"
            "批量站点B,userB,passB,生活\r\n"
        ).encode("utf-8")
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="import.csv"\r\n'
            "Content-Type: text/csv\r\n\r\n"
        ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(
            self.base + "/api/import-preview",
            data=body,
            headers={
                "Origin": self.base,
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "X-CSRF-Token": self.csrf,
            },
            method="POST",
        )
        with self.opener.open(req) as resp:
            preview = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(preview["new_count"], 2)
        self.assertEqual(preview["duplicate_count"], 0)

        status, result = self.request("/api/import-commit", "POST", {"token": preview["token"]})
        self.assertEqual(status, 200)
        self.assertEqual(result["success"], 2)
        status, listing = self.request("/api/entries")
        self.assertEqual(len(listing["entries"]), 2)


if __name__ == "__main__":
    unittest.main()
