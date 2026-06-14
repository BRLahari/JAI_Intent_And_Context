from __future__ import annotations

import pytest
from lfx.components.microsoft.bookings import MicrosoftBookingsOperation
from lfx.components.microsoft.dataverse import DataverseOperation
from lfx.components.microsoft.dynamics import Dynamics365Operation
from lfx.components.microsoft.fabric import MicrosoftFabricOperation
from lfx.io import DictInput


@pytest.mark.parametrize(
    "component_class",
    [
        MicrosoftBookingsOperation,
        DataverseOperation,
        Dynamics365Operation,
        MicrosoftFabricOperation,
    ],
)
def test_microsoft_application_dict_inputs_render_with_dict_defaults(component_class) -> None:
    """Every DictInput rendered in the component template must have a dict default."""
    rendered = component_class().to_frontend_node()
    template = rendered["data"]["node"]["template"]
    dict_fields = {
        name: field
        for name, field in template.items()
        if field.get("_input_type") == DictInput.__name__
    }

    assert dict_fields, f"{component_class.__name__} should render DictInput fields"
    assert not [name for name, field in dict_fields.items() if not isinstance(field.get("value"), dict)]


@pytest.mark.parametrize(
    "component_class",
    [
        MicrosoftBookingsOperation,
        DataverseOperation,
        Dynamics365Operation,
        MicrosoftFabricOperation,
    ],
)
def test_microsoft_application_dict_inputs_are_declared_with_dict_defaults(component_class) -> None:
    """Class-level declarations should instantiate DictInput objects with dict defaults."""
    dict_inputs = [input_ for input_ in component_class.inputs if isinstance(input_, DictInput)]

    assert dict_inputs, f"{component_class.__name__} should declare DictInput fields"
    assert not [input_.name for input_ in dict_inputs if not isinstance(input_.value, dict)]
