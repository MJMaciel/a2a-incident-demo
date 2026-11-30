from dataclasses import dataclass
from datetime import datetime

from mcp_ops_tools.domain.errors.exceptions import NaiveDatetimeError
from mcp_ops_tools.domain.value_objects.log_level import LogLevel


@dataclass(frozen=True)
class LogEntry:
    id: int
    ts: datetime
    service: str
    level: LogLevel
    message: str

    def __post_init__(self) -> None:
        if self.ts.utcoffset() is None:
            raise NaiveDatetimeError("ts")
