# commander

The **orchestrator**. It watches the shared database for ERROR logs, claims each one exactly once, and drives the incident through a fixed workflow by calling the other agents over A2A.

```
open -> diagnosing (logs-analyst) -> remediating (remediation) -> verifying -> resolved | escalated | failed
```

- **No server, no Agent Card:** the commander is a client of the other agents. It discovers them from `COMMANDER_AGENT_URLS`, matches each by skill, and caches the directory with a TTL.
- **Auth:** authenticates as `commander-agent` and asks the auth-server for one token per agent (audience + scope).
- **Verification:** after the action it waits `COMMANDER_VERIFY_WAIT_S` seconds and requires **zero new ERROR logs and at least one healthy log** from the service. A silent service is not a recovered service.
- **Resilience:** duplicate errors from the same incident are grouped, each call has a timeout, and a failure leaves the incident in `failed` with the reason. If the process dies mid-incident, the log returns to `unprocessed`.

## Run

```powershell
$env:COMMANDER_CLIENT_SECRET = "<secret of commander-agent>"; uv run --package commander commander
```

Inspect incidents, their timelines, and the audited actions:

```powershell
uv run --package commander incidents
```

## Configuration

| Variable | Default |
|---|---|
| `COMMANDER_CLIENT_ID` / `COMMANDER_CLIENT_SECRET` | `commander-agent` / required |
| `COMMANDER_AGENT_URLS` | `http://127.0.0.1:8101,http://127.0.0.1:8102` |
| `COMMANDER_DIAGNOSIS_TIMEOUT_S` | `900` |
| `COMMANDER_INCIDENT_COOLDOWN_S` | `120` |
| `COMMANDER_VERIFY_WAIT_S` | `20` |
| `COMMANDER_MAX_CONCURRENT` | `1` |
| `OPS_DB_PATH` | `ops.db` |
| `AUTH_ISSUER` | `http://127.0.0.1:9000` |

## Tests

```powershell
uv run --package commander pytest services/commander/tests
```
