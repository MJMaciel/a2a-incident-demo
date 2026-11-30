"""Genera un secreto de client aleatorio y su hash.

El secreto va a la configuración del client (por ejemplo, una variable de
entorno del commander); el hash va al registro del auth server.

Uso:
    auth-hash-secret
        imprime el secreto y el hash, para copiarlos a mano.
    auth-hash-secret --update services/auth-server/clients.json [--client-id commander-agent]
        escribe el hash en clients.json (creándolo desde el .example si no
        existe) e imprime solo el secreto: no hay hash que copiar mal.
"""

import argparse
import json
import secrets
from pathlib import Path

from auth_server.domain.clients import hash_secret


def main() -> None:
    parser = argparse.ArgumentParser(prog="auth-hash-secret")
    parser.add_argument("--update", type=Path, help="clients.json to write the hash into")
    parser.add_argument("--client-id", default="commander-agent")
    args = parser.parse_args()

    secret = secrets.token_urlsafe(32)
    if args.update is None:
        print(f"client secret (para el client): {secret}")
        print(f"secret_sha256 (para clients.json): {hash_secret(secret)}")
        return

    _write_hash(args.update, args.client_id, hash_secret(secret))
    print(f"hash written to {args.update} for '{args.client_id}' (restart auth-server)")
    print(f"client secret (para el client): {secret}")


def _write_hash(path: Path, client_id: str, secret_hash: str) -> None:
    source = path if path.exists() else path.with_name("clients.json")
    data = json.loads(source.read_text(encoding="utf-8"))
    clients = [c for c in data["clients"] if c["client_id"] == client_id]
    if not clients:
        raise SystemExit(f"client '{client_id}' not found in {source}")
    clients[0]["secret_sha256"] = secret_hash
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
