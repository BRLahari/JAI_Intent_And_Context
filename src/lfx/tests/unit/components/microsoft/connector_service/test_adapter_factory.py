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


def test_get_adapter_mock_mode_ignores_service() -> None:
    assert isinstance(get_adapter("unknown-service", "mock"), MockMicrosoftAdapter)


@pytest.mark.parametrize(
    ("service", "adapter_type"),
    [
        (ServiceName.GRAPH, MicrosoftGraphAdapter),
        (ServiceName.POWERBI, PowerBIAdapter),
        (ServiceName.FABRIC, FabricAdapter),
        (ServiceName.DATAVERSE, DataverseAdapter),
    ],
)
def test_get_adapter_live_mode_maps_supported_services(service: ServiceName, adapter_type: type[object]) -> None:
    assert isinstance(get_adapter(service, "live"), adapter_type)


def test_get_adapter_rejects_invalid_mode_with_stable_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_adapter("graph", "invalid")

    assert exc_info.value.code == MicrosoftErrorCode.INVALID_INPUT.value


def test_get_adapter_rejects_unknown_live_service_with_stable_error() -> None:
    with pytest.raises(MicrosoftConnectorError) as exc_info:
        get_adapter("unknown-service", "live")

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
