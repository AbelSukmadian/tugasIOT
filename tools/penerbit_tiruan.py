"""Penerbit tiruan (stub) Kelas 5A — Milestone M2.

Menerbitkan contoh muatan MQTT sesuai Kontrak v1.0 dengan penanda WAJIB:
  "synthetic": true

Pemakaian:
  python tools/penerbit_tiruan.py --dry-run
  python tools/penerbit_tiruan.py --count 3
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

D1_LABELS = [
    "ace-0.1", "ace-0.1-eth-0.1", "ace-0.1-eth-0.3", "ace-0.1-eth-1",
    "ace-0.3", "ace-0.3-eth-0.1", "ace-1", "ace-1-eth-0.1",
    "air", "eth-0.1", "eth-0.3", "eth-1",
]


def load_env(path: Path = ENV_FILE) -> dict[str, str]:
    env: dict[str, str] = {}
    if path.exists():
        for raw in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("MQTT_URL", "MQTT_USER", "MQTT_PASS", "TENANT_ID", "DEVICE_ID"):
        if k in os.environ and os.environ[k]:
            env[k] = os.environ[k]
    return env


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_common(device_id: str, seq: int, mode: str = "replay") -> dict:
    return {
        "schema_version": "1.0",
        "device_id": device_id,
        "msg_id": f"{device_id}-stub-{int(time.time())}-{seq:06d}",
        "ts": utc_now_iso(),
        "ts_sync": True,
        "uptime_ms": seq * 1000,
        "fw_version": "0.14.0-stub",
        "mode": mode,
        "synthetic": True,
    }


def build_sample_messages(tenant: str, device_id: str, seq: int) -> list[tuple[str, int, bool, dict]]:
    prefix = f"iot5/{tenant}/{device_id}"
    scores = [0.0] * len(D1_LABELS)
    idx = seq % len(D1_LABELS)
    scores[idx] = 0.91
    scores[(idx + 1) % len(D1_LABELS)] = 0.09

    state_online = {
        **build_common(device_id, seq * 10 + 1, mode="replay"),
        "status": "online",
        "alasan": "boot",
        "slot_aktif": "A",
    }
    telemetry_inference = {
        **build_common(device_id, seq * 10 + 2, mode="replay"),
        "model_id": "P1-D1-stub",
        "model_sha256": "0" * 64,
        "tugas": "klasifikasi",
        "label": D1_LABELS[idx],
        "label_idx": idx,
        "skor": scores,
        "nilai": None,
        "nilai_satuan": None,
        "latensi_inferensi_us": 4200,
        "sumber_cuplikan": f"D1:day-1-morning:exp{100 + seq}",
    }
    telemetry_health = {
        **build_common(device_id, seq * 10 + 3, mode="replay"),
        "heap_bebas_byte": 215040,
        "rssi_dbm": -58,
        "reconnect_count": 0,
        "publish_gagal_count": 0,
        "reset_reason": "POWERON",
        "slot_aktif": "A",
    }
    return [
        (f"{prefix}/state/online", 1, True, state_online),
        (f"{prefix}/telemetry/inference", 1, False, telemetry_inference),
        (f"{prefix}/telemetry/health", 1, False, telemetry_health),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Penerbit tiruan 5A (synthetic=true) Kontrak MQTT v1.0")
    parser.add_argument("--count", type=int, default=1, help="Jumlah siklus pesan sintetis")
    parser.add_argument("--dry-run", action="store_true", help="Cetak muatan JSON tanpa mengirim ke broker")
    args = parser.parse_args()

    cfg = load_env()
    tenant = cfg.get("TENANT_ID", "g01")
    device_id = cfg.get("DEVICE_ID", "g01-b01")

    if args.dry_run:
        for seq in range(1, args.count + 1):
            for topic, qos, retain, payload in build_sample_messages(tenant, device_id, seq):
                raw = json.dumps(payload, ensure_ascii=False)
                assert len(raw.encode("utf-8")) <= 4096, "Muatan melebihi 4096 byte"
                assert payload["synthetic"] is True, "Penanda synthetic WAJIB true"
                print(f"[DRY-RUN] topic={topic} qos={qos} retain={retain} bytes={len(raw)}")
                print(raw)
        return

    try:
        import paho.mqtt.client as mqtt
    except ImportError as exc:
        raise SystemExit(
            "paho-mqtt belum terpasang. Jalankan: pip install paho-mqtt (atau gunakan --dry-run)."
        ) from exc

    parsed = urlparse(cfg.get("MQTT_URL", "mqtt://iotrust.duckdns.org:1883"))
    host = parsed.hostname or "iotrust.duckdns.org"
    port = parsed.port or 1883
    user = cfg.get("MQTT_USER", "")
    password = cfg.get("MQTT_PASS", "")
    if not user or not password:
        raise SystemExit("MQTT_USER / MQTT_PASS kosong di .env.")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{device_id}-stub")
    client.username_pw_set(user, password)
    client.connect(host, port, keepalive=30)
    client.loop_start()
    try:
        for seq in range(1, args.count + 1):
            for topic, qos, retain, payload in build_sample_messages(tenant, device_id, seq):
                raw = json.dumps(payload, ensure_ascii=False)
                info = client.publish(topic, raw, qos=qos, retain=retain)
                info.wait_for_publish(timeout=5)
                print(f"[PUBLISHED] topic={topic} qos={qos} bytes={len(raw)}")
            time.sleep(0.5)
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
