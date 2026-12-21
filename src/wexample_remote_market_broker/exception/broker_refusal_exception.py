from __future__ import annotations

from typing import ClassVar

from wexample_helpers.classes.field import public_field
from wexample_helpers.decorator.base_class import base_class

from wexample_remote_market_broker.enums.refusal_kind import RefusalKind
from wexample_remote_market_broker.exception.broker_exception import BrokerException


@base_class
class BrokerRefusalException(BrokerException):
    """The broker answered, and said no: what was asked was not done. The one
    failure whose outcome is known — an order refused is not at the broker, an
    order that could not be taken off was not touched. The message is the
    broker's own words; `kind` is what they mean to whoever asked."""

    error_code: ClassVar[str] = "BROKER_REFUSED"
    kind: RefusalKind = public_field(
        default=RefusalKind.OTHER,
        description="What the refusal means: asked too much, the order gone, or anything else.",
    )
