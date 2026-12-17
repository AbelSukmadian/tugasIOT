"""Pengujian otomatis Ingestion 5C (Milestone M3: T-ING-01 s/d T-ING-05 + V7 Deduplikasi).

Mengirim pesan uji ke broker MQTT (menggunakan akun g01-b01 dari .env):
  - T-ING-01: Bukan JSON sah (json_tidak_sah)
  - T-ING-02: schema_version tidak dikenal (versi_tidak_dikenal)
  - T-ING-03: Medan wajib hilang (medan_hilang:msg_id)
  - T-ING-04: device_id muatan != topik (id_tidak_cocok)
  - T-ING-05: Muatan > 4096 byte (terlalu_besar)
  - VALID + DUPLIKAT (V7): 1 pesan sintetis sah dikirim 2x dengan msg_id sama

Lalu mengambil bukti dari API VM dan menulis:
  - hasil/surat_mati_contoh.csv
  - hasil/penghitung_penerimaan.csv
"""

from __future__ import annotations

import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

import paho.mqtt.client as mqtt

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
API_BASE = "https://iotrust.duckdns.org"


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main() -> None:
    cfg = load_env()
    parsed = urlparse(cfg["MQTT_URL"])
    host = parsed.hostname or "iotrust.duckdns.org"
    port = parsed.port or 1883
    tenant = cfg.get("TENANT_ID", "g01")
    dev = cfg.get("DEVICE_ID", "g01-b01")
    topic = f"iot5/{tenant}/{dev}/telemetry/inference"

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{dev}-m3-test")
    client.username_pw_set(cfg["MQTT_USER"], cfg["MQTT_PASS"])
    client.connect(host, port, keepalive=30)
    client.loop_start()

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    epoch = int(time.time())

    valid_payload = {
        "schema_version": "1.0",
        "device_id": dev,
        "msg_id": f"{dev}-m3test-{epoch}-001",
        "ts": now_iso,
        "ts_sync": True,
        "uptime_ms": 1000,
        "fw_version": "0.14.0-test",
        "mode": "replay",
        "synthetic": True,
        "model_id": "P1-D1-test",
        "model_sha256": "0" * 64,
        "tugas": "klasifikasi",
        "label": "air",
        "label_idx": 8,
        "skor": [0.0] * 8 + [1.0] + [0.0] * 3,
        "nilai": None,
        "nilai_satuan": None,
        "latensi_inferensi_us": 1200,
        "sumber_cuplikan": "D1:test:0",
    }

    tests = [
        ("T-ING-01 json_tidak_sah", "{ini bukan json sah"),
        ("T-ING-02 versi_tidak_dikenal", json.dumps({**valid_payload, "schema_version": "9.9"})),
        ("T-ING-03 medan_hilang", json.dumps({k: v for k, v in valid_payload.items() if k != "msg_id"})),
        ("T-ING-04 id_tidak_cocok", json.dumps({**valid_payload, "device_id": "other-dev"})),
        ("T-ING-05 terlalu_besar", json.dumps({**valid_payload, "sumber_cuplikan": "X" * 4500})),
        ("VALID #1", json.dumps(valid_payload)),
        ("DUPLIKAT #2 (V7)", json.dumps(valid_payload)),
    ]

    try:
        for label, body in tests:
            info = client.publish(topic, body, qos=1)
            info.wait_for_publish(timeout=5)
            print(f"[SENT] {label} ({len(body.encode('utf-8'))} bytes)")
            time.sleep(0.3)
    finally:
        time.sleep(1.5)
        client.loop_stop()
        client.disconnect()

    # Ambil hasil dari API 5C di Azure VM
    with urlopen(f"{API_BASE}/api/v1/dead-letters", timeout=10) as resp:
        dl_rows = json.loads(resp.read().decode("utf-8"))
    with urlopen(f"{API_BASE}/api/v1/ingestion/stats", timeout=10) as resp:
        stats = json.loads(resp.read().decode("utf-8"))

    hasil_dir = ROOT / "hasil"
    hasil_dir.mkdir(exist_ok=True)

    with (hasil_dir / "surat_mati_contoh.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "ts_received", "topic", "alasan", "expected_schema_ver", "raw_payload"])
        for r in dl_rows[:20]:
            w.writerow([r["id"], r["ts_received"], r["topic"], r["alasan"], r["expected_schema_ver"], r["raw_payload"][:200]])

    with (hasil_dir / "penghitung_penerimaan.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bucket_hour", "device_id", "diterima", "ditolak", "duplikat"])
        for r in stats["per_jam"]:
            w.writerow([r["bucket_hour"], r["device_id"], r["diterima"], r["ditolak"], r["duplikat"]])

    alasan_set = {r["alasan"] for r in dl_rows}
    print("Alasan penolakan tercatat di DLQ:", sorted(alasan_set))
    print("Total penghitung penerimaan:", stats["total"])


if __name__ == "__main__":
    main()
