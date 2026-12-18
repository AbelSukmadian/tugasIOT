"""Tahap 1 & 2 Laporan Otomatis: Kueri PostgreSQL & Agregasi ke berkas .dat.

Pemakaian:
  python3 tools/agregasi.py --awal 2026-12-01 --akhir 2026-12-31 --keluar dat/
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

import psycopg2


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

    # 1. Kesehatan penerimaan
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

    # 2. Alasan penolakan (DLQ)
    cur.execute(
        """SELECT alasan, COUNT(*) FROM dead_letters
           WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
           GROUP BY alasan ORDER BY COUNT(*) DESC""",
        params,
    )
    dlq_reasons = {str(r[0]): int(r[1]) for r in cur.fetchall()}

    # 3. Telemetri nyata (saring synthetic=FALSE & di_luar_rentang=FALSE)
    cur.execute(
        """SELECT device_id, ts_device, ts_received, ts_sync, mode, label, latensi_inferensi_us
           FROM telemetry_inference
           WHERE synthetic = FALSE AND di_luar_rentang = FALSE
             AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
           ORDER BY ts_received ASC""",
        params,
    )
    real_rows = cur.fetchall()

    # 4. Jumlah baris dikecualikan (synthetic=TRUE atau di_luar_rentang=TRUE)
    cur.execute(
        """SELECT COUNT(*) FROM telemetry_inference
           WHERE (synthetic = TRUE OR di_luar_rentang = TRUE)
             AND ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'""",
        params,
    )
    baris_dikecualikan = int(cur.fetchone()[0])

    # 5. Perangkat terdaftar
    cur.execute("SELECT device_id, status, alasan, fw_version FROM device_states ORDER BY device_id ASC")
    devices = cur.fetchall()

    # 6. Kampanye OTA (riwayat status dari ota_status_log)
    cur.execute(
        """SELECT campaign_id, state, alasan FROM ota_status_log
           WHERE ts_received >= %(awal)s::timestamptz AND ts_received < %(akhir)s::timestamptz + interval '1 day'
           ORDER BY ts_received ASC""",
        params,
    )
    ota_logs = cur.fetchall()
    conn.close()

    # Hitung kelatenan ujung-ke-ujung (ms) dari baris nyata yang ts_sync=True
    latencies_ms = []
    label_counts = Counter()
    for r in real_rows:
        if r[5]:
            label_counts[str(r[5])] += 1
        if r[3] and r[1] and r[2]:
            diff_ms = max(0.0, (r[2] - r[1]).total_seconds() * 1000.0)
            latencies_ms.append(diff_ms)
        else:
            latencies_ms.append(float(r[6]) / 1000.0)

    # Tulis dat/latensi_cdf.dat (CDF empiris dihitung di tahap agregasi/statistik, bukan di gnuplot!)
    lat_sorted = sorted(latencies_ms)
    with (out_dir / "latensi_cdf.dat").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# latensi_ms proporsi_kumulatif\n")
        if lat_sorted:
            n = len(lat_sorted)
            for idx, val in enumerate(lat_sorted, 1):
                f.write(f"{val:.4f} {idx / n:.6f}\n")
        else:
            # Belum ada baris non-sintetis pada periode ini; tulis titik nol agar gnuplot tetap bersih
            f.write("0.0000 0.000000\n1.0000 1.000000\n")

    # Tulis dat/penerimaan.dat
    with (out_dir / "penerimaan.dat").open("w", encoding="utf-8", newline="\n") as f:
        f.write("# idx diterima ditolak duplikat\n")
        if counters:
            for idx, r in enumerate(counters, 1):
                f.write(f"{idx} {int(r[2])} {int(r[3])} {int(r[4])}\n")
        else:
            f.write("1 0 0 0\n")

    # Simpan ringkasan mentah untuk statistik.py
    ota_by_camp: dict[str, set[str]] = {}
    for camp, st, _ in ota_logs:
        ota_by_camp.setdefault(str(camp), set()).add(str(st))

    summary = {
        "periode_awal": args.awal,
        "periode_akhir": args.akhir,
        "jumlah_perangkat": len(devices),
        "baris_dipakai": len(real_rows),
        "baris_dikecualikan": baris_dikecualikan,
        "pesan_diterima": tot_acc,
        "pesan_ditolak": tot_rej,
        "pesan_duplikat": tot_dup,
        "dlq_alasan": dlq_reasons,
        "latensi_ms_sorted": lat_sorted,
        "sebaran_label": dict(label_counts),
        "ota_total_kampanye": len(ota_by_camp),
        "ota_berhasil": sum(1 for sts in ota_by_camp.values() if "CONFIRMED" in sts and "ROLLED_BACK" not in sts),
        "ota_rollback": sum(1 for sts in ota_by_camp.values() if "ROLLED_BACK" in sts),
        "ota_gagal": sum(1 for sts in ota_by_camp.values() if "FAILED" in sts),
    }
    (out_dir / "agregasi_raw.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"OK agregasi: dipakai={len(real_rows)}, dikecualikan={baris_dikecualikan}, diterima={tot_acc}, ditolak={tot_rej}, duplikat={tot_dup}")


if __name__ == "__main__":
    main()
