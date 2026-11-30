"""Convierte un `InvestigationContext` en mensajes de chat.

Es la única parte del sistema que sabe redactar prompts. El adaptador es sin
estado: en cada turno reconstruye la conversación completa desde el contexto,
así que no hay memoria escondida entre llamadas.

El catálogo de acciones sale del dominio (`ActionKind`, `REQUIRED_PARAMETERS`):
si se agrega una acción, el prompt se actualiza solo.
"""

import json

from logs_analyst.application.dto.context import InvestigationContext
from logs_analyst.application.dto.tools import ToolExchange, ToolSpec
from logs_analyst.domain.value_objects.action_kind import ActionKind
from logs_analyst.domain.value_objects.confidence import ACTIONABLE_THRESHOLD
from logs_analyst.domain.value_objects.suggested_action import REQUIRED_PARAMETERS

Message = dict[str, str]

# Los modelos chicos siguen mejor un procedimiento explícito y un ejemplo
# completo que una lista de reglas abstractas: el prompt les dice CÓMO
# investigar y cómo se ve una respuesta terminada.
SYSTEM_TEMPLATE = """\
You are an SRE investigating a production error log. Find its root cause and,
when the evidence supports it, propose ONE remediation action.

Each turn, reply with ONE JSON object, nothing else:
- To use a tool: {{"action": "call_tool", "tool": "<name>", "arguments": {{...}}}}
- To conclude:   {{"action": "diagnose", "diagnosis": {{...}}}}

How to investigate (a few tool calls are enough):
1. search_logs for the service: how often does the error happen, since when?
2. list_deploys for the service: was a new version deployed shortly before the
   errors started? That is the most common root cause.
3. get_service_state: version, replicas, memory and flags right now.
Then diagnose. Do not repeat the same tool call.

Rules for the diagnosis:
- Every claim must be backed by evidence you saw in tool results.
- confidence is between 0 and 1. If confidence >= {threshold} and you have
  evidence, you SHOULD include suggested_action: the system cannot fix anything
  without it. Only omit it when you really do not know what would help.
- suggested_action.kind must be one of (with when to use it):
{actions}
- suggested_action.service is the affected service, and parameters must use the
  exact names listed above, with real values taken from tool results.

Example of a complete diagnosis (values are illustrative):
{{"action": "diagnose", "diagnosis": {{
  "root_cause": "memory leak introduced in v2.0.1: OOM errors started right after its deploy",
  "confidence": 0.85,
  "evidence": [
    {{"source": "list_deploys", "finding": "v2.0.1 deployed 15 minutes ago, previous v2.0.0"}},
    {{"source": "search_logs", "finding": "OOMKilled errors only since that deploy"}}
  ],
  "suggested_action": {{"kind": "rollback_deploy", "service": "billing-api",
    "rationale": "errors began with v2.0.1", "parameters": {{"target_version": "v2.0.0"}}}}
}}}}

Available tools:
{tools}
"""

# Cuándo conviene cada acción: guía para el modelo, no una regla del dominio.
ACTION_HINTS = {
    ActionKind.RESTART_SERVICE: "process stuck or memory grew slowly with no recent deploy",
    ActionKind.CLEAR_CACHE: "stale or oversized cache",
    ActionKind.SCALE_SERVICE: "too few replicas for the load (pool exhausted, timeouts)",
    ActionKind.TOGGLE_FEATURE_FLAG: "errors tied to a recently enabled feature flag",
    ActionKind.ROLLBACK_DEPLOY: "errors started right after a deploy; target the previous version",
}


def build_messages(context: InvestigationContext) -> list[Message]:
    messages: list[Message] = [
        {"role": "system", "content": _system_prompt(context.tools)},
        {"role": "user", "content": _log_message(context)},
    ]
    for exchange in context.history:
        messages.extend(_exchange_messages(exchange))
    messages.append({"role": "user", "content": _status_message(context)})
    return messages


def _system_prompt(tools: tuple[ToolSpec, ...]) -> str:
    return SYSTEM_TEMPLATE.format(
        threshold=ACTIONABLE_THRESHOLD,
        actions="\n".join(_describe_action(kind) for kind in ActionKind),
        tools="\n".join(_describe_tool(tool) for tool in tools) or "(none)",
    )


def _describe_action(kind: ActionKind) -> str:
    required = sorted(REQUIRED_PARAMETERS.get(kind, frozenset()))
    suffix = f" (parameters: {', '.join(required)})" if required else ""
    hint = ACTION_HINTS.get(kind)
    return f"  - {kind}{suffix}: {hint}" if hint else f"  - {kind}{suffix}"


def _describe_tool(tool: ToolSpec) -> str:
    schema = json.dumps(dict(tool.input_schema), ensure_ascii=False)
    return f"- {tool.name}: {tool.description}\n  input schema: {schema}"


def _log_message(context: InvestigationContext) -> str:
    log = context.log
    return (
        "Investigate this error log:\n"
        f"id: {log.id}\n"
        f"timestamp: {log.ts.isoformat()}\n"
        f"service: {log.service}\n"
        f"message: {log.message}"
    )


def _exchange_messages(exchange: ToolExchange) -> list[Message]:
    # Lo que "dijo" el modelo se reescribe en el mismo formato JSON que se le
    # pide, así ve su propio historial de forma consistente.
    call = {
        "action": "call_tool",
        "tool": exchange.call.name,
        "arguments": dict(exchange.call.arguments),
    }
    label = "Tool error" if exchange.result.is_error else "Tool result"
    return [
        {"role": "assistant", "content": json.dumps(call, ensure_ascii=False)},
        {
            "role": "user",
            "content": f"{label} ({exchange.call.name}):\n{exchange.result.content}",
        },
    ]


def _status_message(context: InvestigationContext) -> str:
    parts: list[str] = []
    if context.feedback:
        parts.append(context.feedback)
    if context.remaining_steps == 0:
        parts.append("You have no tool calls left. You must diagnose now.")
    else:
        parts.append(f"Tool calls left: {context.remaining_steps}. Decide your next step.")
    return "\n".join(parts)
