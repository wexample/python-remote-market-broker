from __future__ import annotations

from typing import ClassVar

from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.exception.broker_exception import BrokerException


@base_class
class BrokerNotConfiguredException(BrokerException):
    """The broker was asked for what its missing credentials would give: nothing
    failed outside, the account is not set up for it. An app reading every
    broker passes over it."""

    error_code: ClassVar[str] = "BROKER_NOT_CONFIGURED"
