"""Canonical Microsoft connector OAuth scope catalog."""

from __future__ import annotations

REQUIRED_BASE_SCOPES: tuple[str, ...] = ("offline_access", "User.Read")

APPROVED_MICROSOFT_SCOPES: tuple[str, ...] = (
    "offline_access",
    "User.Read",
    "Mail.Read",
    "Mail.ReadWrite",
    "Mail.Send",
    "Calendars.Read",
    "Calendars.ReadWrite",
    "Sites.Read.All",
    "Sites.ReadWrite.All",
    "Files.Read",
    "Files.ReadWrite",
    "Files.Read.All",
    "Files.ReadWrite.All",
    "Tasks.Read",
    "Tasks.ReadWrite",
    "Team.ReadBasic.All",
    "Channel.ReadBasic.All",
    "Chat.Read",
    "ChannelMessage.Send",
    "ChatMessage.Send",
    "Group.Read.All",
    "Group.ReadWrite.All",
    "Planner.Read.All",
    "Planner.ReadWrite.All",
    "Bookings.Read.All",
    "Bookings.Manage.All",
    "Workspace.Read.All",
    "Report.Read.All",
    "Dataset.Read.All",
    "Dataset.ReadWrite.All",
    "Fabric.Read.All",
    "Fabric.ReadWrite.All",
    "user_impersonation",
)

APPROVED_MICROSOFT_SCOPE_SET: frozenset[str] = frozenset(APPROVED_MICROSOFT_SCOPES)
