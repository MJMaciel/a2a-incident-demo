from dataclasses import dataclass

from logs_analyst.domain.errors.exceptions import InvalidConfidenceError

# Por debajo de este valor el analista no puede sugerir una acción.
ACTIONABLE_THRESHOLD = 0.6


@dataclass(frozen=True, order=True)
class Confidence:
    """Qué tan seguro está el analista, entre 0 y 1.

    Envolver el float en un tipo propio hace imposible una confianza de 1.7
    o -0.2 en cualquier parte del sistema, y le da un lugar a la regla de
    "¿alcanza para actuar?".
    """

    value: float

    def __post_init__(self) -> None:
        if not 0.0 <= self.value <= 1.0:
            raise InvalidConfidenceError(self.value)

    @property
    def is_actionable(self) -> bool:
        return self.value >= ACTIONABLE_THRESHOLD
