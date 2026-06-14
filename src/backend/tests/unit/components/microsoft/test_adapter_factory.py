from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.api_family import ServiceName
from lfx.components.microsoft._shared.errors import MicrosoftConnectorError, MicrosoftErrorCode
from lfx.components.microsoft.connector_service.adapters.dataverse import DataverseAdapter
from lfx.components.microsoft.connector_service.adapters.fabric import FabricAdapter
from lfx.components.microsoft.connector_service.adapters.factory import get_adapter
from lfx.components.microsoft.connector_service.adapters.graph import MicrosoftGraphAdapter
from lfx.components.microsoft.connector_service.adapters.mock import MockMicrosoftAdapter
from lfx.components.microsoft.connector_service.adapters.powerbi import PowerBIAdapter


@pytest.mark.parametrize("service", ["graph", "powerbi", "fabric", "dataverse", "unknown-service", "anything"])
def test_mock_mode_returns_mock_adapter_for_any_service(service: str) -> None:
    assert isinstance(get_adapter(service, "mock"), MockMicrosoftAdapter)


@pytest.mark.parametrize(
    ("service", "adapter_type"),
    [
        (ServiceName.GRAPH, MicrosoftGraphAdapter),
        (ServiceName.POWERBI, PowerBIAdapter),
        (ServiceName.FABRIC, FabricAdapter),
        (ServiceName.DATAVERSE, DataverseAdapter),
    ],
)
def test_live_mode_returns_service_adapter(service: ServiceName, adapter_type: type[object]) -> None:
    assert isinstance(get_adapter(service, "live"), adapter_type)


def test_backward_graph_import_exports_microsoft_graph_adapter() -> None:
    from lfx.components.microsoft.connector_service.adapters.graph import (
        MicrosoftGraphAdapter as BackwardCompatibleGraphAdapter,
    )
    from lfx.components.microsoft.connector_service.adapters.graph_operations import (
        MicrosoftGraphAdapter as GraphOperationsAdapter,
    )

    assert BackwardCompatibleGraphAdapter is GraphOperationsAdapter


def test_factory_creates_live_graph_adapter_from_backward_import() -> None:
    adapter = get_adapter("graph", "live")

    assert isinstance(adapter, MicrosoftGraphAdapter)


def test_unknown_live_service_returns_stable_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_adapter("unknown-service", "live")

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"service": "unknown-service"}
