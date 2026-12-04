"""The error ``BudgetSpentError``."""

from __future__ import annotations

from .gateway_unavailable import GatewayUnavailableError

__all__ = ["BudgetSpentError"]


class BudgetSpentError(GatewayUnavailableError):
    """The gateway refused the key as its budget is spent. The agent waits
    as for a gateway that is away, until the budget is raised or renewed:
    no attempt of a message is counted for it."""

    code = "budget_spent"
