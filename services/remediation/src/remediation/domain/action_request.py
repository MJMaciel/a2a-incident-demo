from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from remediation.domain.catalog import REQUIRED_PARAMETERS, RISK, ActionKind, Risk
from remediation.domain.errors import InvalidActionRequestError

_TRUE = frozenset({"true", "yes", "1", "on"})
_FALSE = frozenset({"false", "no", "0", "off"})


@dataclass(frozen=True)
class ActionRequest:
    """Una acción propuesta, ya validada contra el catálogo.

    Los parámetros llegan como texto (así viajan desde el analista); aquí se
    comprueba que estén y que tengan el tipo correcto, y se exponen tipados.
    """

    kind: ActionKind
    service: str
    rationale: str
    parameters: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "parameters", MappingProxyType(dict(self.parameters)))
        if not self.service.strip():
            raise InvalidActionRequestError("an action needs a target service")
        missing = REQUIRED_PARAMETERS.get(self.kind, frozenset()) - self.parameters.keys()
        if missing:
            raise InvalidActionRequestError(
                f"{self.kind} requires parameters: {', '.join(sorted(missing))}"
            )
        # Fuerza la validación de tipos al construir, no al ejecutar.
        if self.kind is ActionKind.SCALE_SERVICE:
            _ = self.replicas
        if self.kind is ActionKind.TOGGLE_FEATURE_FLAG:
            _ = self.enabled

    @classmethod
    def parse(
        cls, kind: str, service: str, rationale: str, parameters: Mapping[str, str]
    ) -> "ActionRequest":
        try:
            action = ActionKind(kind)
        except ValueError:
            allowed = ", ".join(ActionKind)
            raise InvalidActionRequestError(f"'{kind}' is not in the catalog ({allowed})") from None
        return cls(kind=action, service=service, rationale=rationale, parameters=parameters)

    @property
    def risk(self) -> Risk:
        return RISK[self.kind]

    @property
    def replicas(self) -> int:
        value = self.parameters.get("replicas", "")
        try:
            return int(float(value))  # "3" y "3.0" (los números de A2A llegan como double)
        except ValueError:
            raise InvalidActionRequestError(f"replicas must be a number, got '{value}'") from None

    @property
    def enabled(self) -> bool:
        value = self.parameters.get("enabled", "").strip().lower()
        if value in _TRUE:
            return True
        if value in _FALSE:
            return False
        raise InvalidActionRequestError(f"enabled must be true or false, got '{value}'")

    @property
    def flag(self) -> str:
        return self.parameters.get("flag", "")

    @property
    def target_version(self) -> str:
        return self.parameters.get("target_version", "")
