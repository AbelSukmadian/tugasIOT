"""Stage 1 & 2 Automated Report: PostgreSQL Query & Aggregation to .dat files.

Usage:
  python3 tools/agregasi.py --awal 2026-12-01 --akhir 2026-12-31 --keluar dat/
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import psycopg2

GAS_META = [
    {"idx": 0, "key": "etanol",       "name": "Ethanol",      "formula": "C2H5OH"},
    {"idx": 1, "key": "etilena",      "name": "Ethylene",     "formula": "C2H4"},
    {"idx": 2, "key": "amonia",       "name": "Ammonia",      "formula": "NH3"},
    {"idx": 3, "key": "asetaldehida", "name": "Acetaldehyde", "formula": "CH3CHO"},
    {"idx": 4, "key": "aseton",       "name": "Acetone",      "formula": "C3H6O"},
    {"idx": 5, "key": "toluena",      "name": "Toluene",      "formula": "C7H8"},
]


def fmt_utc(dt) -> str:
    if dt is None:
        return "--"
    return dt.strftime("%Y-%m-%d %H:%M:%SZ")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--awal", required=True)
    p.add_argument("--akhir", required=True)
    p.add_argument("--keluar", required=True)
    args = p.parse_args()

    out_dir = Path(args.keluar)
    out_dir.mkdir(parents=True, exist_ok=True)

    db_url = os.environ["DATABASE_URL"]
    conn = psycopg2.connect(db_url)
    cur = conn.cursor()

    params = {"awal": args.awal, "akhir": args.akhir}

    # 1. Ingestion counters
    cur.execute(
        """SELECT bucket_hour, device_id, diterima, ditolak, duplikat
           FROM ingestion_counters
           WHERE bucket_hour >= %(awal)s::timestamptz AND bucket_hour < %(akhir)s::timestamptz + interval '1 day'
           ORDER BY bucket_hour ASC, device_id ASC""",
        params,
    )
    counters = cur.fetchall()
    tot_acc = sum(int(r[2]) for r in counters)
    tot_rej = sum(int(r[3]) for r in counters)
    tot_dup = sum(int(r[4]) for r in counters)

    # 2. Dead Letter Queue (DLQ) reasons
    cur.execute(
        """SELECT alasan, COUNT(*) FROM dead_letters
           WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
           GROUP BY alasan ORDER BY COUNT(*) DESC""",
        params,
    )
    dlq_reasons = {str(r[0]): int(r[1]) for r in cur.fetchall()}

    # 3. Valid real telemetry (synthetic=FALSE & di_luar_rentang=FALSE)
    cur.execute(
        """SELECT device_id, ts_device, ts_received, ts_sync, mode, label, label_idx,
                  skor, latensi_inferensi_us, fw_version, sumber_cuplikan
           FROM telemetry_inference
           WHERE synthetic = FALSE AND di_luar_rentang = FALSE
             AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
           ORDER BY ts_received ASC""",
        params,
    )
    real_rows = cur.fetchall()

    # 4. Excluded rows count (synthetic=TRUE or di_luar_rentang=TRUE)
    cur.execute(
        """SELECT COUNT(*) FROM telemetry_inference
           WHERE (synthetic = TRUE OR di_luar_rentang = TRUE)
             AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'""",
        params,
    )
    baris_dikecualikan = int(cur.fetchone()[0])

    # 5. Registered edge devices (D1 & D2)
    cur.execute(
        """SELECT device_id, tenant, status, alasan, slot_aktif, fw_version, mode, last_seen_utc
           FROM device_states ORDER BY device_id ASC"""
    )
    device_rows = [
        {
            "device_id": str(r[0]),
            "tenant": str(r[1]),
            "status": str(r[2]),
            "alasan": str(r[3]),
            "slot_aktif": str(r[4]),
            "fw_version": str(r[5]),
            "mode": str(r[6]),
            "last_seen_utc": fmt_utc(r[7]),
        }
        for r in cur.fetchall()
    ]

    # 6. OTA Campaigns from canonical ota_campaigns table (D4)
    cur.execute(
        """SELECT campaign_id, device_id, fw_version, state_terakhir, alasan_terakhir,
                  chunk_diterima, chunk_total, started_at, updated_at
           FROM ota_campaigns
           WHERE started_at >= %(awal)s::timestamptz AND started_at < %(akhir)s::timestamptz + interval '1 day'
           ORDER BY started_at DESC""",
        params,
    )
    ota_camp_rows = []
    for r in cur.fetchall():
        dur_s = max(0, int((r[8] - r[7]).total_seconds())) if (r[7] and r[8]) else 0
        ota_camp_rows.append(
            {
                "campaign_id": str(r[0]),
                "device_id": str(r[1]),
                "fw_version": str(r[2]),
                "state": str(r[3]),
                "alasan": str(r[4]) if r[4] else "",
                "chunk_diterima": int(r[5]),
                "chunk_total": int(r[6]),
                "duration_s": dur_s,
                "updated_utc": fmt_utc(r[8]),
            }
        )

    # 7. Active & historical alarms (D6)
    cur.execute(
        """SELECT ts_received, device_id, tingkat, jenis, nilai_pemicu, ambang, pesan
           FROM events_alarm
           WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
           ORDER BY id DESC LIMIT 10""",
        params,
    )
    alarm_rows = [
        {
            "ts_utc": fmt_utc(r[0]),
            "device_id": str(r[1]),
            "severity": str(r[2]),
            "kind": str(r[3]),
            "value": float(r[4]) if r[4] is not None else 0.0,
            "threshold": float(r[5]) if r[5] is not None else 0.0,
            "message": str(r[6] or ""),
        }
        for r in cur.fetchall()
    ]
    conn.close()

    # Compute on-device inference latency (us & ms), end-to-end latency (ms), and per-gas breakdown
    infer_lat_us: list[float] = []
    e2e_lat_ms: list[float] = []

    gas_stats = {
        g["key"]: {
            "idx": g["idx"],
            "name": g["name"],
            "formula": g["formula"],
            "count": 0,
            "win_conf_sum": 0.0,
            "class_prob_sum": 0.0,
            "class_prob_n": 0,
            "lat_us_sum": 0.0,
            "last_seen_utc": "--",
        }
        for g in GAS_META
    }

    for r in real_rows:
        # r: 0 device_id, 1 ts_device, 2 ts_received, 3 ts_sync, 4 mode, 5 label,
        #    6 label_idx, 7 skor, 8 latensi_inferensi_us, 9 fw_version, 10 sumber_cuplikan
        lat_us = float(r[8]) if r[8] is not None else 0.0
        infer_lat_us.append(lat_us)

        if r[3] and r[1] and r[2]:
            diff_ms = max(0.0, (r[2] - r[1]).total_seconds() * 1000.0)
            e2e_lat_ms.append(diff_ms)

        skor = list(r[7]) if isinstance(r[7], (list, tuple)) else []
        for g in GAS_META:
            if len(skor) > g["idx"] and skor[g["idx"]] is not None:
                gas_stats[g["key"]]["class_prob_sum"] += float(skor[g["idx"]]) * 100.0
                gas_stats[g["key"]]["class_prob_n"] += 1

        lbl_key = str(r[5] or "").lower()
        if lbl_key in gas_stats:
            gs = gas_stats[lbl_key]
            gs["count"] += 1
            win_c = max((float(x) for x in skor), default=0.0) * 100.0 if skor else 0.0
            gs["win_conf_sum"] += win_c
            gs["lat_us_sum"] += lat_us
            gs["last_seen_utc"] = fmt_utc(r[2])

    total_real = len(real_rows)
    gas_breakdown = []
    for g in GAS_META:
        gs = gas_stats[g["key"]]
        cnt = gs["count"]
        share = (cnt / total_real * 100.0) if total_real > 0 else 0.0
        mean_win_conf = (gs["win_conf_sum"] / cnt) if cnt > 0 else 0.0
        mean_class_prob = (gs["class_prob_sum"] / gs["class_prob_n"]) if gs["class_prob_n"] > 0 else 0.0
        mean_lat_ms = (gs["lat_us_sum"] / cnt / 1000.0) if cnt > 0 else 0.0
        gas_breakdown.append(
            {
                "idx": g["idx"],
                "key": g["key"],
                "name": g["name"],
                "formula": g["formula"],
                "count": cnt,
                "share_pct": round(share, 2),
                "mean_win_conf_pct": round(mean_win_conf, 2),
                "mean_class_prob_pct": round(mean_class_prob, 2),
                "mean_latency_ms": round(mean_lat_ms, 3),
                "last_seen_utc": gs["last_seen_utc"],
            }
        )

    # Latest 15 telemetry history rows (most recent first)
    recent_history = []
    for r in reversed(real_rows[-15:]):
        skor = list(r[7]) if isinstance(r[7], (list, tuple)) else []
        win_c = max((float(x) for x in skor), default=0.0) * 100.0 if skor else 0.0
        recent_history.append(
            {
                "ts_utc": fmt_utc(r[2]),
                "device_id": str(r[0]),
                "label_key": str(r[5] or ""),
                "confidence_pct": round(win_c, 1),
                "latency_us": int(r[8] or 0),
                "latency_ms": round(float(r[8] or 0) / 1000.0, 2),
                "fw_version": str(r[9] or "--"),
                "mode": str(r[4] or "replay"),
                "source": str(r[10] or "--").replace(":baris", ":row"),
            }
        )

    # 1) Write dat/latensi_cdf.dat using on-device TinyML inference latency in microseconds (us)
    infer_us_sorted = sorted(infer_lat_us)
    e2e_ms_sorted = sorted(e2e_lat_ms)
    with (out_dir / "latensi_cdf.dat").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# inference_latency_us cumulative_probability\n")
        if infer_us_sorted:
            n = len(infer_us_sorted)
            for idx, val in enumerate(infer_us_sorted, 1):
                f.write(f"{val:.2f} {idx / n:.6f}\n")
        else:
            f.write("0.00 0.000000\n1.00 1.000000\n")

    # 2) Write dat/gas_distribution.dat for the 6-gas Gnuplot bar chart
    with (out_dir / "gas_distribution.dat").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# idx gas_name count share_pct mean_win_conf_pct mean_class_prob_pct\n")
        for gb in gas_breakdown:
            f.write(
                f"{gb['idx']} {gb['name']} {gb['count']} "
                f"{gb['share_pct']:.2f} {gb['mean_win_conf_pct']:.2f} {gb['mean_class_prob_pct']:.2f}\n"
            )

    # 3) Write dat/penerimaan.dat
    with (out_dir / "penerimaan.dat").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# idx accepted rejected duplicate\n")
        if counters:
            for idx, r in enumerate(counters, 1):
                f.write(f"{idx} {int(r[2])} {int(r[3])} {int(r[4])}\n")
        else:
            f.write("1 0 0 0\n")

    ota_confirmed = sum(1 for c in ota_camp_rows if c["state"] == "CONFIRMED")
    ota_rollback = sum(1 for c in ota_camp_rows if c["state"] == "ROLLED_BACK")
    ota_failed = sum(1 for c in ota_camp_rows if c["state"] == "FAILED")

    summary = {
        "periode_awal": args.awal,
        "periode_akhir": args.akhir,
        "jumlah_perangkat": len(device_rows),
        "devices": device_rows,
        "baris_dipakai": total_real,
        "baris_dikecualikan": baris_dikecualikan,
        "pesan_diterima": tot_acc,
        "pesan_ditolak": tot_rej,
        "pesan_duplikat": tot_dup,
        "dlq_alasan": dlq_reasons,
        "infer_lat_us_sorted": infer_us_sorted,
        "latensi_ms_sorted": [round(x / 1000.0, 4) for x in infer_us_sorted],
        "e2e_lat_ms_sorted": e2e_ms_sorted,
        "sebaran_label": {gb["name"]: gb["count"] for gb in gas_breakdown},
        "gas_breakdown": gas_breakdown,
        "recent_history": recent_history,
        "alarms": alarm_rows,
        "ota_campaigns": ota_camp_rows[:12],
        "ota_total_kampanye": len(ota_camp_rows),
        "ota_berhasil": ota_confirmed,
        "ota_rollback": ota_rollback,
        "ota_gagal": ota_failed,
    }
    (out_dir / "agregasi_raw.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        f"OK aggregation: valid={total_real}, excluded={baris_dikecualikan}, "
        f"accepted={tot_acc}, rejected={tot_rej}, duplicate={tot_dup}, ota={len(ota_camp_rows)}"
    )


if __name__ == "__main__":
    main()
