"""Power BI and Fabric must honour the request fields they advertise.

The same shape as the earlier connector sweep: the registry tells the model a field
exists, the model fills it in, and the builder drops it. Both failures return 200 with a
wrong answer rather than an error, so neither would surface in ordinary use.

* Power BI's REST surface is OData, so paging is ``$top``. The builder forwarded the bare
  ``top``, which Power BI does not recognise and silently ignores -- "list my first 5
  workspaces" returned every workspace and the model presented the first five as if that
  were the whole set.
* Fabric's ``list_workspaces`` advertised ``top`` and its builder began ``del payload``.
  Fabric pages by continuation token and rejects ``$top``, so honouring the field at all
  means applying it to the response, the same way ``teams.list_teams`` does.
* Both Power BI query builders hardcoded ``/groups/{workspace_id}``, so a dataset in the
  caller's own My workspace -- which has no group id, and which ``list_datasets`` returns
  without one -- produced ``/groups/None/...``.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.fabric import _FABRIC_OPERATIONS, _apply_limit
from lfx.components.microsoft.connector_service.adapters.powerbi import _POWERBI_OPERATIONS
from lfx.components.microsoft.connector_service.registry import get_operation_spec

DATASET = "cfafbeb1-8037-4d0c-896e-a46fb27ff229"
WORKSPACE = "f089354e-8366-4e18-aea3-4cb4a3a50b48"


def powerbi(operation: str, payload: dict):
    return _POWERBI_OPERATIONS[operation].build_request(payload)


# --- Power BI paging is $top ---------------------------------------------------------------


def test_a_workspace_limit_reaches_power_bi_as_odata():
    assert powerbi("powerbi.list_workspaces", {"top": 5}).params == {"$top": 5}


def test_a_filter_is_also_odata():
    params = powerbi("powerbi.list_workspaces", {"top": 5, "filter": "name eq 'Sales'"}).params

    assert params["$filter"] == "name eq 'Sales'"


def test_no_options_sends_no_params():
    assert powerbi("powerbi.list_workspaces", {}).params == {}


def test_the_registry_advertises_the_limit_it_now_honours():
    assert "top" in get_operation_spec("powerbi.list_workspaces").request_fields


# --- My workspace has no group id ----------------------------------------------------------


def test_querying_a_personal_dataset_does_not_invent_a_group():
    request = powerbi("powerbi.query_dataset", {"dataset_id": DATASET, "query": "EVALUATE Sales"})

    assert request.path == f"/datasets/{DATASET}/executeQueries"
    assert "None" not in request.path


def test_refreshing_a_personal_dataset_does_not_invent_a_group():
    request = powerbi("powerbi.refresh_dataset", {"dataset_id": DATASET})

    assert request.path == f"/datasets/{DATASET}/refreshes"
    assert "None" not in request.path


@pytest.mark.parametrize(
    ("operation", "suffix"),
    [("powerbi.query_dataset", "executeQueries"), ("powerbi.refresh_dataset", "refreshes")],
)
def test_an_explicit_workspace_is_still_addressed(operation, suffix):
    request = powerbi(operation, {"workspace_id": WORKSPACE, "dataset_id": DATASET, "query": "EVALUATE Sales"})

    assert request.path == f"/groups/{WORKSPACE}/datasets/{DATASET}/{suffix}"


def test_listing_reports_without_a_workspace_reads_my_workspace():
    assert powerbi("powerbi.list_reports", {}).path == "/reports"


@pytest.mark.parametrize(
    "operation",
    ["powerbi.list_reports", "powerbi.list_datasets", "powerbi.query_dataset", "powerbi.refresh_dataset"],
)
def test_no_power_bi_builder_emits_a_none_segment(operation):
    path = powerbi(operation, {"dataset_id": DATASET, "report_id": "r"}).path

    assert "/None" not in path
    assert "//" not in path


# --- Fabric applies its limit to the response ----------------------------------------------


def test_fabric_declares_which_collection_its_limit_truncates():
    assert _FABRIC_OPERATIONS["fabric.list_workspaces"].limit_field == "workspaces"


def test_a_fabric_limit_truncates_the_collection():
    result = _apply_limit({"workspaces": [{"id": n} for n in range(10)]}, "workspaces", 3)

    assert len(result["workspaces"]) == 3


def test_no_limit_returns_everything():
    result = _apply_limit({"workspaces": [{"id": n} for n in range(10)]}, "workspaces", None)

    assert len(result["workspaces"]) == 10


@pytest.mark.parametrize("nonsense", ["", "abc", 0, -1, None])
def test_a_limit_that_is_not_a_count_is_ignored_rather_than_emptying_the_answer(nonsense):
    result = _apply_limit({"workspaces": [{"id": 1}, {"id": 2}]}, "workspaces", nonsense)

    assert len(result["workspaces"]) == 2


def test_a_limit_larger_than_the_result_is_harmless():
    result = _apply_limit({"workspaces": [{"id": 1}]}, "workspaces", 50)

    assert len(result["workspaces"]) == 1


def test_operations_without_a_limit_field_are_untouched():
    result = _apply_limit({"items": [{"id": 1}, {"id": 2}]}, None, 1)

    assert len(result["items"]) == 2


async def test_the_limit_is_applied_end_to_end():
    class _Response:
        content = b"{}"

        def json(self):
            return {"value": [{"id": f"ws{n}"} for n in range(10)]}

    operation = _FABRIC_OPERATIONS["fabric.list_workspaces"]
    request = operation.build_request({"top": 2})
    result = _apply_limit(operation.build_result(_Response()), operation.limit_field, 2)

    assert request.path == "/workspaces"
    assert [w["id"] for w in result["workspaces"]] == ["ws0", "ws1"]


def test_fabric_item_type_is_still_pushed_down():
    # list_items advertises `type`, and Fabric does accept it as a query option, so this
    # one must not be moved client-side.
    request = _FABRIC_OPERATIONS["fabric.list_items"].build_request({"workspace_id": WORKSPACE, "type": "Lakehouse"})

    assert request.params == {"type": "Lakehouse"}
