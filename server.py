"""MCP server sổ chi tiêu: 5 tool query, summary, create, update, delete qua stdio."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from store import CATEGORIES, GROUP_KEYS, TYPES, Store, WalletError

DEFAULT_DB = Path(__file__).resolve().parent / "data" / "wallet.db"

mcp = MCPServer("wallet", title="Sổ chi tiêu", version="0.1.0")


@cache
def _open(path: str) -> Store:
    return Store(path)


@contextmanager
def wallet() -> Iterator[Store]:
    """Đổi lỗi dữ liệu thành ToolError; mọi lỗi khác được SDK coi là sự cố và giấu chi tiết."""
    try:
        yield _open(os.environ.get("WALLET_DB") or str(DEFAULT_DB))
    except WalletError as exc:
        raise ToolError(str(exc)) from exc


# Danh sách hợp lệ nằm trong schema cho LLM thấy, còn việc kiểm tra để store.py làm
# để thông báo lỗi dễ hiểu hơn thông báo mặc định của pydantic.
def _choices(values: Any) -> dict[str, Any]:
    return {"enum": list(values)}


EntryType = Annotated[str, Field(description="income = thu, expense = chi", json_schema_extra=_choices(TYPES))]
Amount = Annotated[
    int, Field(description="Số tiền VND, số nguyên lớn hơn 0. 45k = 45000", json_schema_extra={"exclusiveMinimum": 0})
]
Category = Annotated[str, Field(description="Nhóm của khoản", json_schema_extra=_choices(CATEGORIES))]
EntryId = Annotated[int, Field(description="id của khoản, lấy từ kết quả query")]

# Trường tùy chọn: mô tả trong Annotated ngoài cùng, enum nằm ở nhánh str bên trong.
OptType = Annotated[str, Field(json_schema_extra=_choices(TYPES))] | None
OptAmount = Annotated[int, Field(json_schema_extra={"exclusiveMinimum": 0})] | None
OptCategory = Annotated[str, Field(json_schema_extra=_choices(CATEGORIES))] | None

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ADD = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)


@mcp.tool(
    title="Xem các khoản",
    annotations=READ,
    description=(
        "Liệt kê từng khoản thu chi theo ngày, nhóm hoặc từ khóa. Dùng khi cần xem chi tiết "
        "hoặc tìm id để sửa, xóa. Không dùng để tính tổng."
    ),
)
def query(
    date_from: Annotated[str | None, Field(description="Từ ngày, YYYY-MM-DD. Bỏ trống = không giới hạn")] = None,
    date_to: Annotated[str | None, Field(description="Đến hết ngày, YYYY-MM-DD. Bỏ trống = không giới hạn")] = None,
    category: Annotated[OptCategory, Field(description="Chỉ lấy nhóm này")] = None,
    keyword: Annotated[
        str | None, Field(description="Từ khóa trong ghi chú, không phân biệt hoa thường nhưng phân biệt dấu")
    ] = None,
) -> dict[str, Any]:
    with wallet() as store:
        return store.query(date_from, date_to, category, keyword)


@mcp.tool(
    title="Tổng hợp thu chi",
    annotations=READ,
    description=(
        "Tính tổng thu, tổng chi, số dư và tổng theo nhóm trong một khoảng thời gian. "
        "Dùng cho mọi câu hỏi “bao nhiêu tiền”. Không trả về từng khoản."
    ),
)
def summary(
    date_from: Annotated[str | None, Field(description="Từ ngày, YYYY-MM-DD. Bỏ trống = từ khoản đầu tiên")] = None,
    date_to: Annotated[str | None, Field(description="Đến hết ngày, YYYY-MM-DD. Bỏ trống = hôm nay")] = None,
    group_by: Annotated[
        str,
        Field(description="Gộp theo nhóm, ngày hoặc tháng", json_schema_extra=_choices(GROUP_KEYS)),
    ] = "category",
) -> dict[str, Any]:
    with wallet() as store:
        return store.summary(date_from, date_to, group_by)


@mcp.tool(
    title="Ghi khoản mới",
    annotations=ADD,
    description=(
        "Ghi một khoản thu hoặc chi mới. Nếu người dùng chưa nói số tiền thì hỏi lại, không tự đoán."
    ),
)
def create(
    type: EntryType,
    amount: Amount,
    category: Category,
    date: Annotated[str | None, Field(description="Ngày phát sinh, YYYY-MM-DD. Bỏ trống = hôm nay")] = None,
    note: Annotated[str, Field(description="Ghi chú, ví dụ “cà phê với bạn”")] = "",
) -> dict[str, Any]:
    with wallet() as store:
        return store.create(type, amount, category, date, note)


@mcp.tool(
    title="Sửa một khoản",
    annotations=DESTRUCTIVE,
    description="Sửa một khoản đã có theo id. Nếu chưa biết id, gọi query trước.",
)
def update(
    id: EntryId,
    type: Annotated[OptType, Field(description="income = thu, expense = chi. Bỏ trống = giữ nguyên")] = None,
    amount: Annotated[OptAmount, Field(description="Số tiền VND mới. Bỏ trống = giữ nguyên")] = None,
    date: Annotated[str | None, Field(description="Ngày mới, YYYY-MM-DD. Bỏ trống = giữ nguyên")] = None,
    category: Annotated[OptCategory, Field(description="Nhóm mới. Bỏ trống = giữ nguyên")] = None,
    note: Annotated[
        str | None, Field(description="Ghi chú mới. Bỏ trống = giữ nguyên, chuỗi rỗng = xóa ghi chú")
    ] = None,
) -> dict[str, Any]:
    with wallet() as store:
        return store.update(id, type, amount, date, category, note)


@mcp.tool(
    title="Xóa một khoản",
    annotations=DESTRUCTIVE,
    description=(
        "Xóa vĩnh viễn một khoản theo id. Gọi query trước, và nếu có nhiều khoản khớp "
        "thì hỏi người dùng chọn khoản nào."
    ),
)
def delete(id: EntryId) -> dict[str, Any]:
    with wallet() as store:
        return {"deleted": store.delete(id)}


if __name__ == "__main__":
    mcp.run()
