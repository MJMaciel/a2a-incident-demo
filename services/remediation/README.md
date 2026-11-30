# remediation

A2A agent that receives an action proposed by the analyst, checks it against a **risk policy**, and executes it through the MCP server. It uses no LLM: the decision is deterministic.

- **Port:** 8102
- **A2A skill:** `remediation:execute` (audience `remediation`). The Agent Card is public; everything else needs a token.
- **MCP access:** authenticates as `remediation-agent` (audience `ops-tools`, scope `ops:write`).
- **Closed catalog:** only these actions can run, each with a fixed risk level:

| Action | Risk |
|---|---|
| `restart_service`, `clear_cache` | low |
| `scale_service`, `toggle_feature_flag` | medium |
| `rollback_deploy` | high |

An action above `REMEDIATION_MAX_AUTO_RISK` is **denied**, and the incident is escalated to a human. The default is `medium`, so a rollback needs `high`.

## Run

```powershell
$env:REMEDIATION_CLIENT_SECRET = "<secret of remediation-agent>"; $env:REMEDIATION_MAX_AUTO_RISK = "high"; uv run --package remediation remediation
```

## Configuration

| Variable | Default |
|---|---|
| `REMEDIATION_CLIENT_ID` / `REMEDIATION_CLIENT_SECRET` | `remediation-agent` / required |
| `REMEDIATION_HOST` / `REMEDIATION_PORT` | `127.0.0.1` / `8102` |
| `REMEDIATION_PUBLIC_URL` | `http://<host>:<port>/` |
| `REMEDIATION_MAX_AUTO_RISK` | `medium` |
| `AUTH_ISSUER` / `AUTH_TIMEOUT_SECONDS` | `http://127.0.0.1:9000` / `30` |
| `OPS_MCP_URL` | `http://127.0.0.1:8001/mcp` |

## Tests

```powershell
uv run --package remediation pytest services/remediation/tests
```
