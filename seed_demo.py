"""Tạo sổ mẫu 10 khoản để thử, tách khỏi sổ thật.

    python seed_demo.py [đường-dẫn]     (mặc định: data/demo.db)

Ngày được tính lùi từ hôm nay để các câu như “hôm qua” luôn có dữ liệu.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

from store import Store

# (lùi mấy ngày, thu/chi, số tiền, nhóm, ghi chú)
SAMPLE = [
    (40, "income", 5_000_000, "thu nhập", "số dư ban đầu"),
    (35, "expense", 2_500_000, "nhà ở", "tiền phòng"),
    (30, "expense", 320_000, "học tập", "sách Python"),
    (10, "income", 1_200_000, "thu nhập", "làm thêm"),
    (3, "expense", 150_000, "giải trí", "xem phim"),
    (1, "expense", 35_000, "ăn uống", "cà phê sáng"),
    (1, "expense", 55_000, "ăn uống", "Cà phê với bạn"),
    (1, "expense", 210_000, "mua sắm", "áo thun"),
    (0, "expense", 45_000, "ăn uống", "ăn trưa"),
    (0, "expense", 20_000, "đi lại", "gửi xe"),
]


def seed(path: str | Path) -> Store:
    store = Store(path)
    if store.query()["total_matched"]:
        raise SystemExit(f"{path} đã có dữ liệu, không ghi thêm.")
    for days_ago, type_, amount, category, note in SAMPLE:
        store.create(type_, amount, category, (date.today() - timedelta(days=days_ago)).isoformat(), note)
    return store


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "data" / "demo.db"
    seed(target)
    print(f"Đã ghi {len(SAMPLE)} khoản mẫu vào {target}")
