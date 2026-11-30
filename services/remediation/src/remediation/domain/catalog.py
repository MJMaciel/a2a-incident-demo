"""El catálogo cerrado de acciones y el riesgo de cada una.

Es la fuente de verdad de remediation: el analista puede proponer cualquier
cosa, pero solo se ejecuta lo que está aquí.
"""

from collections.abc import Mapping
from enum import IntEnum, StrEnum
from types import MappingProxyType


class ActionKind(StrEnum):
    RESTART_SERVICE = "restart_service"
    CLEAR_CACHE = "clear_cache"
    SCALE_SERVICE = "scale_service"
    TOGGLE_FEATURE_FLAG = "toggle_feature_flag"
    ROLLBACK_DEPLOY = "rollback_deploy"


class Risk(IntEnum):
    """IntEnum para poder comparar: LOW < MEDIUM < HIGH."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3

    @classmethod
    def parse(cls, value: str) -> "Risk":
        try:
            return cls[value.strip().upper()]
        except KeyError:
            raise ValueError(f"unknown risk '{value}', use low, medium or high") from None


RISK: Mapping[ActionKind, Risk] = MappingProxyType(
    {
        ActionKind.RESTART_SERVICE: Risk.LOW,
        ActionKind.CLEAR_CACHE: Risk.LOW,
        ActionKind.SCALE_SERVICE: Risk.MEDIUM,
        ActionKind.TOGGLE_FEATURE_FLAG: Risk.MEDIUM,
        ActionKind.ROLLBACK_DEPLOY: Risk.HIGH,
    }
)

REQUIRED_PARAMETERS: Mapping[ActionKind, frozenset[str]] = MappingProxyType(
    {
        ActionKind.SCALE_SERVICE: frozenset({"replicas"}),
        ActionKind.TOGGLE_FEATURE_FLAG: frozenset({"flag", "enabled"}),
        ActionKind.ROLLBACK_DEPLOY: frozenset({"target_version"}),
    }
)
