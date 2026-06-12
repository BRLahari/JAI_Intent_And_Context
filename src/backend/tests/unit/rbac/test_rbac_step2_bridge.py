# ruff: noqa: E402, F403
"""Bridge RBAC Step 2 tests into the repository pytest testpaths."""

pytest_plugins = ("rbac.backend.tests.fixtures",)

from rbac.backend.tests.test_audit import *
from rbac.backend.tests.test_authorization import *
from rbac.backend.tests.test_distribution import *
from rbac.backend.tests.test_groups import *
from rbac.backend.tests.test_memberships import *
from rbac.backend.tests.test_sanitizer import *
from rbac.backend.tests.test_session_only import *
from rbac.backend.tests.test_workflow_assignment import *
