import re
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from psycopg import Connection
from api.database import get_db
from updater.apns import is_apns_configured

router = APIRouter(prefix="/devices", tags=["Devices"])

HEX_TOKEN_RE = re.compile(r"^[0-9a-fA-F]{32,256}$")


class DeviceWatchRequest(BaseModel):
    device_token: str
    environment: Literal["sandbox", "production"] = "production"
    notifications_enabled: bool = True
    trigger_mode: Literal["drops_only", "all_changes"] = "drops_only"
    fuel_scope: Literal["default_fuel", "all_grades"] = "default_fuel"
    default_fuel: Literal["E10", "B7", "E5", "SDV"] = "E10"
    tank_litres: float = Field(default=50.0, ge=10.0, le=200.0)
    watched_node_ids: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("device_token")
    @classmethod
    def validate_device_token(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not HEX_TOKEN_RE.match(cleaned):
            raise ValueError("device_token must be a 32-256 character hex string")
        return cleaned

    @field_validator("watched_node_ids")
    @classmethod
    def deduplicate_nodes(cls, values: list[str]) -> list[str]:
        seen: set[str] = set()
        unique: list[str] = []
        for node_id in values:
            cleaned = node_id.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                unique.append(cleaned)
        if len(unique) > 5:
            raise ValueError("A maximum of 5 watched stations is allowed")
        return unique


@router.put("/watches")
def upsert_device_watches(
    payload: DeviceWatchRequest,
    db: Connection = Depends(get_db),
):
    with db.cursor() as cur:
        cur.execute(
            """
            INSERT INTO device_registrations (
                device_token,
                environment,
                notifications_enabled,
                trigger_mode,
                fuel_scope,
                default_fuel,
                tank_litres,
                updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (device_token)
            DO UPDATE SET
                environment = EXCLUDED.environment,
                notifications_enabled = EXCLUDED.notifications_enabled,
                trigger_mode = EXCLUDED.trigger_mode,
                fuel_scope = EXCLUDED.fuel_scope,
                default_fuel = EXCLUDED.default_fuel,
                tank_litres = EXCLUDED.tank_litres,
                updated_at = NOW()
            """,
            (
                payload.device_token,
                payload.environment,
                payload.notifications_enabled,
                payload.trigger_mode,
                payload.fuel_scope,
                payload.default_fuel,
                payload.tank_litres,
            ),
        )

        cur.execute(
            "DELETE FROM watched_stations WHERE device_token = %s",
            (payload.device_token,),
        )

        watched_count = 0
        if payload.watched_node_ids:
            cur.execute(
                """
                INSERT INTO watched_stations (device_token, node_id)
                SELECT %s, node_id
                FROM stations
                WHERE node_id = ANY(%s)
                ON CONFLICT DO NOTHING
                """,
                (payload.device_token, payload.watched_node_ids),
            )
            watched_count = cur.rowcount

    db.commit()
    return {
        "status": "ok",
        "watched_count": watched_count,
        "apns_enabled": is_apns_configured(),
    }


@router.delete("/{device_token}")
def delete_device_registration(
    device_token: str,
    db: Connection = Depends(get_db),
):
    cleaned = device_token.strip().lower()
    if not HEX_TOKEN_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="Invalid device token format")

    with db.cursor() as cur:
        cur.execute(
            "DELETE FROM device_registrations WHERE device_token = %s",
            (cleaned,),
        )
    db.commit()
    return {"status": "ok"}
