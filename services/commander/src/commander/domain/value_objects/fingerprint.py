"""La huella de un error: qué cuenta como "el mismo problema".

Cincuenta líneas como estas son UN incidente, no cincuenta:
    "timeout after 3012ms calling db-7 (req 9f2c1a7e)"
    "timeout after 2987ms calling db-3 (req 0b44de12)"

Se normaliza el mensaje (fuera ids, hashes, números) y se combina con el
servicio. Es una regla del negocio, no un detalle técnico: decide cuándo se
abre un incidente nuevo y cuándo un log es un duplicado.
"""

import hashlib
import re
from dataclasses import dataclass

# El orden importa: primero lo más específico, para que un UUID no termine
# convertido en una tira de <n>.
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
        "<uuid>",
    ),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<ip>"),
    (re.compile(r"\b(?=[0-9a-f]*\d)[0-9a-f]{8,}\b"), "<hex>"),
    (re.compile(r"\d+"), "<n>"),
)
_SPACES = re.compile(r"\s+")


def normalize_message(message: str) -> str:
    text = message.lower()
    for pattern, placeholder in _PATTERNS:
        text = pattern.sub(placeholder, text)
    return _SPACES.sub(" ", text).strip()


@dataclass(frozen=True)
class Fingerprint:
    value: str

    @classmethod
    def of(cls, service: str, message: str) -> "Fingerprint":
        canonical = f"{service.strip().lower()}\n{normalize_message(message)}"
        return cls(hashlib.sha256(canonical.encode()).hexdigest()[:16])
