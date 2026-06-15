"""Bridge RBAC group API tests into the langflow-base test tree."""

from rbac.backend.tests.fixtures import rbac_session  # noqa: F401
from rbac.backend.tests.test_groups_api import *  # noqa: F403
from rbac.backend.tests.test_groups_api import _auth_service  # noqa: F401
