"""Pengujian M5: T-MQTT-04 (Deduplikasi QoS 1 dengan sesi sengaja diputus) + T-MQTT-03 (3 keadaan state/online) + Alarm (D6).

Menghasilkan bukti:
  - hasil/bukti_dedup.log
"""

from __future__ import annotations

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
OUT_LOG = ROOT / "hasil" / "bukti_dedup.log"


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def get_json(path: str):
    with urlopen(f"{API_BASE}{path}", timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_inf_payload(dev: str, msg_id: str, idx: int) -> str:
    scores = [0.0] * 12
    scores[idx % 12] = 0.94
    scores[(idx + 1) % 12] = 0.06
    return json.dumps({
        "schema_version": "1.0",
        "device_id": dev,
        "msg_id": msg_id,
        "ts": utc_now(),
        "ts_sync": True,
        "uptime_ms": 10000 + idx * 1000,
        "fw_version": "1.0.0",
        "mode": "replay",
        "synthetic": True,
        "model_id": "P1-D1-v1",
        "model_sha256": "21662659b038aecb8f108f112f82dfd61b164c0378b14f7943f3222c1a821574",
        "tugas": "klasifikasi",
        "label": "air",
        "label_idx": 8,
        "skor": scores,
        "nilai": None,
        "nilai_satuan": None,
        "latensi_inferensi_us": 1350 + idx * 10,
        "sumber_cuplikan": f"D1:dedup-test:{idx}",
    })


def main() -> None:
    cfg = load_env()
    parsed = urlparse(cfg["MQTT_URL"])
    host = parsed.hostname or "iotrust.duckdns.org"
    port = parsed.port or 1883
    tenant = cfg.get("TENANT_ID", "g01")
    dev = cfg.get("DEVICE_ID", "g01-b01")
    prefix = f"iot5/{tenant}/{dev}"

    run_tag = f"dedup-{int(time.time())}"
    before_stats = get_json("/api/v1/ingestion/stats")["total"]
    lines: list[str] = [
        f"=== BUKTI UJI T-MQTT-04 (DEDUPLIKASI QOS 1) & T-MQTT-03 ===",
        f"Waktu UTC : {utc_now()}",
        f"Run tag   : {run_tag}",
        f"Counter sebelum uji: {before_stats}",
    ]

    # Sesi 1: Terbitkan state/online (boot) + 5 pesan unik (0..4) + 1 alarm, lalu PUTUS SESI
    c1 = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{dev}-dedup-s1")
    c1.username_pw_set(cfg["MQTT_USER"], cfg["MQTT_PASS"])
    c1.connect(host, port, keepalive=30)
    c1.loop_start()

    state_boot = json.dumps({
        "schema_version": "1.0", "device_id": dev, "msg_id": f"{dev}-{run_tag}-st1",
        "ts": utc_now(), "ts_sync": True, "uptime_ms": 1000, "fw_version": "1.0.0",
        "mode": "replay", "synthetic": True, "status": "online", "alasan": "boot", "slot_aktif": "A"
    })
    c1.publish(f"{prefix}/state/online", state_boot, qos=1, retain=True).wait_for_publish(5)

    alarm_msg = json.dumps({
        "schema_version": "1.0", "device_id": dev, "msg_id": f"{dev}-{run_tag}-al1",
        "ts": utc_now(), "ts_sync": True, "uptime_ms": 1500, "fw_version": "1.0.0",
        "mode": "replay", "synthetic": True, "jenis": "latensi_tinggi", "tingkat": "peringatan",
        "nilai_pemicu": 18.5, "ambang": 15.0, "pesan": "Uji alarm M5 sintetik"
    })
    c1.publish(f"{prefix}/event/alarm", alarm_msg, qos=1).wait_for_publish(5)

    unique_ids = [f"{dev}-{run_tag}-{i:03d}" for i in range(10)]
    sent_total = 0
    for i in range(5):
        c1.publish(f"{prefix}/telemetry/inference", make_inf_payload(dev, unique_ids[i], i), qos=1).wait_for_publish(5)
        sent_total += 1
    lines.append(f"Sesi 1: mengirim 5 pesan unik (idx 0..4), lalu memutus koneksi MQTT secara sengaja.")
    c1.loop_stop()
    c1.disconnect()
    time.sleep(1.0)

    # Sesi 2: Reconnect, kirim ULANG 5 pesan duplikat (idx 0..4) + 5 pesan baru (idx 5..9)
    c2 = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{dev}-dedup-s2")
    c2.username_pw_set(cfg["MQTT_USER"], cfg["MQTT_PASS"])
    c2.connect(host, port, keepalive=30)
    c2.loop_start()
    for i in range(5):
        c2.publish(f"{prefix}/telemetry/inference", make_inf_payload(dev, unique_ids[i], i), qos=1).wait_for_publish(5)
        sent_total += 1
    for i in range(5, 10):
        c2.publish(f"{prefix}/telemetry/inference", make_inf_payload(dev, unique_ids[i], i), qos=1).wait_for_publish(5)
        sent_total += 1
    lines.append(f"Sesi 2: mengirim ulang 5 duplikat (idx 0..4) + 5 pesan baru (idx 5..9). Total publish inference = {sent_total}, unik = 10.")
    c2.loop_stop()
    c2.disconnect()
    time.sleep(1.5)

    # Verifikasi dari basis data via API 5C
    after_stats = get_json("/api/v1/ingestion/stats")["total"]
    tel_rows = get_json("/api/v1/telemetry?include_synthetic=true&limit=200&hours=1")
    matched = [r for r in tel_rows if r["msg_id"].startswith(f"{dev}-{run_tag}-")]

    delta_dup = after_stats["duplikat"] - before_stats["duplikat"]
    passed = (len(matched) == 10) and (delta_dup == 5)

    lines.extend([
        f"Counter sesudah uji: {after_stats}",
        f"Delta duplikat tercatat DB : {delta_dup} (diharapkan: 5)",
        f"Jumlah baris tersimpan utk run ini: {len(matched)} (diharapkan: 10 dari {sent_total} publish)",
        f"STATUS T-MQTT-04: {'LULUS' if passed else 'GAGAL'}",
    ])

    OUT_LOG.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
