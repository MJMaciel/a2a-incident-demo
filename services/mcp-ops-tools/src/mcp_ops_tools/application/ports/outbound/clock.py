from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime:
        """Fecha y hora actual, siempre con zona horaria."""
        ...
