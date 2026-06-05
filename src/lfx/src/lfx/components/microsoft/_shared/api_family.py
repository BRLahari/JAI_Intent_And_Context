"""Microsoft API family and service contracts."""

from enum import Enum


class ApiFamily(str, Enum):
    """Stable Microsoft API families supported by the connector service."""

    MICROSOFT_GRAPH = "microsoft_graph"
    POWERBI_REST = "powerbi_rest"
    FABRIC_REST = "fabric_rest"
    DATAVERSE_WEB_API = "dataverse_web_api"


class ServiceName(str, Enum):
    """Stable Microsoft service names exposed by connector operations."""

    GRAPH = "graph"
    POWERBI = "powerbi"
    FABRIC = "fabric"
    DATAVERSE = "dataverse"
