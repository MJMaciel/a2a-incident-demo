"""AgentDirectory: descubrir agentes por su Agent Card, sin registry central.

- Se configura una lista de URLs base (una por agente).
- Resolución lazy: no hay tarea de fondo; cada consulta mira la cache y, si
  la card venció, la vuelve a bajar de /.well-known/agent-card.json.
- TTL largo para cards buenas y corto para fallos: no se martilla a un agente
  caído, pero se lo redescubre pronto cuando vuelve.
- stale-if-error: si el refresco falla y había una card vieja, se usa esa.

Así el commander puede arrancar antes que los agentes: los encuentra cuando
aparecen, sin reiniciar.
"""

import logging
import time
from dataclasses import dataclass

import httpx
from a2a.client import A2ACardResolver
from a2a.types.a2a_pb2 import AgentCard

logger = logging.getLogger(__name__)


@dataclass
class _Entry:
    card: AgentCard | None
    fetched_at: float
    ok: bool


class AgentDirectory:
    def __init__(
        self,
        http: httpx.AsyncClient,
        base_urls: list[str],
        ttl_s: float = 60.0,
        failure_ttl_s: float = 5.0,
    ) -> None:
        self._http = http
        self._base_urls = base_urls
        self._ttl = ttl_s
        self._failure_ttl = failure_ttl_s
        self._cache: dict[str, _Entry] = {}

    async def find_by_skill(self, skill_id: str) -> AgentCard | None:
        for url in self._base_urls:
            card = await self._card(url)
            if card is not None and any(skill.id == skill_id for skill in card.skills):
                return card
        logger.warning("directory.skill_not_found", extra={"skill": skill_id})
        return None

    async def _card(self, url: str) -> AgentCard | None:
        entry = self._cache.get(url)
        if entry is not None and time.monotonic() - entry.fetched_at < (
            self._ttl if entry.ok else self._failure_ttl
        ):
            return entry.card
        try:
            card = await A2ACardResolver(self._http, url).get_agent_card()
        except Exception as error:  # AgentCardResolutionError, red, JSON inválido
            stale = entry.card if entry else None
            logger.warning(
                "directory.card_unavailable",
                extra={
                    "url": url,
                    "error": str(error),
                    "serving_stale": stale is not None,
                },
            )
            self._cache[url] = _Entry(stale, time.monotonic(), ok=False)
            return stale
        if entry is None or not entry.ok:
            logger.info(
                "directory.agent_discovered",
                extra={
                    "agent": card.name,
                    "url": url,
                    "skills": [s.id for s in card.skills],
                },
            )
        self._cache[url] = _Entry(card, time.monotonic(), ok=True)
        return card
