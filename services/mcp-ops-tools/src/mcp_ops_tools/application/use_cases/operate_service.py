"""Caso de uso: las acciones operativas del catálogo.

Todas siguen el mismo camino:
    leer estado -> aplicar la regla del dominio -> guardar -> auditar
Las reglas (rangos, versiones válidas) son del dominio; aquí solo se orquesta.
"""

from collections.abc import Callable, Mapping

from mcp_ops_tools.application.ports.outbound.audit_log import AuditEntry, AuditLog
from mcp_ops_tools.application.ports.outbound.clock import Clock
from mcp_ops_tools.application.ports.outbound.deploy_repository import DeployRepository
from mcp_ops_tools.application.ports.outbound.service_repository import (
    ServiceRepository,
)
from mcp_ops_tools.domain.entities.action_outcome import ActionOutcome
from mcp_ops_tools.domain.entities.deploy import Deploy
from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.value_objects.ops_action import OpsAction

HISTORY_FOR_ROLLBACK = 50


class OperateService:
    def __init__(
        self,
        services: ServiceRepository,
        deploys: DeployRepository,
        audit: AuditLog,
        clock: Clock,
    ) -> None:
        self._services = services
        self._deploys = deploys
        self._audit = audit
        self._clock = clock

    async def restart(self, service: str, reason: str) -> ActionOutcome:
        return await self._apply(
            OpsAction.RESTART_SERVICE, service, reason, {}, lambda s: s.restarted()
        )

    async def clear_cache(self, service: str, reason: str) -> ActionOutcome:
        return await self._apply(
            OpsAction.CLEAR_CACHE, service, reason, {}, lambda s: s.cache_cleared()
        )

    async def scale(self, service: str, replicas: int, reason: str) -> ActionOutcome:
        return await self._apply(
            OpsAction.SCALE_SERVICE,
            service,
            reason,
            {"replicas": replicas},
            lambda s: s.scaled_to(replicas),
        )

    async def toggle_flag(
        self, service: str, flag: str, enabled: bool, reason: str
    ) -> ActionOutcome:
        return await self._apply(
            OpsAction.TOGGLE_FEATURE_FLAG,
            service,
            reason,
            {"flag": flag, "enabled": enabled},
            lambda s: s.with_flag(flag, enabled),
        )

    async def rollback(self, service: str, target_version: str, reason: str) -> ActionOutcome:
        history = await self._deploys.list_for(service, HISTORY_FOR_ROLLBACK)
        versions = [deploy.version for deploy in history]
        outcome = await self._apply(
            OpsAction.ROLLBACK_DEPLOY,
            service,
            reason,
            {"target_version": target_version},
            lambda s: s.rolled_back_to(target_version, versions),
        )
        if outcome.changed:
            await self._deploys.record(Deploy(service, target_version, self._clock.now()))
        return outcome

    async def _apply(
        self,
        action: OpsAction,
        service: str,
        reason: str,
        details: Mapping[str, object],
        transition: Callable[[ServiceState], ServiceState],
    ) -> ActionOutcome:
        before = await self._services.get_state(service)
        # Si la regla del dominio falla, no se guarda ni se audita nada.
        after = transition(before)
        if after != before:
            await self._services.save(after)
        await self._audit.record(
            AuditEntry(
                at=self._clock.now(),
                action=action,
                service=service,
                details={**details, "changed": after != before},
                reason=reason,
            )
        )
        return ActionOutcome(action=action, before=before, after=after)
