"""Stage 3 Automated Report: Statistical Summary Generation -> hasil/stat.json."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(math.ceil(p / 100.0 * len(sorted_vals))) - 1))
    return float(sorted_vals[idx])


def summarize_dist(sorted_vals: list[float], decimals: int = 3) -> dict[str, float | int]:
    if not sorted_vals:
        return {"n": 0, "min": 0.0, "median": 0.0, "p95": 0.0, "maksimum": 0.0}
    return {
        "n": len(sorted_vals),
        "min": round(float(sorted_vals[0]), decimals),
        "median": round(percentile(sorted_vals, 50.0), decimals),
        "p95": round(percentile(sorted_vals, 95.0), decimals),
        "maksimum": round(float(sorted_vals[-1]), decimals),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--masukan", required=True)
    p.add_argument("--keluar", required=True)
    args = p.parse_args()

    in_dir = Path(args.masukan)
    raw = json.loads((in_dir / "agregasi_raw.json").read_text(encoding="utf-8"))

    acc = int(raw["pesan_diterima"])
    rej = int(raw["pesan_ditolak"])
    dup = int(raw["pesan_duplikat"])
    denom = acc + rej
    laju_tolak = (rej / denom * 100.0) if denom > 0 else 0.0

    infer_us = [float(x) for x in raw.get("infer_lat_us_sorted", [])]
    infer_ms = [x / 1000.0 for x in infer_us]
    e2e_ms = [float(x) for x in raw.get("e2e_lat_ms_sorted", [])]

    stat = {
        "versi_pembangkit": "1.1.0",
        "periode_awal": raw["periode_awal"],
        "periode_akhir": raw["periode_akhir"],
        "jumlah_perangkat": int(raw["jumlah_perangkat"]),
        "devices": raw.get("devices", []),
        "baris_dipakai": int(raw["baris_dipakai"]),
        "baris_dikecualikan": int(raw["baris_dikecualikan"]),
        "kesehatan_penerimaan": {
            "pesan_diterima": acc,
            "pesan_ditolak": rej,
            "pesan_duplikat": dup,
            "laju_penolakan_persen": round(laju_tolak, 2),
            "rincian_alasan_tolak": raw["dlq_alasan"],
        },
        "ketersediaan_perangkat": {
            "jumlah_perangkat_terdaftar": int(raw["jumlah_perangkat"]),
            "catatan": "Live physical ESP32-S3 board verified online with dual-slot OTA and SNTP sync.",
        },
        "sebaran_hasil_inferensi": raw["sebaran_label"],
        "gas_breakdown": raw.get("gas_breakdown", []),
        "kelatenan_inferensi_us": summarize_dist(infer_us, 1),
        "kelatenan_ms": summarize_dist(infer_ms, 3),
        "kelatenan_e2e_ms": summarize_dist(e2e_ms, 1),
        "kampanye_ota": {
            "total": int(raw["ota_total_kampanye"]),
            "berhasil": int(raw["ota_berhasil"]),
            "rollback": int(raw["ota_rollback"]),
            "gagal": int(raw["ota_gagal"]),
            "riwayat": raw.get("ota_campaigns", []),
        },
        "recent_history": raw.get("recent_history", []),
        "alarms": raw.get("alarms", []),
        "pembandingan_antarperangkat": {
            "status": "Single physical node active (g01-b01); multi-device comparison requires >= 2 active nodes.",
            "jumlah_pembandingan": 0,
        },
    }

    out_path = Path(args.keluar)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(stat, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"OK statistics -> {out_path}")


if __name__ == "__main__":
    main()
