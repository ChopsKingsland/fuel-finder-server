import base64
import os
import time
from typing import Any


def is_apns_configured() -> bool:
    """Return True only when all required APNs credentials are present in env."""
    key_id = os.getenv("APNS_KEY_ID", "").strip()
    team_id = os.getenv("APNS_TEAM_ID", "").strip()
    bundle_id = os.getenv("APNS_BUNDLE_ID", "").strip()
    key_path = os.getenv("APNS_KEY_PATH", "").strip()
    key_b64 = os.getenv("APNS_KEY_BASE64", "").strip()

    if not (key_id and team_id and bundle_id):
        return False
    if key_b64:
        return True
    if key_path and os.path.isfile(key_path):
        return True
    return False


def normalise_fuel_code(raw: str) -> str:
    upper = raw.strip().upper()
    if upper in ("B7_STANDARD", "B7"):
        return "B7"
    if upper in ("B7_PREMIUM", "SDV"):
        return "SDV"
    if upper in ("E10", "E5"):
        return upper
    return upper


def build_station_alert_payload(
    brand: str | None,
    trading_name: str | None,
    node_id: str,
    changes: list[dict[str, Any]],
    trigger_mode: str,
    fuel_scope: str,
    default_fuel: str,
    tank_litres: float,
) -> dict[str, Any] | None:
    """Build an APNs payload for a station's changed grades, or None if filtered out."""
    default_code = normalise_fuel_code(default_fuel)
    safe_tank = max(float(tank_litres or 50.0), 1.0)

    watched_changes: list[dict[str, Any]] = []
    for change in changes:
        fuel_code = normalise_fuel_code(str(change.get("fuel_type", "")))
        if fuel_scope == "default_fuel" and fuel_code != default_code:
            continue

        old_price = change.get("old_price")
        new_price = change.get("new_price")
        if old_price is None or new_price is None:
            continue

        delta = float(new_price) - float(old_price)
        if abs(delta) < 0.05:
            continue
        if trigger_mode == "drops_only" and delta > 0:
            continue

        tank_impact = (abs(delta) / 100.0) * safe_tank
        watched_changes.append({
            "fuel_code": fuel_code,
            "new_price": float(new_price),
            "delta": delta,
            "tank_impact": tank_impact,
        })

    if not watched_changes:
        return None

    display_brand = (brand or "").strip() or (trading_name or "").strip() or "Station"

    if len(watched_changes) == 1:
        only = watched_changes[0]
        abs_delta = f"{abs(only['delta']):.1f}"
        new_price_str = f"{only['new_price']:.1f}"
        tank_str = f"{only['tank_impact']:.2f}"
        if only["delta"] < 0:
            title = f"↓ Price Drop at {display_brand}"
            body = f"{only['fuel_code']} dropped by {abs_delta}p to {new_price_str}p (saves £{tank_str} per tank)."
        else:
            title = f"↑ Price Rise at {display_brand}"
            body = f"{only['fuel_code']} rose by {abs_delta}p to {new_price_str}p (+£{tank_str} per tank)."
    else:
        title = f"Price Update at {display_brand}"
        segments: list[str] = []
        for item in watched_changes:
            abs_delta = f"{abs(item['delta']):.1f}"
            new_price_str = f"{item['new_price']:.1f}"
            tank_str = f"{item['tank_impact']:.2f}"
            if item["delta"] < 0:
                segments.append(
                    f"{item['fuel_code']} dropped by {abs_delta}p to {new_price_str}p (saves £{tank_str}/tank)"
                )
            else:
                segments.append(
                    f"{item['fuel_code']} rose by {abs_delta}p to {new_price_str}p (+£{tank_str}/tank)"
                )
        body = " · ".join(segments) + "."

    return {
        "aps": {
            "alert": {
                "title": title,
                "body": body,
            },
            "sound": "default",
        },
        "stationNodeId": node_id,
    }


class APNsNotifier:
    """Optional Apple Push Notification Service client using HTTP/2 + ES256 .p8 JWT."""

    def __init__(
        self,
        key_id: str,
        team_id: str,
        bundle_id: str,
        private_key_pem: str,
    ):
        self.key_id = key_id
        self.team_id = team_id
        self.bundle_id = bundle_id
        self.private_key_pem = private_key_pem
        self._cached_jwt: str | None = None
        self._jwt_issued_at: float = 0.0

    @classmethod
    def from_env(cls) -> "APNsNotifier | None":
        if not is_apns_configured():
            return None

        key_id = os.getenv("APNS_KEY_ID", "").strip()
        team_id = os.getenv("APNS_TEAM_ID", "").strip()
        bundle_id = os.getenv("APNS_BUNDLE_ID", "").strip()
        key_b64 = os.getenv("APNS_KEY_BASE64", "").strip()
        key_path = os.getenv("APNS_KEY_PATH", "").strip()

        if key_b64:
            private_key_pem = base64.b64decode(key_b64).decode("utf-8")
        else:
            with open(key_path, "r", encoding="utf-8") as handle:
                private_key_pem = handle.read()

        return cls(
            key_id=key_id,
            team_id=team_id,
            bundle_id=bundle_id,
            private_key_pem=private_key_pem,
        )

    def _get_auth_token(self) -> str:
        import jwt

        now = time.time()
        # APNs tokens are valid for 60 mins; refresh at 45 mins.
        if self._cached_jwt and (now - self._jwt_issued_at) < (45 * 60):
            return self._cached_jwt

        token = jwt.encode(
            {"iss": self.team_id, "iat": int(now)},
            self.private_key_pem,
            algorithm="ES256",
            headers={"kid": self.key_id},
        )
        if isinstance(token, bytes):
            token = token.decode("utf-8")
        self._cached_jwt = token
        self._jwt_issued_at = now
        return token

    def send_price_change_alerts(self, db: Any, price_changes: list[dict[str, Any]]) -> int:
        if not price_changes:
            return 0

        import httpx

        changes_by_node: dict[str, list[dict[str, Any]]] = {}
        for change in price_changes:
            node_id = change.get("node_id")
            if node_id:
                changes_by_node.setdefault(node_id, []).append(change)

        if not changes_by_node:
            return 0

        subscriptions = db.get_watched_devices_for_nodes(list(changes_by_node.keys()))
        if not subscriptions:
            return 0

        auth_token = self._get_auth_token()
        sent_count = 0
        invalid_tokens: set[str] = set()

        with httpx.Client(http2=True, timeout=10.0) as client:
            for sub in subscriptions:
                if not sub.get("notifications_enabled", True):
                    continue

                node_id = sub["node_id"]
                payload = build_station_alert_payload(
                    brand=sub.get("brand_name"),
                    trading_name=sub.get("trading_name"),
                    node_id=node_id,
                    changes=changes_by_node.get(node_id, []),
                    trigger_mode=sub.get("trigger_mode", "drops_only"),
                    fuel_scope=sub.get("fuel_scope", "default_fuel"),
                    default_fuel=sub.get("default_fuel", "E10"),
                    tank_litres=float(sub.get("tank_litres") or 50.0),
                )
                if payload is None:
                    continue

                device_token = sub["device_token"]
                host = (
                    "api.sandbox.push.apple.com"
                    if sub.get("environment") == "sandbox"
                    else "api.push.apple.com"
                )
                url = f"https://{host}/3/device/{device_token}"
                headers = {
                    "authorization": f"bearer {auth_token}",
                    "apns-topic": self.bundle_id,
                    "apns-push-type": "alert",
                    "apns-priority": "10",
                }

                try:
                    response = client.post(url, json=payload, headers=headers)
                    if response.status_code == 200:
                        sent_count += 1
                    elif response.status_code == 410 or (
                        response.status_code == 400 and "BadDeviceToken" in response.text
                    ):
                        invalid_tokens.add(device_token)
                    else:
                        print(
                            f"APNs push failed for token {device_token[:8]}...: "
                            f"HTTP {response.status_code}"
                        )
                except Exception as exc:
                    print(f"APNs request error for token {device_token[:8]}...: {exc}")

        for bad_token in invalid_tokens:
            db.delete_device_token(bad_token)

        if invalid_tokens:
            db.commit()

        return sent_count

    def send_single_notification(
        self,
        device_token: str,
        environment: str,
        payload: dict[str, Any],
    ) -> tuple[int, str, str | None, str | None]:
        import httpx

        auth_token = self._get_auth_token()
        host = (
            "api.sandbox.push.apple.com"
            if environment == "sandbox"
            else "api.push.apple.com"
        )
        url = f"https://{host}/3/device/{device_token}"
        headers = {
            "authorization": f"bearer {auth_token}",
            "apns-topic": self.bundle_id,
            "apns-push-type": "alert",
            "apns-priority": "10",
        }
        with httpx.Client(http2=True, timeout=10.0) as client:
            response = client.post(url, json=payload, headers=headers)
            return (
                response.status_code,
                response.text,
                response.headers.get("apns-unique-id"),
                response.headers.get("apns-id"),
            )
