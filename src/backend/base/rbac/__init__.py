"""Import shim for repository-level RBAC extension modules."""

from pathlib import Path
from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)  # type: ignore[name-defined]
_RBAC_EXTENSION_PATH = Path(__file__).resolve().parents[3] / "rbac"
if _RBAC_EXTENSION_PATH.exists():
    __path__.append(str(_RBAC_EXTENSION_PATH))  # type: ignore[name-defined]
