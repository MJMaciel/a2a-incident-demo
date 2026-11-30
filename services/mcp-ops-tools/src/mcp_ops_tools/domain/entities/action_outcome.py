from dataclasses import dataclass

from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.value_objects.ops_action import OpsAction


@dataclass(frozen=True)
class ActionOutcome:
    """Qué hizo una acción: el estado antes y después.

    `changed` en falso significa que la acción era idempotente y ya estaba
    aplicada (por ejemplo, escalar a las réplicas que ya tenía). Un agente
    que reintenta no rompe nada.
    """

    action: OpsAction
    before: ServiceState
    after: ServiceState

    @property
    def changed(self) -> bool:
        return self.before != self.after
