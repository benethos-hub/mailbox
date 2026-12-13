"""A user's effective rights as the user page shows them.

The domain works out the rights: the user's grants and those of its roles
together. This module only groups them for reading. A group whose
operations are all held shows as the group, the rest as single
operations. Accounts with the same rights and the same sending share a
row, which names them.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ...domain.rights import permissions
from ...domain.users import EffectiveRights, Sending


@dataclass(frozen=True)
class AccountRow:
    email: str
    groups: list[str]
    operations: list[str]
    sending: list[Sending]
    warnings: list[str]
    # Its rights and sending are what an account added later would get.
    as_a_new_account: bool


@dataclass(frozen=True)
class SharedRow:
    """Accounts with the same rights and the same sending. ``every``: they
    are every account, and the grants on every account give them just
    these rights and this sending."""

    emails: list[str]
    every: bool
    groups: list[str]
    operations: list[str]
    sending: list[Sending]
    warnings: list[str]


@dataclass(frozen=True)
class EffectiveView:
    accounts: list[AccountRow]
    groups: list[str]
    operations: list[str]
    shared: list[SharedRow]
    # Whether every account holds the same rights, sending aside: the
    # overview then names them once.
    same: bool


def view_of(rights: EffectiveRights) -> EffectiveView:
    rows = []
    for account in rights.accounts:
        shown = permissions.summarize(account.rights, permissions.ON_AN_ACCOUNT)
        rows.append(
            AccountRow(
                email=account.email,
                groups=shown.groups,
                operations=shown.operations,
                sending=account.sending,
                warnings=account.warnings,
                as_a_new_account=account.as_a_new_account,
            )
        )
    shown = permissions.summarize(rights.operations, permissions.SERVICE)
    return EffectiveView(
        accounts=rows,
        groups=shown.groups,
        operations=shown.operations,
        shared=_shared(rows, rights.every_account),
        same=len({(tuple(r.groups), tuple(r.operations)) for r in rows}) == 1,
    )


def _shared(rows: list[AccountRow], every_account: bool) -> list[SharedRow]:
    """The rows of accounts alike, in the order of their first account."""
    shared: list[SharedRow] = []
    for row in rows:
        alike = next(
            (
                one
                for one in shared
                if (one.groups, one.operations, one.sending, one.warnings)
                == (row.groups, row.operations, row.sending, row.warnings)
            ),
            None,
        )
        if alike is None:
            shared.append(
                SharedRow(
                    emails=[row.email],
                    every=False,
                    groups=row.groups,
                    operations=row.operations,
                    sending=row.sending,
                    warnings=row.warnings,
                )
            )
        else:
            alike.emails.append(row.email)
    if (
        every_account
        and len(shared) == 1
        and len(rows) > 1
        and rows[0].as_a_new_account
    ):
        shared[0] = replace(shared[0], every=True)
    return shared
