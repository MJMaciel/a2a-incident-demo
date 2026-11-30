# A2A + MCP + OAuth2: an incident-response demo

> **This is a learning project, not a solution.**
> It does not try to be a production incident-management tool, and the "ops
> world" it acts on is a simulator. The goal is to **demonstrate how a few
> protocols and patterns work and fit together**:
>
> - how an **authentication server** issues and validates tokens (OAuth2 client credentials + JWT/JWKS),
> - how an **MCP server** exposes tools and how agents **consume** them,
> - how agents talk to each other over **A2A** (Agent-to-Agent protocol), including discovery via Agent Cards.
>
> Expect simplifications everywhere (single machine, SQLite, a toy risk policy, a local LLM).
> Do not deploy any of this as-is.

## What it does

A simulated service (`payments-api`) starts leaking memory after a bad deploy and
writes `ERROR` logs. A small team of agents reacts:

```
ops-simulator --writes ERRORs--> ops.db <--claim-- commander (watcher)
                                   ^                  |  A2A + bearer token
                        MCP tools  |                  v
                  mcp-ops-tools <-------- logs-analyst   (diagnosis, local LLM via Ollama)
                        ^                             |
                        +---- MCP action ---- remediation  (risk policy, executes the fix)
```

| Component | Port | Role |
|---|---|---|
| `auth-server` | 9000 | OAuth2 client-credentials token endpoint; publishes the JWKS |
| `ops-simulator` | n/a | The "world": writes logs to `ops.db` depending on service state |
| `mcp-ops-tools` | 8001 | MCP server: read logs/state/deploys, and run actions (restart, scale, rollback...) |
| `logs-analyst` | 8101 | A2A agent: investigates an ERROR with Ollama + the read-only MCP tools |
| `remediation` | 8102 | A2A agent: checks the proposed action against a risk policy, then executes it through MCP |
| `commander` | n/a | Watcher/orchestrator: claims ERRORs and drives the incident workflow over A2A |

The incident goes through a deterministic workflow:

```
diagnosing -> remediating -> verifying -> resolved | escalated | failed
```

Verification is deliberately stricter than "no more errors": after the action, the
commander requires **zero new ERROR logs and at least one healthy log** from the
service. A silent service is not a recovered service.

### Concepts to look for in the code

- **Auth**: `services/auth-server` (token issuing, JWKS) and `packages/agent-common/.../auth` (bearer middleware and token verification used by the A2A agents). Agents reject requests without a valid token (`401`).
- **MCP**: `services/mcp-ops-tools` (server, tools with read-only/destructive annotations) and the MCP client adapters inside `logs-analyst` and `remediation`. The MCP server is protected too: it validates the JWT (audience `ops-tools`) and each tool requires a scope, `ops:read` for the read tools and `ops:write` for the actions. A token without the scope does not even see those tools in `tools/list`.
- **A2A**: Agent Cards (`/.well-known/agent-card.json`), skill-based discovery in the commander, task states and progress updates.
- **Hexagonal layout**: each service separates `domain`, `application` (use cases and ports) and `infrastructure` (adapters).
- **Swappable LLM**: the model sits behind the `ReasoningModel` port in `logs-analyst`. Ollama is the only adapter, and `reasoning_factory.py` picks it from `LLM_PROVIDER`. To use another provider (e.g. Bedrock), write an adapter that fulfils the port and register it in the factory; the use case and `main.py` do not change.

### Who can do what

| Client (`client_id`) | Token audience | Scope | Used for |
|---|---|---|---|
| `commander-agent` | `logs-analyst`, `remediation` | `logs:analyze`, `remediation:execute` | Calling the A2A agents |
| `logs-analyst-agent` | `ops-tools` | `ops:read` | Reading logs, state and deploys through MCP |
| `remediation-agent` | `ops-tools` | `ops:write` | Executing actions through MCP |

## Repository layout

```
incident_copilot/        main project (uv workspace)
  packages/agent-common/ shared auth + observability code
  services/              auth-server, mcp-ops-tools, logs-analyst, remediation, commander
simple/                  an earlier, minimal buyer/seller A2A experiment
```

## Prerequisites

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- [Ollama](https://ollama.com/) running locally with a model pulled (7-8B models take roughly 10 s to 1 min per diagnosis)
- Windows PowerShell commands are shown below; on macOS/Linux use `export VAR=value` instead of `$env:VAR = "value"`

## Run it, step by step

Everything runs from the `incident_copilot/` folder (that is where `ops.db`, the
database shared by the simulator, the MCP server and the commander, lives).
You will need **six terminals**.

### 1. Prepare

```powershell
cd incident_copilot
ollama pull llama3.1
uv sync --all-packages
```

Optional: run the tests of each package (no network or Ollama needed):

```powershell
uv run --package agent-common pytest packages/agent-common/tests
uv run --package mcp-ops-tools pytest services/mcp-ops-tools/tests
uv run --package auth-server pytest services/auth-server/tests
uv run --package logs-analyst pytest services/logs-analyst/tests
uv run --package remediation pytest services/remediation/tests
uv run --package commander pytest services/commander/tests
```

### 2. Create the credentials of the three clients (once)

First create your local clients file from the example. It is git-ignored and must never be committed:

```powershell
Copy-Item services/auth-server/clients.example.json services/auth-server/clients.json
```

Then run the generator **once per client**. With `--update` it writes the hash into
`clients.json` for you and prints only the client secret, so there is no hash to copy by mistake:

```powershell
uv run --package auth-server auth-hash-secret --update services/auth-server/clients.json --client-id commander-agent
uv run --package auth-server auth-hash-secret --update services/auth-server/clients.json --client-id logs-analyst-agent
uv run --package auth-server auth-hash-secret --update services/auth-server/clients.json --client-id remediation-agent
```

Each run prints a **client secret**. Keep it somewhere safe, you need it in step 3 as
`COMMANDER_CLIENT_SECRET` (terminal 6), `LOGS_ANALYST_CLIENT_SECRET` (terminal 4) or
`REMEDIATION_CLIENT_SECRET` (terminal 5). Do not confuse it with the `secret_sha256` stored in
`clients.json`: the services must receive the secret, never the hash (otherwise the auth-server
answers `invalid_client`).

Running the generator again for a client replaces its hash and invalidates its old secret.
**Restart the auth-server** after changing `clients.json`: it reads the file only at startup.

### 3. Start the processes (one terminal each)

**Terminal 1: auth-server**
```powershell
$env:AUTH_CLIENTS_FILE = "services/auth-server/clients.json"; uv run --package auth-server auth-server
```

**Terminal 2: the simulated world** (resets the DB to the scenario and starts writing logs)
```powershell
uv run --package mcp-ops-tools ops-simulator run --scenario memory_leak_after_v2
```

**Terminal 3: MCP server**
```powershell
uv run --package mcp-ops-tools mcp-ops-tools
```

**Terminal 4: logs-analyst**
```powershell
$env:LOGS_ANALYST_CLIENT_SECRET = "<the secret of logs-analyst-agent>"; uv run --package logs-analyst logs-analyst
```

**Terminal 5: remediation** (`high` lets the rollback run without a human; see the variations below)
```powershell
$env:REMEDIATION_CLIENT_SECRET = "<the secret of remediation-agent>"; $env:REMEDIATION_MAX_AUTO_RISK = "high"; uv run --package remediation remediation
```

**Terminal 6: commander**
```powershell
$env:COMMANDER_CLIENT_SECRET = "<the client secret from step 2>"; uv run --package commander commander
```

### 4. What you should see

1. **Simulator**: `payments-api: ERRORS` on every tick (v2.3.1 has a memory leak).
2. **Commander**: `watcher.claimed` -> `incident.opened` -> several `watcher.duplicate_ignored` (later OOM errors belong to the same incident) -> `peer.progress` with what the analyst is doing.
3. **logs-analyst**: `task.received` -> `llm.call` / `tool.call` / `investigation.step` -> `investigation.concluded` -> `task.completed`, all with the same `incident_id` as the commander.
4. **remediation**: `remediation.decision` (verdict `execute`) -> `remediation.executed` (`version v2.3.1 -> v2.3.0`).
5. **Simulator**: switches to `payments-api: healthy`.
6. **Commander**, about 20 s later: `incident.closed` with `status: resolved` and the steps `diagnosing -> remediating -> verifying -> resolved`.

To follow one incident across services, copy its `incident_id` and search for it in
the commander, logs-analyst and remediation terminals.

List incidents with their timeline, the queue state and what remediation executed
(the MCP server's audit trail):

```powershell
uv run --package commander incidents
```

Check A2A and auth by hand:

```powershell
Invoke-RestMethod http://127.0.0.1:8101/.well-known/agent-card.json
Invoke-WebRequest -Method Post http://127.0.0.1:8101/ -Body '{}' -ContentType application/json
```

The Agent Card is public; the POST without a token returns **401**.

### 5. Variations to try

| Experiment | How | Expected result |
|---|---|---|
| Default policy | start remediation without `REMEDIATION_MAX_AUTO_RISK` (defaults to `medium`) | rollback is high risk -> `denied` -> incident **escalated**, errors continue |
| Another scenario | `ops-simulator run --scenario db_pool_exhausted` | the analyst should propose `scale_service` (medium risk) -> **resolved** |
| Agent down | stop logs-analyst while the commander runs | incident **failed** (`no reachable agent offers the skill`); when it is back, discovery finds it again by itself |
| Commander dies mid-incident | Ctrl+C the commander during an incident | the log returns to `unprocessed` and is reprocessed on restart |
| Bad token | wrong `COMMANDER_CLIENT_SECRET` | `cannot authenticate to logs-analyst` -> incident **failed** |

### 6. Troubleshooting

- **Analyst is slow or times out**: raise `OLLAMA_TIMEOUT_SECONDS` (logs-analyst) or use a smaller/faster model via `OLLAMA_MODEL`.
- **Repeated `llm.invalid_shape` or `inconclusive` diagnoses**: the model is not following the JSON format well. Try `OLLAMA_MODEL=qwen2.5:7b`. An inconclusive diagnosis ends **escalated**; that is correct behavior, not a bug.
- **`table 'logs' not found`** in the commander: run the simulator or the MCP server first (they create the schema).
- **`token request for 'ops-tools' failed: {"error":"invalid_client"}`**: the secret does not match the hash in `clients.json`. Check that you passed the client secret (not the `secret_sha256`), that the `client_id` is right, and that you restarted the auth-server after regenerating the secret.
- **More detail**: set `$env:LOG_LEVEL = "DEBUG"` in any service.

## Configuration reference

| Variable | Service | Default |
|---|---|---|
| `AUTH_ISSUER` | all | `http://127.0.0.1:9000` |
| `AUTH_CLIENTS_FILE` | auth-server | `clients.json` |
| `OPS_DB_PATH` | mcp-ops-tools, commander | `ops.db` |
| `OPS_MCP_URL` | logs-analyst, remediation | `http://127.0.0.1:8001/mcp` |
| `LLM_PROVIDER` | logs-analyst | `ollama` (the only one implemented) |
| `OLLAMA_URL` / `OLLAMA_MODEL` | logs-analyst | `http://127.0.0.1:11434` / `llama3.1` |
| `REMEDIATION_MAX_AUTO_RISK` | remediation | `medium` |
| `COMMANDER_CLIENT_ID` / `COMMANDER_CLIENT_SECRET` | commander | `commander-agent` / required |
| `LOGS_ANALYST_CLIENT_ID` / `LOGS_ANALYST_CLIENT_SECRET` | logs-analyst | `logs-analyst-agent` / required |
| `REMEDIATION_CLIENT_ID` / `REMEDIATION_CLIENT_SECRET` | remediation | `remediation-agent` / required |
| `AUTH_TIMEOUT_SECONDS` | logs-analyst, remediation | `30` |
| `COMMANDER_VERIFY_WAIT_S` | commander | `20` |
| `LOG_LEVEL` | all | `INFO` |

## License

Released under the [MIT License](LICENSE).
