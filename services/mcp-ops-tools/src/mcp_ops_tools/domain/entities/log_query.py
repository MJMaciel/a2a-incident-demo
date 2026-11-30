from dataclasses import dataclass
from datetime import datetime

from mcp_ops_tools.domain.errors.exceptions import (
    DatesInputError,
    LogQueryLimitError,
    NaiveDatetimeError,
)
from mcp_ops_tools.domain.value_objects.log_level import LogLevel

MIN_LIMIT = 1
MAX_LIMIT = 200


@dataclass(frozen=True)
class LogQuery:
    service: str | None = None
    text: str | None = None
    since: datetime | None = None
    until: datetime | None = None
    levels: tuple[LogLevel, ...] = ()
    limit: int = 50

    def __post_init__(self) -> None:
        if not MIN_LIMIT <= self.limit <= MAX_LIMIT:
            raise LogQueryLimitError(self.limit, MIN_LIMIT, MAX_LIMIT)

        if self.since is not None and self.since.utcoffset() is None:
            raise NaiveDatetimeError("since")
        if self.until is not None and self.until.utcoffset() is None:
            raise NaiveDatetimeError("until")

        if self.since is not None and self.until is not None and self.since >= self.until:
            raise DatesInputError()
