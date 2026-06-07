from __future__ import annotations

import pytest
from lfx.components.microsoft._shared.api_family import ApiFamily, ServiceName
from lfx.components.microsoft._shared.errors import MicrosoftErrorCode
from lfx.components.microsoft._shared.operation_phase import OperationPhase
from lfx.components.microsoft._shared.risk import RiskLevel
from lfx.components.microsoft._shared.schemas import MicrosoftInvokeRequest
from lfx.components.microsoft.connector_service.adapters.base import MicrosoftAdapterError
from lfx.components.microsoft.connector_service.adapters.dataverse import DataverseAdapter, normalize_environment_url
from lfx.components.microsoft.connector_service.adapters.fabric import FabricAdapter
from lfx.components.microsoft.connector_service.adapters.powerbi import PowerBIAdapter
from lfx.components.microsoft.connector_service.registry.operation_spec import OperationSpec

_ACCESS_TOKEN = "secret-access-token"  # noqa: S105


def _operation_phase(service: ServiceName) -> OperationPhase:
    if service in {ServiceName.POWERBI, ServiceName.FABRIC}:
        return OperationPhase.PHASE_2
    return OperationPhase.PHASE_3


def _unmapped_spec(service: ServiceName, api_family: ApiFamily) -> OperationSpec:
    return OperationSpec(
        operation=f"{service.value}.future.operation",
        application=f"Microsoft {service.value}",
        service=service,
        api_family=api_family,
        risk_level=RiskLevel.READ,
        phase=_operation_phase(service),
        required_scopes=("Read.All",),
        description="Unmapped test operation.",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("adapter", "operation_spec"),
    [
        (PowerBIAdapter(), _unmapped_spec(ServiceName.POWERBI, ApiFamily.POWERBI_REST)),
        (FabricAdapter(), _unmapped_spec(ServiceName.FABRIC, ApiFamily.FABRIC_REST)),
    ],
)
async def test_powerbi_and_fabric_missing_mappings_return_not_implemented(
    adapter: PowerBIAdapter | FabricAdapter,
    operation_spec: OperationSpec,
) -> None:
    with pytest.raises(MicrosoftAdapterError) as exc_info:
        await adapter.execute(
            operation_spec,
            MicrosoftInvokeRequest(operation=operation_spec.operation, connection_id="conn-1"),
            _ACCESS_TOKEN,
        )

    assert exc_info.value.code == MicrosoftErrorCode.OPERATION_NOT_IMPLEMENTED.value
    assert exc_info.value.details == {"operation": operation_spec.operation}


def test_dataverse_environment_url_normalization() -> None:
    assert normalize_environment_url(" HTTPS://ORG.CRM.DYNAMICS.COM/ ") == "https://org.crm.dynamics.com"
    assert DataverseAdapter("https://ORG.CRM.DYNAMICS.COM/")._environment_url == "https://org.crm.dynamics.com"


@pytest.mark.parametrize(
    "environment_url",
    [
        "https://evil.example",
        "https://localhost",
        "https://127.0.0.1",
        "https://10.0.0.1",
        "https://169.254.169.254/latest/meta-data",
        "https://metadata.google.internal",
    ],
)
def test_dataverse_rejects_untrusted_hosts_and_metadata_endpoints(environment_url: str) -> None:
    with pytest.raises((ValueError, MicrosoftAdapterError)):
        DataverseAdapter(environment_url)
