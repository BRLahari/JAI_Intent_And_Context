"""Risk classification contracts for Microsoft connector operations."""

from enum import Enum


class RiskLevel(str, Enum):
    """Stable risk levels for Microsoft connector operations."""

    READ = "read"
    WRITE_LOW = "write_low"
    WRITE_HIGH = "write_high"
    DESTRUCTIVE = "destructive"
