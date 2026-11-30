"""El watcher: adaptador de entrada que hace al sistema autónomo.

Es el equivalente al executor A2A de los agentes, pero su "request" es una
fila ERROR en SQLite. En cada vuelta:

1. Devuelve a la cola los logs cuyo lease venció (un commander que murió a
   mitad no deja logs colgados en `processing`).
2. Reclama un ERROR (atómico).
3. Si pertenece a un incidente ya abierto (misma huella), lo marca `ignored`
   y enlazado a ese incidente: 50 OOM iguales son UN incidente.
4. Si no, lanza `HandleIncident` en segundo plano, limitado por un semáforo
   (nunca más de N incidentes a la vez: el LLM local es el cuello de botella).
5. Al terminar, escribe el estado final del log.

Al apagar (Ctrl+C), cancela lo que estaba en curso y devuelve esos logs a
`unprocessed` para que se reprocesen al volver.
"""

import asyncio
import logging
from dataclasses import dataclass

from agent_common.observability import log_context
from commander.application.handle_incident import HandleIncident
from commander.application.ports import IncidentStore, LogQueue, QueueStatus
from commander.domain.value_objects.error_log import ErrorLog
from commander.domain.value_objects.fingerprint import Fingerprint
from commander.domain.value_objects.incident_status import IncidentStatus

logger = logging.getLogger(__name__)

QUEUE_STATUS = {
    IncidentStatus.RESOLVED: QueueStatus.RESOLVED,
    IncidentStatus.ESCALATED: QueueStatus.ESCALATED,
    IncidentStatus.FAILED: QueueStatus.FAILED,
}


@dataclass(frozen=True)
class WatcherSettings:
    poll_interval_s: float = 2.0
    # 1 por defecto: con un LLM local, dos investigaciones a la vez se
    # pelean por el mismo Ollama y ambas se vuelven lentas.
    max_concurrent_incidents: int = 1
    lease_s: float = 900.0  # más que el peor caso de un incidente completo
    max_attempts: int = 3


class Watcher:
    def __init__(
        self,
        queue: LogQueue,
        store: IncidentStore,
        handle_incident: HandleIncident,
        settings: WatcherSettings = WatcherSettings(),
    ) -> None:
        self._queue = queue
        self._store = store
        self._handle = handle_incident
        self._settings = settings
        self._slots = asyncio.Semaphore(settings.max_concurrent_incidents)
        # Servicios con un incidente en marcha en ESTE proceso: evita abrir dos
        # incidentes del mismo servicio antes de que el primero llegue a guardarse.
        self._in_flight: set[str] = set()
        # Duplicados descartados desde el último resumen (uno por línea sería ruido).
        self._ignored: dict[str, int] = {}

    async def run(self) -> None:
        logger.info("watcher.started", extra={"settings": self._settings.__dict__})
        await self._recover()
        async with asyncio.TaskGroup() as group:
            while True:
                released = await self._queue.release_expired(
                    self._settings.lease_s, self._settings.max_attempts
                )
                if released:
                    logger.warning("watcher.leases_expired", extra={"count": released})

                # Reclamar y descartar duplicados no necesita slot: así la cola
                # se mantiene al día aunque haya un incidente largo en curso.
                log = await self._queue.claim()
                if log is None:
                    self._report_ignored()
                    await asyncio.sleep(self._settings.poll_interval_s)
                    continue
                if await self._ignored_as_duplicate(log):
                    continue
                # Solo un incidente NUEVO espera un slot libre.
                await self._slots.acquire()
                self._in_flight.add(log.service)
                group.create_task(self._process(log))

    async def _ignored_as_duplicate(self, log: ErrorLog) -> bool:
        incident_id = await self._store.find_related(log.service, log.ts)
        if incident_id is None and log.service not in self._in_flight:
            return False
        linked = incident_id or "in-flight"
        fingerprint = Fingerprint.of(log.service, log.message)
        await self._queue.complete(log.id, QueueStatus.IGNORED, linked, fingerprint)
        logger.debug(
            "watcher.duplicate_ignored",
            extra={
                "log_id": log.id,
                "linked_incident": linked,
                "fingerprint": fingerprint.value,
            },
        )
        self._ignored[linked] = self._ignored.get(linked, 0) + 1
        return True

    def _report_ignored(self) -> None:
        for incident_id, count in self._ignored.items():
            logger.info(
                "watcher.duplicates_ignored",
                extra={"linked_incident": incident_id, "count": count},
            )
        self._ignored.clear()

    async def _recover(self) -> None:
        """Al arrancar, limpia lo que dejó un commander anterior que murió a mitad.

        - Incidentes sin cerrar: nadie los va a terminar, y bloquearían a su
          servicio para siempre (todo ERROR nuevo parecería parte de ellos).
        - Logs en `processing`: vuelven a la cola sin esperar el lease.
        Asume un único commander por base, que es como corre este sistema.
        """
        abandoned = await self._store.close_abandoned(
            "commander restarted while the incident was in progress"
        )
        released = await self._queue.release_expired(0, self._settings.max_attempts)
        if abandoned or released:
            logger.warning(
                "watcher.recovered",
                extra={"abandoned_incidents": abandoned, "released_logs": released},
            )

    async def _process(self, log: ErrorLog) -> None:
        try:
            with log_context.bind(log_id=log.id, log_service=log.service):
                # "message" es un atributo reservado de LogRecord: por eso log_message.
                logger.info("watcher.claimed", extra={"log_message": log.message[:200]})
                incident = await self._handle.execute(log)
                await self._queue.complete(
                    log.id,
                    QUEUE_STATUS[incident.status],
                    incident.id,
                    incident.fingerprint,
                )
        except asyncio.CancelledError:
            await asyncio.shield(self._queue.release(log.id))
            raise
        except Exception:
            # Un bug no debe tirar el watcher entero: el log vuelve a la cola
            # y el lease/attempts evita reintentarlo para siempre.
            logger.exception("watcher.incident_crashed", extra={"log_id": log.id})
            await self._queue.release(log.id)
        finally:
            self._in_flight.discard(log.service)
            self._slots.release()
