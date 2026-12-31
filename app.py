import json
import os
import socket
import threading
from datetime import datetime, timedelta, timezone
from flask import Flask, jsonify, render_template, request, Response

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
STATE_FILE = os.path.join(DATA_DIR, "state.json")
TELEMETRY_FILE = os.path.join(DATA_DIR, "telemetry.json")

os.makedirs(DATA_DIR, exist_ok=True)
DATA_LOCK = threading.Lock()
HEARTBEAT_TIMEOUT_SEC = 20
PORT = int(os.environ.get("PORT", 8080))

DEFAULT_STATE = {
    "connection": {
        "mode": "internet",
        "deviceId": "esp32-room-01",
        "roomName": "Master Bedroom",
        "intervalSec": 5,
        "apiKey": "sr-esp32-key-2026",
        "espIp": "",
        "connected": False,
        "lastSeen": None,
    },
    "controls": {
        "led1": False,
        "led2": False,
        "led3": False,
        "fan": False,
        "fanAuto": False,
        "fanThresholdC": 28.0,
    },
    "auth": {
        "loggedIn": False,
        "username": None,
    },
}


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def load_state():
    with DATA_LOCK:
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                # Merge missing defaults safely
                merged = json.loads(json.dumps(DEFAULT_STATE))
                for section in ("connection", "controls", "auth"):
                    if isinstance(data.get(section), dict):
                        merged[section].update(data[section])
                return merged
            except Exception:
                pass
        save_state_unlocked(DEFAULT_STATE)
        return json.loads(json.dumps(DEFAULT_STATE))


def save_state_unlocked(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def save_state(state):
    with DATA_LOCK:
        save_state_unlocked(state)


def load_telemetry():
    with DATA_LOCK:
        if os.path.exists(TELEMETRY_FILE):
            try:
                with open(TELEMETRY_FILE, "r", encoding="utf-8") as f:
                    arr = json.load(f)
                if isinstance(arr, list):
                    return arr
            except Exception:
                pass
        # Seed initial realistic DHT22 baseline points if empty
        now = datetime.now(timezone.utc)
        seed = [
            {
                "deviceId": "esp32-room-01",
                "roomName": "Master Bedroom",
                "temperature": 24.8,
                "humidity": 56.2,
                "timestamp": (now - timedelta(minutes=20)).isoformat(),
            },
            {
                "deviceId": "esp32-room-01",
                "roomName": "Master Bedroom",
                "temperature": 25.4,
                "humidity": 55.0,
                "timestamp": (now - timedelta(minutes=10)).isoformat(),
            },
            {
                "deviceId": "esp32-room-01",
                "roomName": "Master Bedroom",
                "temperature": 26.1,
                "humidity": 54.4,
                "timestamp": (now - timedelta(minutes=2)).isoformat(),
            },
        ]
        with open(TELEMETRY_FILE, "w", encoding="utf-8") as f:
            json.dump(seed, f, indent=2)
        return seed


def save_telemetry(records):
    with DATA_LOCK:
        with open(TELEMETRY_FILE, "w", encoding="utf-8") as f:
            json.dump(records[-500:], f, indent=2)


def compute_stats(records):
    if not records:
        return {
            "temperature": {"min": None, "avg": None, "max": None},
            "humidity": {"min": None, "avg": None, "max": None},
        }
    temps = [float(r["temperature"]) for r in records if r.get("temperature") is not None]
    hums = [float(r["humidity"]) for r in records if r.get("humidity") is not None]
    return {
        "temperature": {
            "min": round(min(temps), 1) if temps else None,
            "avg": round(sum(temps) / len(temps), 1) if temps else None,
            "max": round(max(temps), 1) if temps else None,
        },
        "humidity": {
            "min": round(min(hums), 1) if hums else None,
            "avg": round(sum(hums) / len(hums), 1) if hums else None,
            "max": round(max(hums), 1) if hums else None,
        },
    }


def is_device_online(conn):
    if not conn.get("connected"):
        return False
    last_seen_str = conn.get("lastSeen")
    if not last_seen_str:
        return True
    try:
        last_seen = datetime.fromisoformat(last_seen_str)
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        interval = int(conn.get("intervalSec", 5))
        timeout = max(HEARTBEAT_TIMEOUT_SEC, interval * 4)
        return (datetime.now(timezone.utc) - last_seen).total_seconds() <= timeout
    except Exception:
        return bool(conn.get("connected"))


@app.route("/")
def index():
    state = load_state()
    return render_template(
        "index.html",
        lan_ip=get_local_ip(),
        port=PORT,
        logged_in=bool(state["auth"].get("loggedIn")),
    )


@app.route("/api/status", methods=["GET"])
def api_status():
    state = load_state()
    records = load_telemetry()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    recent_24h = []
    for r in records:
        try:
            ts = datetime.fromisoformat(r["timestamp"])
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            if ts >= cutoff:
                recent_24h.append(r)
        except Exception:
            recent_24h.append(r)

    latest = records[-1] if records else None
    online = is_device_online(state["connection"])
    if state["connection"]["connected"] and not online:
        state["connection"]["connected"] = False
        save_state(state)

    return jsonify(
        {
            "connection": state["connection"],
            "online": online,
            "controls": state["controls"],
            "auth": state["auth"],
            "latest": latest,
            "stats": compute_stats(recent_24h if recent_24h else records),
            "serverTime": datetime.now(timezone.utc).isoformat(),
            "lanIp": get_local_ip(),
            "port": PORT,
        }
    )


@app.route("/api/connection", methods=["POST"])
def api_connection():
    payload = request.get_json(silent=True) or {}
    state = load_state()
    conn = state["connection"]

    for field in ("mode", "deviceId", "roomName", "apiKey", "espIp"):
        if field in payload and payload[field] is not None:
            conn[field] = str(payload[field]).strip()
    if "intervalSec" in payload and payload["intervalSec"] is not None:
        try:
            conn["intervalSec"] = max(1, min(3600, int(payload["intervalSec"])))
        except ValueError:
            pass

    action = payload.get("action")
    if action == "connect":
        conn["connected"] = True
        conn["lastSeen"] = datetime.now(timezone.utc).isoformat()
    elif action == "disconnect":
        conn["connected"] = False

    state["connection"] = conn
    save_state(state)
    return jsonify({"success": True, "connection": conn, "online": is_device_online(conn)})


@app.route("/api/controls", methods=["POST"])
def api_controls():
    payload = request.get_json(silent=True) or {}
    state = load_state()
    controls = state["controls"]

    for key in ("led1", "led2", "led3", "fan", "fanAuto"):
        if key in payload:
            controls[key] = bool(payload[key])
    if "fanThresholdC" in payload and payload["fanThresholdC"] is not None:
        try:
            controls["fanThresholdC"] = round(float(payload["fanThresholdC"]), 1)
        except ValueError:
            pass

    if controls.get("fanAuto"):
        records = load_telemetry()
        if records:
            latest_temp = float(records[-1]["temperature"])
            controls["fan"] = latest_temp >= float(controls["fanThresholdC"])

    state["controls"] = controls
    save_state(state)
    return jsonify({"success": True, "controls": controls})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    payload = request.get_json(silent=True) or {}
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    if not username or not password:
        return jsonify({"success": False, "error": "Username and password required"}), 400

    state = load_state()
    state["auth"] = {"loggedIn": True, "username": username}
    save_state(state)
    return jsonify({"success": True, "auth": state["auth"]})


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    state = load_state()
    state["auth"] = {"loggedIn": False, "username": None}
    save_state(state)
    return jsonify({"success": True, "auth": state["auth"]})


@app.route("/api/esp32/telemetry", methods=["POST"])
def api_esp32_telemetry():
    payload = request.get_json(silent=True) or {}
    state = load_state()
    conn = state["connection"]

    # Validate API Key if provided or required
    req_key = request.headers.get("X-API-Key") or payload.get("apiKey")
    if conn.get("apiKey") and req_key and req_key != conn["apiKey"]:
        return jsonify({"success": False, "error": "Invalid Device API Key"}), 401

    if payload.get("temperature") is None or payload.get("humidity") is None:
        return jsonify({"success": False, "error": "temperature and humidity are required"}), 400

    temp = round(float(payload["temperature"]), 1)
    hum = round(float(payload["humidity"]), 1)
    dev_id = str(payload.get("deviceId") or conn.get("deviceId") or "esp32-room-01")
    room_name = str(payload.get("roomName") or conn.get("roomName") or "Master Bedroom")
    now_iso = datetime.now(timezone.utc).isoformat()

    records = load_telemetry()
    entry = {
        "deviceId": dev_id,
        "roomName": room_name,
        "temperature": temp,
        "humidity": hum,
        "timestamp": now_iso,
    }
    records.append(entry)
    save_telemetry(records)

    conn["connected"] = True
    conn["lastSeen"] = now_iso
    conn["deviceId"] = dev_id
    state["connection"] = conn

    controls = state["controls"]
    if controls.get("fanAuto"):
        controls["fan"] = temp >= float(controls.get("fanThresholdC", 28.0))
        state["controls"] = controls

    save_state(state)
    return jsonify(
        {
            "success": True,
            "entry": entry,
            "commands": {
                "led1": controls["led1"],
                "led2": controls["led2"],
                "led3": controls["led3"],
                "fan": controls["fan"],
            },
        }
    )


@app.route("/api/esp32/command", methods=["GET"])
def api_esp32_command():
    state = load_state()
    conn = state["connection"]
    req_key = request.headers.get("X-API-Key") or request.args.get("apiKey")
    if conn.get("apiKey") and req_key and req_key != conn["apiKey"]:
        return jsonify({"success": False, "error": "Invalid Device API Key"}), 401

    dev_id = request.args.get("deviceId") or conn.get("deviceId")
    if dev_id == conn.get("deviceId") and conn.get("connected"):
        conn["lastSeen"] = datetime.now(timezone.utc).isoformat()
        state["connection"] = conn
        save_state(state)

    controls = state["controls"]
    return jsonify(
        {
            "deviceId": dev_id,
            "connected": is_device_online(conn),
            "intervalSec": conn.get("intervalSec", 5),
            "led1": controls["led1"],
            "led2": controls["led2"],
            "led3": controls["led3"],
            "fan": controls["fan"],
        }
    )


@app.route("/api/history/export", methods=["GET"])
def api_history_export():
    records = load_telemetry()
    lines = ["Timestamp,Device ID,Room Name,Temperature (C),Humidity (%)"]
    for r in records:
        lines.append(
            f"{r.get('timestamp','')},{r.get('deviceId','')},{r.get('roomName','')},{r.get('temperature','')},{r.get('humidity','')}"
        )
    csv_data = "\n".join(lines)
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=smart_room_telemetry.csv"},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    print("=" * 58)
    print("  Smart Room Automation & Environment Monitor")
    print(f"  Local URL : http://localhost:{port}")
    print(f"  LAN URL   : http://{get_local_ip()}:{port}")
    print("=" * 58)
    app.run(host="0.0.0.0", port=port, debug=False)
