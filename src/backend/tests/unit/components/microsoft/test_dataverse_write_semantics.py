"""Dataverse writes must not create, clear or silently discard data.

Three defects of the same kind -- the adapter spoke OData but did not send the headers
OData requires, so the server's defaults applied instead of the caller's intent:

* A PATCH to a record id that does not exist is an **upsert** in Dataverse. It creates the
  row. ``dynamics.update_opportunity`` with a mistyped id therefore invented an
  opportunity and reported success. ``If-Match: *`` requires the row to exist.
* A create or update answers ``204 No Content`` unless the caller asks for the row back,
  so every write returned ``{"record": {}}`` -- indistinguishable from a write that
  changed nothing. ``Prefer: return=representation`` asks for it.
* The Dynamics builders assembled a fixed dict of every field they know, so creating a
  lead with only a company sent ``"firstname": null`` as well. Dataverse reads an explicit
  null as "clear this attribute", which on an update erases columns the caller never
  mentioned.
"""

from __future__ import annotations

import pytest
from lfx.components.microsoft.connector_service.adapters.dataverse import (
    _DATAVERSE_OPERATIONS,
    _ODATA_HEADERS,
)

RECORD = "8f14e45f-ceea-467a-9ba5-1e2f3a4b5c6d"


def build(operation: str, payload: dict):
    return _DATAVERSE_OPERATIONS[operation].build_request(payload)


# --- a PATCH must not create the row it claims to update ----------------------------------


@pytest.mark.parametrize(
    ("operation", "payload"),
    [
        ("dataverse.update_record", {"table": "accounts", "record_id": RECORD, "values": {"name": "X"}}),
        ("dynamics.update_opportunity", {"opportunity_id": RECORD, "changes": {"name": "X"}}),
    ],
)
def test_an_update_requires_the_record_to_already_exist(operation, payload):
    request = build(operation, payload)

    assert request.method == "PATCH"
    assert request.headers["If-Match"] == "*"


# --- a write must return what it wrote ----------------------------------------------------


@pytest.mark.parametrize(
    ("operation", "payload"),
    [
        ("dataverse.create_record", {"table": "leads", "values": {"subject": "S"}}),
        ("dataverse.update_record", {"table": "leads", "record_id": RECORD, "values": {"subject": "S"}}),
        ("dynamics.create_lead", {"company": "Acme"}),
        ("dynamics.create_case", {"title": "T"}),
        ("dynamics.add_activity", {"subject": "S"}),
        ("dynamics.update_opportunity", {"opportunity_id": RECORD, "changes": {"name": "N"}}),
    ],
)
def test_every_write_asks_for_the_row_back(operation, payload):
    assert build(operation, payload).headers["Prefer"] == "return=representation"


# --- absent fields must not become nulls --------------------------------------------------


def test_a_lead_sends_only_what_the_caller_supplied():
    request = build("dynamics.create_lead", {"company": "Acme", "email": "a@b.test"})

    assert request.json == {"companyname": "Acme", "emailaddress1": "a@b.test"}
    assert None not in request.json.values()


@pytest.mark.parametrize(
    ("operation", "payload"),
    [
        ("dynamics.create_lead", {"subject": "S"}),
        ("dynamics.create_case", {"title": "T"}),
        ("dynamics.add_activity", {"subject": "S"}),
    ],
)
def test_no_dynamics_write_sends_a_null_value(operation, payload):
    assert all(value is not None for value in build(operation, payload).json.values())


def test_a_case_still_binds_its_customer():
    request = build("dynamics.create_case", {"title": "T", "customer_id": RECORD})

    assert request.json["customerid_account@odata.bind"] == f"/accounts({RECORD})"


# --- flags that arrive as strings ---------------------------------------------------------


@pytest.mark.parametrize("falsey", [False, "false", "False", "no", "0", "off"])
def test_a_string_false_actually_turns_the_expansion_off(falsey):
    # Every non-empty string is truthy, so include_cases="false" expanded cases anyway --
    # the model sends the string form about as often as the boolean.
    request = build("dynamics.get_account_summary", {"account_id": RECORD, "include_cases": falsey})

    assert "incident_customer_accounts" not in request.params.get("$expand", "")


@pytest.mark.parametrize("truthy", [True, "true", "yes", "1"])
def test_a_string_true_still_expands(truthy):
    request = build("dynamics.get_account_summary", {"account_id": RECORD, "include_cases": truthy})

    assert "incident_customer_accounts" in request.params["$expand"]


def test_both_expansions_are_on_by_default():
    expand = build("dynamics.get_account_summary", {"account_id": RECORD}).params["$expand"]

    assert "opportunity_customer_accounts" in expand
    assert "incident_customer_accounts" in expand


def test_turning_both_off_omits_the_expand_entirely():
    request = build(
        "dynamics.get_account_summary",
        {"account_id": RECORD, "include_cases": "false", "include_opportunities": "false"},
    )

    assert "$expand" not in request.params


# --- OData negotiation --------------------------------------------------------------------


def test_the_odata_baseline_declares_a_version():
    # Dataverse behaviour differs per endpoint when the version is not negotiated.
    assert _ODATA_HEADERS["OData-Version"] == "4.0"
    assert _ODATA_HEADERS["OData-MaxVersion"] == "4.0"


def test_reads_carry_no_write_headers():
    # If-Match on a read would turn a missing row into a different error, and asking for a
    # representation of a GET is meaningless.
    request = build("dataverse.get_record", {"table": "accounts", "record_id": RECORD})

    assert request.headers is None
    assert request.json is None
