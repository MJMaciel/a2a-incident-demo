from enum import StrEnum


class ActionKind(StrEnum):
    """Catálogo cerrado de acciones que el analista puede sugerir.

    Coincide con las tools de acción del MCP server. El analista solo sugiere;
    decidir y ejecutar es trabajo del agente de remediación.
    """

    RESTART_SERVICE = "restart_service"
    CLEAR_CACHE = "clear_cache"
    SCALE_SERVICE = "scale_service"
    TOGGLE_FEATURE_FLAG = "toggle_feature_flag"
    ROLLBACK_DEPLOY = "rollback_deploy"
