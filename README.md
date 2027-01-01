# fuel-finder-server

FastAPI + PostgreSQL/PostGIS backend that syncs UK Government Fuel Finder data every 30 minutes and serves nearby station prices, price history, and optional APNs price-drop push notifications.

## Stack
- **API:** FastAPI + Uvicorn (`api/`)
- **Database:** PostgreSQL 16 + PostGIS 3.4 (`db/schema.sql`)
- **Sync Worker:** APScheduler (`updater/scheduler.py`)
- **Optional Push:** Apple Push Notification service (`updater/apns.py`) over HTTP/2 (`httpx`, `PyJWT`, `cryptography`)

## Self-Hosting Quick Start

APNs push notifications are **100% optional** — you can self-host the entire API and updater without an Apple Developer account or iOS push credentials.

1. Copy `.env.example` to `.env` and fill in your UK Gov Fuel Finder API credentials (`FUEL_CLIENT_ID`, `FUEL_CLIENT_SECRET`), Postgres settings, and `TUNNEL_TOKEN` (if using Cloudflare Tunnel).
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Check health:
   ```bash
   curl http://127.0.0.1:8668/health
   # {"status":"ok","apns_enabled":false}
   ```

## API Endpoints

- `GET /health` — Service health and whether APNs push is configured (`apns_enabled`).
- `GET /stations/nearby?lat=...&lon=...&radius_miles=10` — Nearby stations with current prices, amenities, and opening hours.
- `GET /stations/{node_id}/history` — Historical price changes per fuel grade (`E10`, `B7_STANDARD`, `E5`, `B7_PREMIUM`).
- `PUT /devices/watches` — Registers/updates an iOS device token, alert preferences, and up to 5 watched `node_id`s.
- `DELETE /devices/{device_token}` — Removes a device registration.

## Optional APNs Push Notifications

To enable server-side push alerts when watched station prices change:

1. Create an **APNs Auth Key (`.p8`)** in Apple Developer Portal (*Certificates, Identifiers & Profiles → Keys*).
2. Place the `.p8` file in `./secrets/AuthKey_XXXXXXXXXX.p8` (ignored by git) and uncomment the `./secrets:/app/secrets:ro` volume under `updater` in `docker-compose.yml` — or pass the key contents via `APNS_KEY_BASE64`.
3. Add these variables to `.env`:
   ```env
   APNS_KEY_ID=your_key_id
   APNS_TEAM_ID=your_team_id
   APNS_BUNDLE_ID=Charlie-Kingsland.fuel-prices
   APNS_KEY_PATH=/app/secrets/AuthKey_XXXXXXXXXX.p8
   ```
4. Rebuild and restart:
   ```bash
   docker compose up -d --build
   ```

## Utility Scripts

Run inside the `updater` container:

- **Force a full price sync:**
  ```bash
  docker compose exec updater python force_price_sync.py
  ```
- **Send a test APNs push to registered devices:**
  ```bash
  docker compose exec updater python send_test_apns.py
  ```
  Or target a specific device token directly:
  ```bash
  docker compose exec updater python send_test_apns.py --token <hex_token> --env sandbox
  ```
