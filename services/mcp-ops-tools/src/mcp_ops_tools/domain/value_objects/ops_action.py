from enum import StrEnum


class OpsAction(StrEnum):
    """Catálogo cerrado de acciones sobre el mundo simulado.

    No existe una tool genérica ("run_command", "run_sql"): solo estas, cada
    una con sus parámetros validados.
    """

    RESTART_SERVICE = "restart_service"
    CLEAR_CACHE = "clear_cache"
    SCALE_SERVICE = "scale_service"
    TOGGLE_FEATURE_FLAG = "toggle_feature_flag"
    ROLLBACK_DEPLOY = "rollback_deploy"
