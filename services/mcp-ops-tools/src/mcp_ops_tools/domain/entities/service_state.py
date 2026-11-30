from collections.abc import Iterable
from dataclasses import dataclass, replace

from mcp_ops_tools.domain.errors.exceptions import (
    InvalidActionError,
    InvalidServiceStateError,
)

# Memoria con la que arranca un proceso recién iniciado.
BASELINE_MEMORY_MB = 256
MIN_REPLICAS = 1
MAX_REPLICAS = 10


@dataclass(frozen=True)
class ServiceState:
    """Foto del estado de un servicio en un momento dado.

    Es una entidad: su identidad es `name`. Las invariantes valen
    para cualquier origen de datos, por eso viven aquí.
    """

    name: str
    version: str
    replicas: int
    memory_mb: int
    flags: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.replicas < 0:
            raise InvalidServiceStateError("replicas", self.replicas)
        if self.memory_mb < 0:
            raise InvalidServiceStateError("memory_mb", self.memory_mb)

    # --- transiciones: cada acción devuelve un estado NUEVO (es inmutable) ---

    def restarted(self) -> "ServiceState":
        """Reiniciar libera la memoria acumulada."""
        return replace(self, memory_mb=BASELINE_MEMORY_MB)

    def cache_cleared(self) -> "ServiceState":
        """Vaciar la caché libera parte de la memoria, sin bajar del mínimo."""
        return replace(self, memory_mb=max(BASELINE_MEMORY_MB, self.memory_mb // 2))

    def scaled_to(self, replicas: int) -> "ServiceState":
        if not MIN_REPLICAS <= replicas <= MAX_REPLICAS:
            raise InvalidActionError(
                f"replicas must be between {MIN_REPLICAS} and {MAX_REPLICAS}, got {replicas}"
            )
        return replace(self, replicas=replicas)

    def with_flag(self, flag: str, enabled: bool) -> "ServiceState":
        if not flag.strip():
            raise InvalidActionError("flag name cannot be empty")
        flags = self.flags | {flag} if enabled else self.flags - {flag}
        return replace(self, flags=frozenset(flags))

    def rolled_back_to(self, version: str, deployed_versions: Iterable[str]) -> "ServiceState":
        """Solo se vuelve a una versión que realmente se desplegó antes.

        Si ya corre esa versión no hace nada: así un reintento es inofensivo.
        """
        if version == self.version:
            return self
        if version not in set(deployed_versions):
            raise InvalidActionError(f"{version} was never deployed on {self.name}")
        return replace(self, version=version, memory_mb=BASELINE_MEMORY_MB)
