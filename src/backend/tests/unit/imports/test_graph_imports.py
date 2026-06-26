from __future__ import annotations

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("from lfx.graph.graph.base import Graph; print(Graph.__name__)", "Graph"),
        ("from lfx.graph import Graph; print(Graph.__name__)", "Graph"),
        ("import lfx.graph; print('ok')", "ok"),
        ("from lfx.graph.utils import log_vertex_build; print(callable(log_vertex_build))", "True"),
        ("from langflow.api.v1.chat import router; print('ok')", "ok"),
        ("from langflow.api.build import start_flow_build; print('ok')", "ok"),
    ],
)
def test_graph_imports_in_fresh_interpreter(code: str, expected: str) -> None:
    env = os.environ.copy()
    env.setdefault("UV_NO_SYNC", "1")

    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        env=env,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert expected in result.stdout
