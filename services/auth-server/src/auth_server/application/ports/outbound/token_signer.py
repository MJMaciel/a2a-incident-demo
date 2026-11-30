from collections.abc import Mapping
from typing import Protocol


class TokenSigner(Protocol):
    """Firma un conjunto de claims y devuelve el JWT."""

    def sign(self, claims: Mapping[str, object]) -> str: ...
