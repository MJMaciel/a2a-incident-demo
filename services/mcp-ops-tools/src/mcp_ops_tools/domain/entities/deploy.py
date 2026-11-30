from dataclasses import dataclass
from datetime import datetime

from mcp_ops_tools.domain.errors.exceptions import NaiveDatetimeError


@dataclass(frozen=True)
class Deploy:
    """Una versión que se desplegó en un servicio, y cuándo."""

    service: str
    version: str
    deployed_at: datetime

    def __post_init__(self) -> None:
        if self.deployed_at.utcoffset() is None:
            raise NaiveDatetimeError("deployed_at")
