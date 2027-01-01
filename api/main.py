import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from api.routers import devices, stations
from api.database import ensure_notification_tables, pool
from updater.apns import is_apns_configured

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setup database connection pool on startup
    pool.open()
    with pool.connection() as conn:
        ensure_notification_tables(conn)
    yield
    # Close pool on shutdown
    pool.close()

app = FastAPI(
    title="Fuel Finder API",
    description="API for finding nearby fuel prices.",
    lifespan=lifespan
)

app.include_router(stations.router)
app.include_router(devices.router)

@app.get("/health")
def health_check():
    return {"status": "ok", "apns_enabled": is_apns_configured()}
