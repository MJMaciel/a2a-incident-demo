from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from logs_analyst.domain.errors.exceptions import InvalidSuggestedActionError
from logs_analyst.domain.value_objects.action_kind import ActionKind

# Parámetros sin los cuales una acción no se puede ejecutar.
REQUIRED_PARAMETERS: Mapping[ActionKind, frozenset[str]] = MappingProxyType(
    {
        ActionKind.SCALE_SERVICE: frozenset({"replicas"}),
        ActionKind.TOGGLE_FEATURE_FLAG: frozenset({"flag", "enabled"}),
        ActionKind.ROLLBACK_DEPLOY: frozenset({"target_version"}),
    }
)


@dataclass(frozen=True)
class SuggestedAction:
    """Una acción del catálogo, lista para que remediación la evalúe."""

    kind: ActionKind
    service: str
    rationale: str
    parameters: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "parameters", MappingProxyType(dict(self.parameters)))
        if not self.service.strip():
            raise InvalidSuggestedActionError("a suggested action needs a target service")
        if not self.rationale.strip():
            raise InvalidSuggestedActionError("a suggested action must explain why")
        missing = REQUIRED_PARAMETERS.get(self.kind, frozenset()) - self.parameters.keys()
        if missing:
            names = ", ".join(sorted(missing))
            raise InvalidSuggestedActionError(f"{self.kind} requires parameters: {names}")
