"""`incidents`: muestra los incidentes, su timeline y las acciones auditadas.

Herramienta de consola para el demo; lee la misma base que el commander.
"""

import json
import os
import sqlite3
from contextlib import closing


def main() -> None:
    db_path = os.environ.get("OPS_DB_PATH", "ops.db")
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        print("== incidents ==")
        if "incidents" in tables:
            for row in db.execute(
                "SELECT id, service, status, root_cause, timeline FROM incidents ORDER BY opened_at"
            ):
                print(f"\n{row['id']}  {row['service']}  [{row['status']}]")
                if row["root_cause"]:
                    print(f"  root cause: {row['root_cause']}")
                for entry in json.loads(row["timeline"]):
                    print(f"  {entry['at'][11:19]}  {entry['status']:<11} {entry['note']}")

        print("\n== queue ==")
        for row in db.execute(
            "SELECT status, COUNT(*) AS n FROM logs WHERE level = 'ERROR' GROUP BY status"
        ):
            print(f"  {row['status']:<12} {row['n']}")

        print("\n== audit (actions executed through MCP) ==")
        if "audit" in tables:
            for row in db.execute("SELECT at, action, service, details, reason FROM audit"):
                print(f"  {row['at'][11:19]}  {row['action']} {row['service']} {row['details']}")
                print(f"            reason: {row['reason']}")


if __name__ == "__main__":
    main()
