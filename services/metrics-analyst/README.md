# metrics-analyst

**Placeholder, not implemented.** This package is an empty skeleton for a possible second analyst agent (`metrics:analyze`). It is not part of the incident flow and nothing in the demo depends on it.

`clients.example.json` already grants `commander-agent` the `metrics:analyze` scope on the `metrics-analyst` audience, so the auth side is ready if an agent is built here. A natural implementation would follow `logs-analyst`: an A2A agent protected by the shared bearer middleware, reading metrics through the MCP server.
