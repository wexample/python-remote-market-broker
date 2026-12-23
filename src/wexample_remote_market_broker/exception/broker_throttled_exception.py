from __future__ import annotations

from typing import ClassVar

from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.exception.broker_exception import BrokerException


@base_class
class BrokerThrottledException(BrokerException):
    """Nothing was asked: the account has spent, for now, its share of what its
    broker lets it read. Not a silence — the broker is there, and was not
    reached for —: the same reading goes a moment later."""

    error_code: ClassVar[str] = "BROKER_THROTTLED"
