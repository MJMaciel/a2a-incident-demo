"""Simulador del "mundo": escribe logs en SQLite según el estado de los servicios.

Cada tick:
- todos los servicios escriben logs INFO normales;
- si el estado de un servicio cumple la condición del escenario activo,
  además escribe ERRORs (con números e ids variables, como los reales).

Como lee `world_state` en cada tick, una acción correcta (por ejemplo el
rollback que ejecuta remediation por MCP) hace que los errores paren solos.
Eso es lo que permite verificar que un incidente se resolvió de verdad.

Uso:
    ops-simulator reset --scenario memory_leak_after_v2
    ops-simulator run   --scenario memory_leak_after_v2 [--interval 2] [--no-reset]
"""

import argparse
import asyncio
import os
import random
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from mcp_ops_tools.infrastructure.adapters.outbound.persistence.database import (
    BUSY_TIMEOUT_MS,
    init_db,
    to_db_ts,
)


@dataclass(frozen=True)
class ServiceSeed:
    name: str
    versions: tuple[str, ...]  # historial de deploys, el último es el actual
    replicas: int = 3
    memory_mb: int = 300


@dataclass(frozen=True)
class Scenario:
    """Un escenario es DATOS: estado inicial, condición de falla y mensajes."""

    name: str
    description: str
    services: tuple[ServiceSeed, ...]
    failing_service: str
    is_failing: Callable[[sqlite3.Row], bool]
    errors: tuple[str, ...]
    fix_hint: str
    memory_growth_mb: int = 0


HEALTHY_SERVICES = (
    ServiceSeed("orders-api", ("v1.7.2", "v1.8.0"), replicas=3),
    ServiceSeed("checkout-web", ("v3.0.0", "v3.1.0"), replicas=2),
)

SCENARIOS = {
    "memory_leak_after_v2": Scenario(
        name="memory_leak_after_v2",
        description="payments-api v2.3.1 leaks memory and gets OOMKilled",
        services=(
            ServiceSeed("payments-api", ("v2.2.0", "v2.3.0", "v2.3.1"), memory_mb=1700),
            *HEALTHY_SERVICES,
        ),
        failing_service="payments-api",
        is_failing=lambda row: row["version"] == "v2.3.1",
        errors=(
            "OOMKilled: container payments-api-{pod} exceeded memory limit 2048Mi (rss={rss}Mi)",
            "java.lang.OutOfMemoryError: Java heap space while handling request {req}",
        ),
        fix_hint="rollback_deploy payments-api -> v2.3.0",
        memory_growth_mb=40,
    ),
    "db_pool_exhausted": Scenario(
        name="db_pool_exhausted",
        description="orders-api runs with too few replicas and exhausts its DB pool",
        services=(
            ServiceSeed("payments-api", ("v2.3.0",)),
            ServiceSeed("orders-api", ("v1.7.2", "v1.8.0"), replicas=1),
            ServiceSeed("checkout-web", ("v3.0.0", "v3.1.0"), replicas=2),
        ),
        failing_service="orders-api",
        is_failing=lambda row: row["replicas"] < 3,
        errors=(
            "connection pool exhausted: 20/20 connections in use (waited {ms}ms) req={req}",
            "timeout acquiring DB connection after {ms}ms on orders-db-{pod}",
        ),
        fix_hint="scale_service orders-api -> 3 replicas",
    ),
}

INFO_MESSAGES = (
    "GET /health 200 in {ms}ms",
    "processed request {req} in {ms}ms",
    "cache hit ratio {pct}%",
)


def main() -> None:
    parser = argparse.ArgumentParser(prog="ops-simulator", description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=["reset", "run"])
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), default="memory_leak_after_v2")
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between ticks")
    parser.add_argument("--no-reset", action="store_true", help="run without resetting first")
    args = parser.parse_args()

    db_path = os.environ.get("OPS_DB_PATH", "ops.db")
    scenario = SCENARIOS[args.scenario]
    asyncio.run(init_db(db_path))

    if args.command == "reset" or not args.no_reset:
        reset(db_path, scenario)
        print(f"[simulator] reset to '{scenario.name}': {scenario.description}")
        print(f"[simulator] expected fix: {scenario.fix_hint}")
    if args.command == "run":
        run(db_path, scenario, args.interval)


def reset(db_path: str, scenario: Scenario) -> None:
    """Deja la base como al principio del escenario. Borra logs, deploys e incidentes."""
    now = datetime.now(UTC)
    with closing(_connect(db_path)) as db, db:
        db.execute("DELETE FROM logs")
        db.execute("DELETE FROM deploys")
        db.execute("DELETE FROM world_state")
        db.execute("DELETE FROM audit")
        # La tabla `incidents` es del commander: se limpia solo si ya existe.
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'incidents'"
        ).fetchone():
            db.execute("DELETE FROM incidents")
        for seed in scenario.services:
            db.execute(
                "INSERT INTO world_state (name, version, replicas, memory_mb, flags) "
                "VALUES (?, ?, ?, ?, '[]')",
                (seed.name, seed.versions[-1], seed.replicas, seed.memory_mb),
            )
            # El último deploy fue hace 20 minutos; los anteriores, días antes.
            for age, version in enumerate(reversed(seed.versions)):
                deployed_at = now - (timedelta(minutes=20) if age == 0 else timedelta(days=age))
                db.execute(
                    "INSERT INTO deploys (service, version, deployed_at) VALUES (?, ?, ?)",
                    (seed.name, version, to_db_ts(deployed_at)),
                )


def run(db_path: str, scenario: Scenario, interval: float) -> None:
    print(f"[simulator] running '{scenario.name}' every {interval}s (Ctrl+C to stop)")
    try:
        while True:
            failing = tick(db_path, scenario)
            status = "ERRORS" if failing else "healthy"
            print(f"[simulator] {datetime.now(UTC):%H:%M:%S} {scenario.failing_service}: {status}")
            time.sleep(interval)
    except KeyboardInterrupt:
        print("[simulator] stopped")


def tick(db_path: str, scenario: Scenario) -> bool:
    """Escribe los logs de un tick. Devuelve si el servicio del escenario falla."""
    now = to_db_ts(datetime.now(UTC))
    with closing(_connect(db_path)) as db, db:
        services = db.execute("SELECT * FROM world_state ORDER BY name").fetchall()
        failing = False
        for service in services:
            db.execute(
                "INSERT INTO logs (ts, service, level, message) VALUES (?, ?, 'INFO', ?)",
                (now, service["name"], _render(random.choice(INFO_MESSAGES), service)),
            )
            if service["name"] != scenario.failing_service or not scenario.is_failing(service):
                continue
            failing = True
            db.execute(
                "INSERT INTO logs (ts, service, level, message) VALUES (?, ?, 'ERROR', ?)",
                (
                    now,
                    service["name"],
                    _render(random.choice(scenario.errors), service),
                ),
            )
            if scenario.memory_growth_mb:
                db.execute(
                    "UPDATE world_state SET memory_mb = MIN(memory_mb + ?, 2048) WHERE name = ?",
                    (scenario.memory_growth_mb, service["name"]),
                )
    return failing


def _render(template: str, service: sqlite3.Row) -> str:
    return template.format(
        pod=f"{random.randrange(16**5):05x}",
        req=f"{random.randrange(16**8):08x}",
        ms=random.randint(5, 3000),
        pct=random.randint(60, 99),
        rss=service["memory_mb"],
    )


def _connect(db_path: str) -> sqlite3.Connection:
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    db.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return db
