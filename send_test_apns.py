import argparse
import sys

from updater.apns import APNsNotifier, build_station_alert_payload, is_apns_configured
from updater.database import Database


def mark_as_test(payload: dict) -> dict:
    alert = payload["aps"]["alert"]
    alert["title"] = f"[APNs Test] {alert['title']}"
    alert["body"] = f"This is a server APNs test notification. {alert['body']}"
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a test APNs fuel price alert.")
    parser.add_argument("--token", help="Optional device token hex string to target directly")
    parser.add_argument(
        "--env",
        choices=["sandbox", "production"],
        default="sandbox",
        help="APNs environment when --token is provided (default: sandbox)",
    )
    args = parser.parse_args()

    if not is_apns_configured():
        print(
            "APNs is not configured. Set APNS_KEY_ID, APNS_TEAM_ID, APNS_BUNDLE_ID, "
            "and APNS_KEY_PATH (or APNS_KEY_BASE64) in your environment."
        )
        return 1

    notifier = APNsNotifier.from_env()
    if notifier is None:
        print("Failed to load APNs configuration.")
        return 1

    if args.token:
        payload = mark_as_test(
            build_station_alert_payload(
                brand="Tesco",
                trading_name="Tesco Extra",
                node_id="test-station",
                changes=[{"fuel_type": "E10", "old_price": 142.9, "new_price": 139.9}],
                trigger_mode="all_changes",
                fuel_scope="all_grades",
                default_fuel="E10",
                tank_litres=50.0,
            )
        )
        status, detail, unique_id, apns_id = notifier.send_single_notification(args.token, args.env, payload)
        print(f"Token {args.token[:8]}... ({args.env}): HTTP {status} {detail}".strip())
        if unique_id:
            print(f"  apns-unique-id: {unique_id}")
        if apns_id:
            print(f"  apns-id: {apns_id}")
        return 0 if status == 200 else 1

    db = Database()
    try:
        with db.conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    d.device_token,
                    d.environment,
                    d.default_fuel,
                    d.tank_litres,
                    w.node_id,
                    s.brand_name,
                    s.trading_name
                FROM device_registrations d
                LEFT JOIN LATERAL (
                    SELECT node_id
                    FROM watched_stations
                    WHERE device_token = d.device_token
                    LIMIT 1
                ) w ON TRUE
                LEFT JOIN stations s ON s.node_id = w.node_id
                ORDER BY d.updated_at DESC
                """
            )
            rows = cur.fetchall()
    finally:
        db.close()

    if not rows:
        print("No devices registered in device_registrations yet. Open the iOS app first or pass --token.")
        return 1

    failures = 0
    for token, environment, default_fuel, tank_litres, node_id, brand_name, trading_name in rows:
        payload = mark_as_test(
            build_station_alert_payload(
                brand=brand_name or "Tesco",
                trading_name=trading_name or "Tesco Extra",
                node_id=node_id or "test-station",
                changes=[{"fuel_type": default_fuel or "E10", "old_price": 142.9, "new_price": 139.9}],
                trigger_mode="all_changes",
                fuel_scope="all_grades",
                default_fuel=default_fuel or "E10",
                tank_litres=float(tank_litres or 50.0),
            )
        )
        status, detail, unique_id, apns_id = notifier.send_single_notification(
            token, environment or "production", payload
        )
        print(f"Token {token[:8]}... ({environment}): HTTP {status} {detail}".strip())
        if unique_id:
            print(f"  apns-unique-id: {unique_id}")
        if apns_id:
            print(f"  apns-id: {apns_id}")
        if status != 200:
            failures += 1

    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
