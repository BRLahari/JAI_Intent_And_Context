"""Operation phase contracts for Microsoft connector operations."""

from enum import Enum


class OperationPhase(str, Enum):
    """Stable delivery phases for Microsoft connector operations."""

    PHASE_1 = "phase_1"
    PHASE_2 = "phase_2"
    PHASE_3 = "phase_3"
