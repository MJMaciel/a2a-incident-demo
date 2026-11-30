"""Composition root: el único lugar que conoce las implementaciones concretas.

Aquí se decide qué adaptador va detrás de cada puerto. Cambiar SQLite por
otra base, o el transporte HTTP por stdio, es cambiar este archivo y nada más.
"""

import asyncio
import os

from fastmcp.server.auth import JWTVerifier

from mcp_ops_tools.application.use_cases.get_log_context import GetLogContext
from mcp_ops_tools.application.use_cases.get_service_state import GetServiceState
from mcp_ops_tools.application.use_cases.list_deploys import ListDeploys
from mcp_ops_tools.application.use_cases.operate_service import OperateService
from mcp_ops_tools.application.use_cases.search_logs import SearchLogs
from mcp_ops_tools.infrastructure.adapters.inbound.mcp.server import build_server
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import init_db
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_audit_log import (
    SqliteAuditLog,
)
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_deploy_repository import (
    SqliteDeployRepository,
)
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_log_repository import (
    SqliteLogRepository,
)
from mcp_ops_tools.infrastructure.adapters.outbound.persistence.sqlite_service_repository import (
    SqliteServiceRepository,
)
from mcp_ops_tools.infrastructure.adapters.outbound.system_clock import SystemClock

AUTH_AUDIENCE = "ops-tools"
AUTH_ALGORITHM = "RS256"


def main() -> None:
    db_path = os.environ.get("OPS_DB_PATH", "ops.db")
    host = os.environ.get("OPS_MCP_HOST", "127.0.0.1")
    port = int(os.environ.get("OPS_MCP_PORT", "8001"))
    auth_issuer = os.environ.get("AUTH_ISSUER", "http://127.0.0.1:9000")

    asyncio.run(init_db(db_path))

    logs = SqliteLogRepository(db_path)
    services = SqliteServiceRepository(db_path)
    deploys = SqliteDeployRepository(db_path)

    # --- adaptadores inbound ---
    verifier = JWTVerifier(
        jwks_uri=f"{auth_issuer}/.well-known/jwks.json",
        issuer=auth_issuer,
        audience=AUTH_AUDIENCE,
        algorithm=AUTH_ALGORITHM,
    )

    server = build_server(
        search_logs=SearchLogs(logs),
        get_service_state=GetServiceState(services),
        verifier=verifier,
        list_deploys=ListDeploys(deploys, services),
        get_log_context=GetLogContext(logs),
        operate=OperateService(services, deploys, SqliteAuditLog(db_path), SystemClock()),
    )
    server.run(transport="http", host=host, port=port)


if __name__ == "__main__":
    main()
