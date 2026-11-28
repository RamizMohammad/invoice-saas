from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """
    owner   created the account; one per account; manages everyone
    admin   adds and removes members
    member  uses the dashboard
    """

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
