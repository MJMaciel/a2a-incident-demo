# auth-server

OAuth2 **client-credentials** server that issues signed JWTs (RS256) for the calls between the agents and the MCP server. It is a teaching implementation, not a production identity provider.

- **Port:** 9000
- **Endpoints:**
  - `POST /token`: exchanges `client_id` + `client_secret` + `audience` + `scope` for an access token.
  - `GET /.well-known/jwks.json`: public keys, used by the resource servers to verify signatures.
  - `GET /.well-known/oauth-authorization-server`: discovery metadata.
- **Clients and grants** live in `clients.json` (git-ignored; start from `clients.example.json`). Each client can only get the audiences and scopes listed in its `grants`:

| Client | Audience | Scope |
|---|---|---|
| `commander-agent` | `logs-analyst` / `remediation` | `logs:analyze` / `remediation:execute` |
| `logs-analyst-agent` | `ops-tools` | `ops:read` |
| `remediation-agent` | `ops-tools` | `ops:write` |

Only the SHA-256 hash of each secret is stored, never the secret itself.

## Run

Generate a secret and write its hash into `clients.json` (once per client, then restart the server):

```powershell
uv run --package auth-server auth-hash-secret --update services/auth-server/clients.json --client-id logs-analyst-agent
```

```powershell
$env:AUTH_CLIENTS_FILE = "services/auth-server/clients.json"; uv run --package auth-server auth-server
```

## Configuration

| Variable | Default |
|---|---|
| `AUTH_ISSUER` | `http://127.0.0.1:9000` |
| `AUTH_CLIENTS_FILE` | `clients.json` |
| `AUTH_HOST` / `AUTH_PORT` | `127.0.0.1` / `9000` |

## Tests

```powershell
uv run --package auth-server pytest services/auth-server/tests
```
