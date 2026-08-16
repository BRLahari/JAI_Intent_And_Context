"""`include_tables` must actually fetch tables.

`include_tables` and `include_ranges` were advertised as request fields and read by nothing --
a repo-wide grep found them only in the registry line that declared them. The handler fetched
worksheets and returned them as the whole analysis, so an agent asked to "analyse this workbook
including its tables" set the flag, got a worksheet list with no tables and no error, and
reported that the workbook had none.

Tables need a second Graph call, so the flag now controls whether that call happens.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from lfx.components.microsoft.connector_service.adapters.graph_operations.adapter import _GRAPH_OPERATIONS

ITEM = "016LO3XG"
WORKSHEETS = [{"id": "s1", "name": "Sheet1"}, {"id": "s2", "name": "Sheet2"}]
TABLES = [{"id": "t1", "name": "Budget"}]


class _Response:
    def __init__(self, value):
        self._value = value
        self.content = b"{}"

    def json(self):
        return {"value": self._value}


async def run(payload: dict, *, tables_fail: bool = False):
    """Execute the handler against a stubbed Graph, recording every path it requests."""
    paths: list[str] = []

    async def send(operation, request, access_token):  # noqa: ARG001
        paths.append(request.path)
        if request.path.endswith("/tables"):
            if tables_fail:
                msg = "graph exploded"
                raise RuntimeError(msg)
            return _Response(TABLES)
        return _Response(WORKSHEETS)

    context = SimpleNamespace(operation="excel.analyze_workbook", payload=payload, access_token="t", send=send)  # noqa: S106
    result = await _GRAPH_OPERATIONS["excel.analyze_workbook"].execute(context)
    return paths, result


async def test_worksheets_are_always_returned():
    paths, result = await run({"item_id": ITEM})

    assert paths == [f"/me/drive/items/{ITEM}/workbook/worksheets"]
    assert [w["name"] for w in result["analysis"]["worksheets"]] == ["Sheet1", "Sheet2"]


async def test_tables_are_not_fetched_unless_asked_for():
    # The second call costs a round trip; it must not happen by default.
    paths, result = await run({"item_id": ITEM})

    assert not any(p.endswith("/tables") for p in paths)
    assert "tables" not in result["analysis"]


@pytest.mark.parametrize("flag", [True, "true", "True", "yes", "1"])
async def test_include_tables_fetches_them(flag):
    # A model sends the string form as often as the boolean.
    paths, result = await run({"item_id": ITEM, "include_tables": flag})

    assert f"/me/drive/items/{ITEM}/workbook/tables" in paths
    assert [t["name"] for t in result["analysis"]["tables"]] == ["Budget"]


@pytest.mark.parametrize("flag", [False, "false", "no", "0", None, ""])
async def test_a_falsey_flag_does_not_fetch_tables(flag):
    paths, _ = await run({"item_id": ITEM, "include_tables": flag})

    assert not any(p.endswith("/tables") for p in paths)


async def test_a_failed_table_fetch_does_not_lose_the_worksheets():
    # An optional extra failing must not cost the caller the answer they would have had.
    _paths, result = await run({"item_id": ITEM, "include_tables": True}, tables_fail=True)

    assert [w["name"] for w in result["analysis"]["worksheets"]] == ["Sheet1", "Sheet2"]
    assert "tables_error" in result["analysis"]


async def test_an_explicit_drive_id_is_honoured():
    paths, _ = await run({"item_id": ITEM, "drive_id": "b!drive", "include_tables": True})

    assert all(p.startswith("/drives/b%21drive/items/") for p in paths), paths
