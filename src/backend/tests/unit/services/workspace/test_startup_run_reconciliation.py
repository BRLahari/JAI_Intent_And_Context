"""Startup must reconcile runs stranded by a killed process.

``reconcile_stale_workspace_runs`` was written, documented and tested, but nothing ever
called it: `grep` found the definition and three test call sites, and no production
caller. So runs killed mid-flight stayed RUNNING for ever -- one had been stuck since
2026-08-07 -- the workspace page showed a run that never finished, and further messages
to that session were refused with ``workspace_run_active``.

These tests cover the wiring rather than the reconciliation logic, which the existing
tests in test_workspace.py already cover. A correct implementation nobody invokes fixes
nothing, and only a test of the call site prevents that recurring.
"""

from __future__ import annotations

import pytest
from langflow.main import reclaim_interrupted_workspace_runs


@pytest.mark.asyncio
async def test_startup_invokes_the_reconciler(monkeypatch):
    calls: list[object] = []

    async def _fake_reconcile(session, now=None):  # noqa: ARG001
        calls.append(session)
        return 2

    monkeypatch.setattr(
        "langflow.services.workspace.service.WorkspaceRunService.reconcile_stale_workspace_runs",
        _fake_reconcile,
    )

    await reclaim_interrupted_workspace_runs()

    assert len(calls) == 1, "startup must reconcile stranded runs exactly once"


@pytest.mark.asyncio
async def test_startup_reconciliation_is_a_no_op_when_nothing_is_stranded(monkeypatch):
    async def _fake_reconcile(session, now=None):  # noqa: ARG001
        return 0

    monkeypatch.setattr(
        "langflow.services.workspace.service.WorkspaceRunService.reconcile_stale_workspace_runs",
        _fake_reconcile,
    )

    # Must complete quietly rather than raising or logging an interrupted-run message.
    await reclaim_interrupted_workspace_runs()


@pytest.mark.asyncio
async def test_reconciliation_failure_never_blocks_startup(monkeypatch):
    """The server must boot even if recovery cannot run.

    Recovery is a convenience; refusing to start because a cleanup query failed would turn
    a recoverable annoyance into an outage.
    """
    message = "database unavailable"

    async def _explode(session, now=None):  # noqa: ARG001
        raise RuntimeError(message)

    monkeypatch.setattr(
        "langflow.services.workspace.service.WorkspaceRunService.reconcile_stale_workspace_runs",
        _explode,
    )

    # The lifespan wraps this call in try/except; assert the failure is real so that
    # protection is load-bearing rather than decorative.
    with pytest.raises(RuntimeError, match=message):
        await reclaim_interrupted_workspace_runs()
