-- Esquema del "mundo" simulado. Lo comparten el MCP server, el simulador
-- (que escribe logs y lee world_state) y el watcher del commander (que usa
-- las columnas de cola de `logs`). La tabla `incidents` es del commander y
-- la crea él.
--
-- Formato canónico de fechas: ISO 8601 en UTC con microsegundos,
-- por ejemplo 2026-11-28T10:00:00.000000+00:00. Con un formato fijo,
-- comparar los textos equivale a comparar las fechas.

PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS logs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT    NOT NULL,
    service      TEXT    NOT NULL,
    level        TEXT    NOT NULL CHECK (level IN ('INFO', 'WARNING', 'ERROR')),
    message      TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'unprocessed',
    attempts     INTEGER NOT NULL DEFAULT 0,
    locked_at    TEXT,
    fingerprint  TEXT,
    incident_id  TEXT
);

CREATE INDEX IF NOT EXISTS idx_logs_service_ts ON logs (service, ts);
CREATE INDEX IF NOT EXISTS idx_logs_status_level ON logs (status, level);

CREATE TABLE IF NOT EXISTS world_state (
    name       TEXT    PRIMARY KEY,
    version    TEXT    NOT NULL,
    replicas   INTEGER NOT NULL CHECK (replicas >= 0),
    memory_mb  INTEGER NOT NULL CHECK (memory_mb >= 0),
    flags      TEXT    NOT NULL DEFAULT '[]'  -- arreglo JSON de strings
);

CREATE TABLE IF NOT EXISTS deploys (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    service      TEXT    NOT NULL,
    version      TEXT    NOT NULL,
    deployed_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_deploys_service ON deploys (service, deployed_at);

-- Toda acción ejecutada queda aquí, aunque no haya cambiado nada.
CREATE TABLE IF NOT EXISTS audit (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    at       TEXT    NOT NULL,
    action   TEXT    NOT NULL,
    service  TEXT    NOT NULL,
    details  TEXT    NOT NULL,  -- objeto JSON
    reason   TEXT    NOT NULL
);
