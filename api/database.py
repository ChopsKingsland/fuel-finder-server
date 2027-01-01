import os
from psycopg_pool import ConnectionPool

# Build connection string from individual POSTGRES environment variables
host = os.environ.get("POSTGRES_HOST", "localhost")
port = os.environ.get("POSTGRES_PORT", "5432")
dbname = os.environ.get("POSTGRES_DB", "fuel_finder")
user = os.environ.get("POSTGRES_USER", "fuel")
password = os.environ.get("POSTGRES_PASSWORD", "password")

conninfo = f"host={host} port={port} dbname={dbname} user={user} password={password}"

pool = ConnectionPool(
    conninfo=conninfo,
    open=False, # We will open it explicitly on startup
    min_size=2,
    max_size=10
)

def get_db():
    """Dependency to get a database connection from the pool."""
    with pool.connection() as conn:
        yield conn


def ensure_notification_tables(conn):
    """Idempotently create APNs registration tables on existing Postgres volumes."""
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS device_registrations (
                device_token TEXT PRIMARY KEY,
                environment TEXT NOT NULL DEFAULT 'production',
                notifications_enabled BOOLEAN NOT NULL DEFAULT TRUE,
                trigger_mode TEXT NOT NULL DEFAULT 'drops_only',
                fuel_scope TEXT NOT NULL DEFAULT 'default_fuel',
                default_fuel TEXT NOT NULL DEFAULT 'E10',
                tank_litres DOUBLE PRECISION NOT NULL DEFAULT 50.0,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );

            CREATE TABLE IF NOT EXISTS watched_stations (
                device_token TEXT NOT NULL
                    REFERENCES device_registrations(device_token)
                    ON DELETE CASCADE,
                node_id TEXT NOT NULL
                    REFERENCES stations(node_id)
                    ON DELETE CASCADE,
                PRIMARY KEY (device_token, node_id)
            );

            CREATE INDEX IF NOT EXISTS idx_watched_stations_node_id
            ON watched_stations (node_id);
            """
        )
    conn.commit()
