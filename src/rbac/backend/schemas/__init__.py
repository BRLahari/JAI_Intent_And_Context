"""Schema contracts for the RBAC backend package.

The modules in this package intentionally depend only on model/service-safe
vocabulary and must not import frontend code or API route handlers.
"""

from __future__ import annotations

__all__ = [
    "audit",
    "distribution",
    "groups",
    "memberships",
    "workflow_assignments",
]
