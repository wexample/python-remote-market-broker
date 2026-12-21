from __future__ import annotations

from typing import ClassVar

from wexample_helpers.decorator.base_class import base_class
from wexample_helpers.exception.undefined_exception import UndefinedException


@base_class
class BrokerException(UndefinedException):
    """A broker refused or failed a call, or answered what cannot be read. The
    message is safe to log, not to show.

    The family's own, not wexample-remote's RemoteException: it is raised alike
    by a broker that is no remote — a paper account, a fake one —, which has no
    key among the remotes to carry.

    Raised by an order sent, it says nothing of whether the order was placed:
    it may rest at the broker. Only a BrokerRefusalException says it is not."""

    error_code: ClassVar[str] = "BROKER_FAILED"
