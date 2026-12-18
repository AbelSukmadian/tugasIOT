"""Tahap 3 Laporan Otomatis: Perhitungan 6 Kelompok Statistik (Tabel 12.1) -> hasil/stat.json."""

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

    lats = [float(x) for x in raw["latensi_ms_sorted"]]
    lat_med = percentile(lats, 50.0)
    lat_p95 = percentile(lats, 95.0)
    lat_max = float(lats[-1]) if lats else 0.0

    stat = {
        "versi_pembangkit": "1.0.0",
        "periode_awal": raw["periode_awal"],
        "periode_akhir": raw["periode_akhir"],
        "jumlah_perangkat": int(raw["jumlah_perangkat"]),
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
            "catatan": "Ketersediaan penuh 30 menit menanti sesi integrasi papan fisik I2 [PERLU VERIFIKASI].",
        },
        "sebaran_hasil_inferensi": raw["sebaran_label"],
        "kelatenan_ms": {
            "n": len(lats),
            "median": round(lat_med, 3),
            "p95": round(lat_p95, 3),
            "maksimum": round(lat_max, 3),
        },
        "kampanye_ota": {
            "total": int(raw["ota_total_kampanye"]),
            "berhasil": int(raw["ota_berhasil"]),
            "rollback": int(raw["ota_rollback"]),
            "gagal": int(raw["ota_gagal"]),
        },
        "pembandingan_antarperangkat": {
            "status": "Belum dilakukan (baru 1 perangkat terdaftar g01-b01; syarat uji >= 2 perangkat).",
            "jumlah_pembandingan": 0,
        },
    }

    out_path = Path(args.keluar)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(stat, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(f"OK statistik -> {out_path}")


if __name__ == "__main__":
    main()
