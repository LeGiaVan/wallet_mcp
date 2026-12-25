"""Lưu trữ sổ chi tiêu trong một file SQLite. Không biết gì về MCP."""

import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

TYPES = ("income", "expense")
CATEGORIES = (
    "ăn uống", "đi lại", "nhà ở", "mua sắm", "học tập",
    "giải trí", "sức khỏe", "thu nhập", "khác",
)
GROUP_KEYS = {"category": "category", "day": "date", "month": "substr(date, 1, 7)"}
QUERY_LIMIT = 50
MAX_AMOUNT = 10**15  # chặn số vô lý trước khi tràn số nguyên 64 bit của SQLite

# AUTOINCREMENT (chứ không chỉ PRIMARY KEY) để id đã xóa không bao giờ được dùng lại.
SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    type     TEXT    NOT NULL CHECK (type IN ('income', 'expense')),
    amount   INTEGER NOT NULL CHECK (typeof(amount) = 'integer' AND amount > 0),
    date     TEXT    NOT NULL,
    category TEXT    NOT NULL,
    note     TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS entries_date ON entries (date);
"""


class WalletError(Exception):
    """Lỗi do dữ liệu đầu vào; nội dung được viết để LLM đọc và tự sửa."""


def _fold(text: str | None) -> str:
    """Để "Cà phê" khớp "cà phê". LOWER/LIKE của SQLite chỉ hiểu chữ ASCII."""
    return unicodedata.normalize("NFC", text or "").strip().casefold()


def check_type(value: str) -> str:
    if value not in TYPES:
        raise WalletError(f"type '{value}' không hợp lệ. Giá trị hợp lệ: {', '.join(TYPES)}.")
    return value


def check_amount(value: int) -> int:
    if not 0 < value <= MAX_AMOUNT:
        raise WalletError(
            f"amount {value} không hợp lệ. Phải là số nguyên VND lớn hơn 0 "
            f"và không quá {MAX_AMOUNT}, ví dụ 45000."
        )
    return value


def check_date(value: str, field: str = "date") -> str:
    # fromisoformat còn nhận "20261225" và "2026-W52-5", nên phải kiểm tra dạng trước.
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise WalletError(
        f"{field} '{value}' không hợp lệ. Phải là ngày có thật, dạng YYYY-MM-DD, ví dụ 2026-12-25."
    )


def check_category(value: str) -> str:
    folded = _fold(value)
    if folded not in CATEGORIES:
        raise WalletError(f"category '{value}' không hợp lệ. Giá trị hợp lệ: {', '.join(CATEGORIES)}.")
    return folded


def clean_note(value: str) -> str:
    return unicodedata.normalize("NFC", value).strip()


def _check_range(date_from: str | None, date_to: str | None) -> tuple[str | None, str | None]:
    if date_from is not None:
        date_from = check_date(date_from, "date_from")
    if date_to is not None:
        date_to = check_date(date_to, "date_to")
    if date_from and date_to and date_from > date_to:
        raise WalletError(f"date_from ({date_from}) phải trước hoặc bằng date_to ({date_to}).")
    return date_from, date_to


class Store:
    """Mỗi thao tác mở một kết nối riêng, nên gọi được từ nhiều luồng."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.create_function("fold", 1, _fold, deterministic=True)
        return conn

    @staticmethod
    def _get(conn: sqlite3.Connection, entry_id: int) -> dict[str, Any]:
        # Ngoài 64 bit thì SQLite báo OverflowError; id như vậy chắc chắn không tồn tại.
        row = None
        if 0 < entry_id < 2**63:
            row = conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise WalletError(f"Không có khoản nào với id {entry_id}. Hãy gọi query để tìm đúng id.")
        return dict(row)

    def create(
        self, type: str, amount: int, category: str, date_: str | None = None, note: str = ""
    ) -> dict[str, Any]:
        values = (
            check_type(type),
            check_amount(amount),
            date.today().isoformat() if date_ is None else check_date(date_),
            check_category(category),
            clean_note(note),
        )
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT INTO entries (type, amount, date, category, note) VALUES (?, ?, ?, ?, ?)", values
            )
            return self._get(conn, cursor.lastrowid)

    def query(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        category: str | None = None,
        keyword: str | None = None,
    ) -> dict[str, Any]:
        date_from, date_to = _check_range(date_from, date_to)
        conditions, params = ["1 = 1"], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if category is not None:
            conditions.append("category = ?")
            params.append(check_category(category))
        if _fold(keyword):
            conditions.append("instr(fold(note), ?) > 0")
            params.append(_fold(keyword))
        where = " AND ".join(conditions)

        with closing(self._connect()) as conn:
            total = conn.execute(f"SELECT COUNT(*) FROM entries WHERE {where}", params).fetchone()[0]
            rows = conn.execute(
                f"SELECT * FROM entries WHERE {where} ORDER BY date DESC, id DESC LIMIT ?",
                [*params, QUERY_LIMIT],
            ).fetchall()
        return {
            "date_from": date_from,
            "date_to": date_to,
            "total_matched": total,
            "returned": len(rows),
            "entries": [dict(row) for row in rows],
        }

    def summary(
        self, date_from: str | None = None, date_to: str | None = None, group_by: str = "category"
    ) -> dict[str, Any]:
        if group_by not in GROUP_KEYS:
            raise WalletError(f"group_by '{group_by}' không hợp lệ. Giá trị hợp lệ: {', '.join(GROUP_KEYS)}.")
        if date_to is None:
            # Mặc định đến hôm nay, nhưng vẫn cho hỏi khoảng bắt đầu trong tương lai.
            date_to = max(date.today().isoformat(), check_date(date_from, "date_from") if date_from else "")
        date_from, date_to = _check_range(date_from, date_to)

        sums = (
            "COALESCE(SUM(CASE WHEN type = 'income' THEN amount END), 0) AS income, "
            "COALESCE(SUM(CASE WHEN type = 'expense' THEN amount END), 0) AS expense"
        )
        in_range, params = "date >= ? AND date <= ?", (date_from or "", date_to)
        with closing(self._connect()) as conn:
            total = conn.execute(
                f"SELECT {sums}, COUNT(*) AS count FROM entries WHERE {in_range}", params
            ).fetchone()
            # Số dư luôn tính từ khoản đầu tiên, không phụ thuộc date_from.
            until = conn.execute(f"SELECT {sums} FROM entries WHERE date <= ?", (date_to,)).fetchone()
            groups = conn.execute(
                f"SELECT {GROUP_KEYS[group_by]} AS \"group\", {sums}, COUNT(*) AS count "
                f"FROM entries WHERE {in_range} GROUP BY 1 ORDER BY 1",
                params,
            ).fetchall()
        return {
            "date_from": date_from,
            "date_to": date_to,
            "total_income": total["income"],
            "total_expense": total["expense"],
            "count": total["count"],
            "balance_at_date_to": until["income"] - until["expense"],
            "group_by": group_by,
            "groups": [dict(row) for row in groups],
        }

    def update(
        self,
        entry_id: int,
        type: str | None = None,
        amount: int | None = None,
        date_: str | None = None,
        category: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        if type is not None:
            changes["type"] = check_type(type)
        if amount is not None:
            changes["amount"] = check_amount(amount)
        if date_ is not None:
            changes["date"] = check_date(date_)
        if category is not None:
            changes["category"] = check_category(category)
        if note is not None:
            changes["note"] = clean_note(note)
        if not changes:
            raise WalletError("Chưa có trường nào để sửa. Điền ít nhất một trong: type, amount, date, category, note.")

        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            before = self._get(conn, entry_id)
            # Tên cột lấy từ các khóa cố định ở trên, không phải từ người dùng.
            assignments = ", ".join(f"{column} = ?" for column in changes)
            conn.execute(f"UPDATE entries SET {assignments} WHERE id = ?", [*changes.values(), entry_id])
            return {"before": before, "after": self._get(conn, entry_id)}

    def delete(self, entry_id: int) -> dict[str, Any]:
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            entry = self._get(conn, entry_id)
            conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            return entry
