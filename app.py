"""Read-only drone fleet presence API for the MVP.

Devices can publish a heartbeat. Phone and web clients can read device status.
This service intentionally has no motion-command endpoint.
"""
from __future__ import annotations

import hmac
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from flask import Flask, jsonify, request
from flask_cors import CORS
from dotenv import load_dotenv


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    load_dotenv(Path(__file__).with_name(".env"))
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get("DATABASE_PATH", "instance/devices.sqlite3"),
        DEVICE_API_KEY=os.environ.get("DEVICE_API_KEY", ""),
        DASHBOARD_API_KEY=os.environ.get("DASHBOARD_API_KEY", ""),
        ONLINE_WINDOW_SECONDS=int(os.environ.get("ONLINE_WINDOW_SECONDS", "20")),
        CORS_ORIGINS=os.environ.get("CORS_ORIGINS", "*"),
    )
    if test_config:
        app.config.update(test_config)
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})

    @contextmanager
    def db() -> Iterator[sqlite3.Connection]:
        path = Path(app.config["DATABASE"])
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    with db() as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS devices (
            device_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            firmware TEXT,
            last_seen TEXT NOT NULL,
            ip_address TEXT,
            status_json TEXT NOT NULL DEFAULT '{}'
        )""")

    def authorized(secret_name: str) -> bool:
        expected = app.config[secret_name]
        supplied = request.headers.get("X-API-Key", "")
        return bool(expected) and hmac.compare_digest(supplied, expected)

    @app.get("/api/health")
    def health():
        return jsonify({"ok": True, "service": "drone-presence-api", "time": utc_now()})

    @app.post("/api/devices/heartbeat")
    def heartbeat():
        if not authorized("DEVICE_API_KEY"):
            return jsonify({"error": "unauthorized"}), 401
        body = request.get_json(silent=True) or {}
        device_id = str(body.get("device_id", "")).strip()
        name = str(body.get("name", "ESP32 Drone")).strip()[:80]
        firmware = str(body.get("firmware", "unknown")).strip()[:40]
        status = body.get("status", {})
        if not device_id or len(device_id) > 80:
            return jsonify({"error": "device_id is required (max 80 characters)"}), 400
        if not isinstance(status, dict):
            return jsonify({"error": "status must be an object"}), 400
        # Only accept small, non-command telemetry values.
        safe_status = {str(k)[:40]: v for k, v in list(status.items())[:20]
                       if isinstance(v, (str, int, float, bool)) or v is None}
        import json
        seen = utc_now()
        with db() as connection:
            connection.execute("""INSERT INTO devices
                (device_id, name, firmware, last_seen, ip_address, status_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                name=excluded.name, firmware=excluded.firmware,
                last_seen=excluded.last_seen, ip_address=excluded.ip_address,
                status_json=excluded.status_json""",
                (device_id, name, firmware, seen, request.remote_addr,
                 json.dumps(safe_status, separators=(",", ":"))))
        return jsonify({"accepted": True, "device_id": device_id, "last_seen": seen})

    @app.get("/api/devices")
    def devices():
        if not authorized("DASHBOARD_API_KEY"):
            return jsonify({"error": "unauthorized"}), 401
        import json
        now = datetime.now(timezone.utc)
        with db() as connection:
            rows = connection.execute("SELECT * FROM devices ORDER BY name COLLATE NOCASE").fetchall()
        result = []
        for row in rows:
            try:
                last_seen = datetime.fromisoformat(row["last_seen"])
                if last_seen.tzinfo is None:
                    last_seen = last_seen.replace(tzinfo=timezone.utc)
            except ValueError:
                last_seen = datetime.min.replace(tzinfo=timezone.utc)
            result.append({
                "device_id": row["device_id"], "name": row["name"],
                "firmware": row["firmware"], "last_seen": row["last_seen"],
                "online": (now - last_seen).total_seconds() <= app.config["ONLINE_WINDOW_SECONDS"],
                "status": json.loads(row["status_json"]),
            })
        return jsonify({"devices": result, "server_time": utc_now()})

    @app.errorhandler(404)
    def not_found(_error):
        return jsonify({"error": "not_found"}), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
