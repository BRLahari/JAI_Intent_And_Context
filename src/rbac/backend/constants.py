"""Constants for RBAC V1."""

ROLE_OWNER = "OWNER"
ROLE_ADMIN = "ADMIN"
ROLE_USER = "USER"

DISTRIBUTION_MODE_COPY = "COPY"

DISTRIBUTION_STATUS_SUCCESS = "SUCCESS"
DISTRIBUTION_STATUS_FAILED = "FAILED"
DISTRIBUTION_STATUS_SKIPPED = "SKIPPED"

RECEIVED_WORKFLOWS_FOLDER_NAME = "Received Workflows"
SENSITIVE_MASK = "******"

DEFAULT_PERMISSION_TEMPLATE = [
    "Workflow:Create",
    "Workflow:Read",
    "Workflow:Update",
    "Workflow:Delete",
    "Workflow:Execute",
    "Workflow:AssignToGroup",
    "Workflow:Distribute",
    "Workflow:ViewHistory",
    "Workflow:ViewMessages",
    "Workflow:ViewLogs",
    "Project:ReadLinked",
    "Group:Read",
    "Group:ManageMembers",
]
