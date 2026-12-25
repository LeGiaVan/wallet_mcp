"""Kiểm tra 5 tool qua MCP client thật, trên sổ mẫu 10 khoản."""

import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters

import server
from seed_demo import seed
from store import CATEGORIES

ROOT = Path(__file__).resolve().parent.parent
TODAY = date.today().isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "wallet.db"
    seed(path)
    monkeypatch.setenv("WALLET_DB", str(path))
    return path


def call(tool, **args):
    async def go():
        async with Client(server.mcp) as client:
            return await client.call_tool(tool, args)

    return asyncio.run(go())


def ok(tool, **args):
    result = call(tool, **args)
    assert not result.is_error, result.content
    return result.structured_content


def error(tool, **args):
    result = call(tool, **args)
    assert result.is_error, result.structured_content
    return result.content[0].text


def test_tools_and_annotations():
    async def go():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in asyncio.run(go())}
    assert set(tools) == {"query", "summary", "create", "update", "delete"}
    assert {n for n, t in tools.items() if t.annotations.read_only_hint} == {"query", "summary"}
    assert {n for n, t in tools.items() if t.annotations.destructive_hint} == {"update", "delete"}
    schema = tools["create"].input_schema
    assert schema["properties"]["category"]["enum"] == list(CATEGORIES)
    assert set(schema["required"]) == {"type", "amount", "category"}


# --- query


def test_query_by_day_returns_range_used(db):
    got = ok("query", date_from=YESTERDAY, date_to=YESTERDAY)
    assert (got["date_from"], got["date_to"]) == (YESTERDAY, YESTERDAY)
    assert {e["note"] for e in got["entries"]} == {"cà phê sáng", "Cà phê với bạn", "áo thun"}


def test_query_keyword_ignores_vietnamese_case(db):
    assert ok("query", keyword="CÀ PHÊ")["total_matched"] == 2


def test_query_keyword_is_literal(db):
    assert ok("query", keyword="%")["total_matched"] == 0


def test_query_combines_filters(db):
    got = ok("query", date_from=YESTERDAY, category="ăn uống", keyword="trưa")
    assert [e["amount"] for e in got["entries"]] == [45_000]


def test_query_caps_at_50_but_reports_total(db):
    for _ in range(45):
        server._open(str(db)).create("expense", 1000, "khác")
    got = ok("query")
    assert (got["returned"], len(got["entries"]), got["total_matched"]) == (50, 50, 55)


# --- create


def test_create_defaults_to_today(db):
    got = ok("create", type="expense", amount=45_000, category="ăn uống", note="ăn trưa")
    assert got == {
        "id": 11, "type": "expense", "amount": 45_000, "date": TODAY, "category": "ăn uống", "note": "ăn trưa",
    }


def test_create_without_amount_is_rejected(db):
    assert "amount" in error("create", type="expense", category="ăn uống")
    assert ok("query")["total_matched"] == 10


@pytest.mark.parametrize(
    ("bad", "hint"),
    [
        ({"amount": 0}, "lớn hơn 0"),
        ({"amount": -5000}, "lớn hơn 0"),
        ({"amount": 10**30}, "không quá"),
        ({"amount": 45.5}, "amount"),
        ({"date": "25/12/2026"}, "YYYY-MM-DD"),
        ({"date": "20261225"}, "YYYY-MM-DD"),
        ({"date": "2026-02-30"}, "YYYY-MM-DD"),
        ({"date": ""}, "YYYY-MM-DD"),
        ({"category": "đồ ăn"}, "ăn uống, đi lại"),
        ({"type": "chi"}, "income, expense"),
    ],
)
def test_bad_values_are_rejected_with_valid_ones(db, bad, hint):
    good = {"type": "expense", "amount": 1000, "category": "khác"}
    assert hint in error("create", **(good | bad))
    assert hint in error("update", id=1, **bad)
    assert ok("query")["total_matched"] == 10


# --- summary: các con số dưới đây cộng tay từ SAMPLE


def test_summary_matches_hand_calculation(db):
    got = ok("summary")
    assert got["date_to"] == TODAY
    assert got["total_income"] == 6_200_000  # 5.000.000 + 1.200.000
    # 2.500.000 + 320.000 + 150.000 + 35.000 + 55.000 + 210.000 + 45.000 + 20.000
    assert got["total_expense"] == 3_335_000
    assert got["balance_at_date_to"] == 2_865_000
    groups = {g["group"]: g["expense"] for g in got["groups"]}
    assert groups["ăn uống"] == 135_000
    assert groups["nhà ở"] == 2_500_000


def test_balance_counts_from_first_entry_not_date_from(db):
    got = ok("summary", date_from=YESTERDAY, date_to=YESTERDAY)
    assert (got["total_income"], got["total_expense"]) == (0, 300_000)
    assert got["balance_at_date_to"] == 2_930_000  # 6.200.000 - 3.270.000


def test_balance_excludes_future_by_default(db):
    ok("create", type="income", amount=9_000_000, category="thu nhập", date="2999-01-01")
    assert ok("summary")["balance_at_date_to"] == 2_865_000
    assert ok("summary", date_from="2999-01-01")["total_income"] == 9_000_000


@pytest.mark.parametrize("group_by", ["category", "day", "month"])
def test_groups_add_up_to_totals(db, group_by):
    got = ok("summary", group_by=group_by)
    assert sum(g["income"] for g in got["groups"]) == got["total_income"]
    assert sum(g["expense"] for g in got["groups"]) == got["total_expense"]


def test_summary_of_empty_range(db):
    got = ok("summary", date_from="2000-01-01", date_to="2000-01-31")
    assert (got["total_income"], got["total_expense"], got["balance_at_date_to"], got["groups"]) == (0, 0, 0, [])


def test_bad_range_and_group(db):
    assert "date_from" in error("summary", date_from=TODAY, date_to=YESTERDAY)
    assert "date_from" in error("query", date_from=TODAY, date_to=YESTERDAY)
    assert "category, day, month" in error("summary", group_by="week")


# --- update, delete


def test_update_returns_before_and_after(db):
    got = ok("update", id=9, amount=50_000)
    assert got["before"]["amount"] == 45_000
    assert got["after"] == got["before"] | {"amount": 50_000}
    assert ok("summary")["total_expense"] == 3_340_000


def test_update_note_can_be_cleared(db):
    assert ok("update", id=9, note="")["after"]["note"] == ""


def test_update_without_fields(db):
    assert "ít nhất một" in error("update", id=9)


def test_delete_removes_only_that_coffee(db):
    assert ok("delete", id=6)["deleted"]["note"] == "cà phê sáng"
    assert [e["id"] for e in ok("query", keyword="cà phê")["entries"]] == [7]


@pytest.mark.parametrize("missing", [999, 0, -1, 2**70])
def test_unknown_id_names_id_and_suggests_query(db, missing):
    for message in (error("delete", id=missing), error("update", id=missing, amount=1)):
        assert str(missing) in message and "query" in message


def test_ids_are_never_reused(db):
    ok("delete", id=10)
    assert ok("create", type="expense", amount=1000, category="khác")["id"] == 11


# --- chạy như Claude Desktop: tiến trình riêng qua stdio, thư mục làm việc khác


def test_data_survives_server_restart(tmp_path):
    async def session(tool, args):
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(ROOT / "server.py")],
            env={"WALLET_DB": str(tmp_path / "new" / "wallet.db")},
            cwd=tmp_path,
        )
        async with Client(params) as client:
            return (await client.call_tool(tool, args)).structured_content

    created = asyncio.run(
        session("create", {"type": "expense", "amount": 45_000, "category": "ăn uống", "note": "Phở bò"})
    )
    assert asyncio.run(session("query", {}))["entries"] == [created]
