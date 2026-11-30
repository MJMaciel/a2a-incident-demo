# mcp-ops-tools

An **MCP server** that exposes operational tools over a simulated environment, plus the simulator that plays the "world". All state lives in SQLite (`ops.db`); no real infrastructure is touched.

- **Port:** 8001 (streamable HTTP at `/mcp`).
- **Auth:** every request needs a JWT issued by the auth-server (audience `ops-tools`). Each tool requires a scope, and a token without it does not even see the tool in `tools/list`:

| Scope | Tools |
|---|---|
| `ops:read` | `search_logs`, `get_service_state`, `list_deploys`, `get_log_context` |
| `ops:write` | `restart_service`, `clear_cache`, `scale_service`, `toggle_feature_flag`, `rollback_deploy` |

- **Audit:** every action is recorded with its reason.
- **Simulator (`ops-simulator`):** writes INFO logs for every service and ERROR logs while the active scenario's failure condition holds. When an action fixes the state, the errors stop. The error messages are fabricated (including the Java-style ones).

Scenarios: `memory_leak_after_v2` (rollback fixes it) and `db_pool_exhausted` (scaling fixes it).

## Run

```powershell
uv run --package mcp-ops-tools ops-simulator run --scenario memory_leak_after_v2
```

```powershell
uv run --package mcp-ops-tools mcp-ops-tools
```

## Configuration

| Variable | Default |
|---|---|
| `OPS_DB_PATH` | `ops.db` |
| `OPS_MCP_HOST` / `OPS_MCP_PORT` | `127.0.0.1` / `8001` |
| `AUTH_ISSUER` | `http://127.0.0.1:9000` |

## Tests

```powershell
uv run --package mcp-ops-tools pytest services/mcp-ops-tools/tests
```
