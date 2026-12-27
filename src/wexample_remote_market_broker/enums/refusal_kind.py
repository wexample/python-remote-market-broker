from __future__ import annotations

from enum import Enum


class RefusalKind(str, Enum):
    """What a broker's refusal means to whoever asked — what to do next depends
    on it, never on the broker's own words."""

    # The account sent more than the broker allows: the same request, asked
    # later, may go through.
    RATE_LIMITED = "rate_limited"
    # The order named is no longer there — filled, taken off already, never
    # placed: asking again changes nothing, reading it back says how it ended.
    GONE = "gone"
    # Sent too late: past the moment it could still be taken, it was not looked
    # at — the same request, sent again in time, may go through.
    EXPIRED = "expired"
    # Anything else: the request itself is refused, as it is.
    OTHER = "other"
