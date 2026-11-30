"""Formas de las respuestas de las tools (lo que ve el LLM).

Son modelos Pydantic, no entidades del dominio: fastmcp los usa para generar
el JSON Schema de salida de cada tool y serializarlos. Así el dominio puede
cambiar por dentro sin romper el contrato con los agentes.
"""

from datetime import datetime

from pydantic import BaseModel

from mcp_ops_tools.domain.entities.action_outcome import ActionOutcome
from mcp_ops_tools.domain.entities.deploy import Deploy
from mcp_ops_tools.domain.entities.log_entry import LogEntry
from mcp_ops_tools.domain.entities.service_state import ServiceState
from mcp_ops_tools.domain.value_objects.log_level import LogLevel


class LogEntryOut(BaseModel):
    id: int
    ts: datetime
    service: str
    level: LogLevel
    message: str

    @classmethod
    def from_domain(cls, entry: LogEntry) -> "LogEntryOut":
        return cls(
            id=entry.id,
            ts=entry.ts,
            service=entry.service,
            level=entry.level,
            message=entry.message,
        )


class SearchLogsResponse(BaseModel):
    count: int
    entries: list[LogEntryOut]


class ServiceStateOut(BaseModel):
    name: str
    version: str
    replicas: int
    memory_mb: int
    flags: list[str]

    @classmethod
    def from_domain(cls, state: ServiceState) -> "ServiceStateOut":
        return cls(
            name=state.name,
            version=state.version,
            replicas=state.replicas,
            memory_mb=state.memory_mb,
            flags=sorted(state.flags),
        )


class DeployOut(BaseModel):
    version: str
    deployed_at: datetime

    @classmethod
    def from_domain(cls, deploy: Deploy) -> "DeployOut":
        return cls(version=deploy.version, deployed_at=deploy.deployed_at)


class ListDeploysResponse(BaseModel):
    service: str
    current_version: str
    deploys: list[DeployOut]


class LogContextResponse(BaseModel):
    log_id: int
    entries: list[LogEntryOut]


class ActionResultOut(BaseModel):
    action: str
    service: str
    changed: bool
    before: ServiceStateOut
    after: ServiceStateOut

    @classmethod
    def from_domain(cls, outcome: ActionOutcome) -> "ActionResultOut":
        return cls(
            action=outcome.action,
            service=outcome.after.name,
            changed=outcome.changed,
            before=ServiceStateOut.from_domain(outcome.before),
            after=ServiceStateOut.from_domain(outcome.after),
        )
