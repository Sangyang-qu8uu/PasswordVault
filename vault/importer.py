"""批量导入（.xlsx / .csv / .txt）与 Excel 模板生成。"""

from __future__ import annotations

import csv
import io
from email.parser import BytesParser
from email.policy import default
from pathlib import Path

from . import config
from .storage import duplicate_key

ALIASES = {
    "网站名称": "title", "名称": "title", "网站": "title", "标题": "title", "title": "title", "name": "title",
    "登录账号": "username", "账号": "username", "用户名": "username", "username": "username", "account": "username",
    "密码": "password", "password": "password",
    "网址": "url", "网站地址": "url", "链接": "url", "url": "url", "website": "url",
    "备注": "notes", "说明": "notes", "notes": "notes", "remark": "notes",
    "分类": "group", "类别": "group", "group": "group", "category": "group",
}
FIELDS = {"title", "username", "password", "url", "notes", "group"}


def normalize_row(row: dict) -> dict:
    out = {}
    for k, v in row.items():
        key = str(k or "").strip().lower()
        key = ALIASES.get(key, ALIASES.get(str(k or "").strip(), key))
        if key in FIELDS:
            out[key] = "" if v is None else str(v).strip()
    return out


def parse_import_file(filename: str, raw: bytes) -> tuple[list[dict], list[dict]]:
    """解析上传文件，返回 (有效行, 无效行说明)。"""
    suffix = Path(filename).suffix.lower()
    rows: list[dict] = []
    if suffix == ".xlsx":
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValueError("缺少 openpyxl，请运行：python -m pip install openpyxl") from exc
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        try:
            ws = wb.active
            values = ws.iter_rows(values_only=True)
            headers = next(values, None)
            if not headers:
                raise ValueError("Excel 文件没有表头")
            for vals in values:
                rows.append(normalize_row(dict(zip(headers, vals))))
        finally:
            wb.close()
    elif suffix in {".csv", ".txt"}:
        text = raw.decode("utf-8-sig", errors="replace")
        if not text.strip():
            raise ValueError("文件内容为空")
        first = text.splitlines()[0]
        if "\t" in first:
            delimiter = "\t"
        elif "," in first:
            delimiter = ","
        elif ";" in first:
            delimiter = ";"
        else:
            delimiter = "\t"
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        if not reader.fieldnames:
            raise ValueError("文本文件需要第一行为字段名称")
        rows = [normalize_row(r) for r in reader]
    else:
        raise ValueError("仅支持 .xlsx、.csv、.txt 文件")

    if len(rows) > config.MAX_IMPORT_ROWS:
        raise ValueError(f"单次最多导入 {config.MAX_IMPORT_ROWS} 条记录")

    clean, invalid = [], []
    for i, row in enumerate(rows, start=2):
        if not row.get("title"):
            invalid.append({"row": i, "error": "网站名称不能为空"})
            continue
        for key in FIELDS:
            row.setdefault(key, "")
        row["group"] = row["group"] or config.DEFAULT_GROUP
        clean.append(row)
    return clean, invalid


def filter_duplicates(rows: list[dict], existing: set[tuple[str, str]]) -> tuple[list[dict], int]:
    """按「网站名称 + 登录账号」去重，返回 (新行, 重复数量)。"""
    seen: set[tuple[str, str]] = set()
    new_rows: list[dict] = []
    duplicates = 0
    for row in rows:
        key = duplicate_key(row["title"], row["username"])
        if key in existing or key in seen:
            duplicates += 1
        else:
            seen.add(key)
            new_rows.append(row)
    return new_rows, duplicates


def parse_multipart(content_type: str, body: bytes) -> tuple[str, bytes]:
    """用标准库解析 multipart/form-data 中的 file 字段。"""
    msg = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    )
    for part in msg.iter_parts():
        if part.get_content_disposition() == "form-data" and part.get_param("name", header="content-disposition") == "file":
            return part.get_filename() or "upload.txt", part.get_payload(decode=True) or b""
    raise ValueError("没有收到文件")


def build_template() -> bytes:
    """生成示例 Excel 模板字节内容。"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "密码记录"
    headers = ["网站名称", "登录账号", "密码", "网址", "分类", "备注"]
    ws.append(headers)
    ws.append(["示例网站", "example@example.com", "请替换为真实密码", "https://example.com", "示例", "请删除示例行后填写"])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="356AE6")
    for i, width in enumerate([22, 28, 24, 36, 16, 36], start=1):
        ws.column_dimensions[chr(64 + i)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:F2"
    bio = io.BytesIO()
    wb.save(bio)
    wb.close()
    return bio.getvalue()
