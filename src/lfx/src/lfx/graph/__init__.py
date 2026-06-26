from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from lfx.graph.edge.base import Edge
    from lfx.graph.graph.base import Graph
    from lfx.graph.vertex.base import Vertex
    from lfx.graph.vertex.vertex_types import CustomComponentVertex, InterfaceVertex, StateVertex

_EXPORTS = {
    "Edge": ("lfx.graph.edge.base", "Edge"),
    "Graph": ("lfx.graph.graph.base", "Graph"),
    "Vertex": ("lfx.graph.vertex.base", "Vertex"),
    "CustomComponentVertex": ("lfx.graph.vertex.vertex_types", "CustomComponentVertex"),
    "InterfaceVertex": ("lfx.graph.vertex.vertex_types", "InterfaceVertex"),
    "StateVertex": ("lfx.graph.vertex.vertex_types", "StateVertex"),
}

__all__ = ["CustomComponentVertex", "Edge", "Graph", "InterfaceVertex", "StateVertex", "Vertex"]


def __getattr__(name: str) -> Any:
    if name not in _EXPORTS:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)

    module_name, attr_name = _EXPORTS[name]
    module = importlib.import_module(module_name)
    value = getattr(module, attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
