import time


class SystemClock:
    """Implementa Clock con la hora real del sistema."""

    def now(self) -> int:
        return int(time.time())
