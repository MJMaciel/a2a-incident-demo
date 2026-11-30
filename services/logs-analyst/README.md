# logs-analyst

A2A agent that investigates an ERROR log: it asks an LLM what to look at next, calls the **read-only** MCP tools, and returns a diagnosis with an optional proposed action.

- **Port:** 8101
- **A2A skill:** `logs:analyze` (the commander must present a token with this scope and audience `logs-analyst`). The Agent Card is public at `/.well-known/agent-card.json`; everything else answers `401` without a token.
- **MCP access:** authenticates as `logs-analyst-agent` (audience `ops-tools`, scope `ops:read`). It can only see the read tools.
- **LLM:** behind the `ReasoningModel` port. `reasoning_factory.py` picks the adapter from `LLM_PROVIDER`; Ollama is the only one implemented.

## Run

```powershell
$env:LOGS_ANALYST_CLIENT_SECRET = "<secret of logs-analyst-agent>"; uv run --package logs-analyst logs-analyst
```

## Configuration

| Variable | Default |
|---|---|
| `LOGS_ANALYST_CLIENT_ID` / `LOGS_ANALYST_CLIENT_SECRET` | `logs-analyst-agent` / required |
| `LOGS_ANALYST_HOST` / `LOGS_ANALYST_PORT` | `127.0.0.1` / `8101` |
| `LOGS_ANALYST_PUBLIC_URL` | `http://<host>:<port>/` |
| `AUTH_ISSUER` / `AUTH_TIMEOUT_SECONDS` | `http://127.0.0.1:9000` / `30` |
| `OPS_MCP_URL` | `http://127.0.0.1:8001/mcp` |
| `LLM_PROVIDER` | `ollama` |
| `OLLAMA_URL` / `OLLAMA_MODEL` | `http://127.0.0.1:11434` / `llama3.1` |
| `OLLAMA_TIMEOUT_SECONDS` / `OLLAMA_NUM_CTX` | `300` / `8192` |

## Tests

```powershell
uv run --package logs-analyst pytest services/logs-analyst/tests
```
