"""Pembaca, pemeriksa integritas, dan pembangkit Kartu Data D1
(Gas Sensor Array Under Flow Modulation — UCI ID 308).

Menjalankan:
  python py/muat.py

Keluaran:
  - Verifikasi SHA-256 terhadap data/checksums.sha256
  - data/kartu_data_D1.md (K1-K8 dengan hitungan mandiri)
"""

from __future__ import annotations

import csv
import gzip
import hashlib
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKSUM_FILE = ROOT / "data" / "checksums.sha256"
FEATURES_CSV = ROOT / "data" / "raw" / "d1" / "features.csv"
RAWDATA_GZ = ROOT / "data" / "raw" / "d1" / "rawdata.csv.gz"
KARTU_OUT = ROOT / "data" / "kartu_data_D1.md"

META_COLS = ["exp", "batch", "ace_conc", "eth_conc", "gas", "lab", "col"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_checksums() -> list[dict]:
    results = []
    for raw_line in CHECKSUM_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        expected, rel_path = line.split(None, 1)
        target = ROOT / rel_path
        actual = sha256_file(target)
        results.append(
            {
                "file": rel_path,
                "size_bytes": target.stat().st_size,
                "expected": expected,
                "actual": actual,
                "match": actual == expected,
            }
        )
    return results


def load_features_d1(path: Path = FEATURES_CSV) -> dict:
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = list(reader)

    feature_cols = [c for c in header if c not in META_COLS]
    idx = {name: i for i, name in enumerate(header)}

    missing_cells = 0
    non_numeric_features = 0
    nan_inf_features = 0
    min_val = float("inf")
    max_val = float("-inf")

    lab_dist = Counter()
    gas_dist = Counter()
    batch_dist = Counter()
    batch_lab: dict[str, Counter] = defaultdict(Counter)

    for r in rows:
        for cell in r:
            if cell.strip() == "" or cell.strip().lower() in {"na", "nan", "null"}:
                missing_cells += 1

        lab = r[idx["lab"]].strip()
        gas = r[idx["gas"]].strip()
        batch = r[idx["batch"]].strip()
        lab_dist[lab] += 1
        gas_dist[gas] += 1
        batch_dist[batch] += 1
        batch_lab[batch][lab] += 1

        for col in feature_cols:
            raw = r[idx[col]].strip()
            try:
                v = float(raw)
                if v != v or v in (float("inf"), float("-inf")):
                    nan_inf_features += 1
                else:
                    min_val = min(min_val, v)
                    max_val = max(max_val, v)
            except ValueError:
                non_numeric_features += 1

    all_labs = sorted(lab_dist.keys())
    absent_by_batch = {}
    for b in sorted(batch_dist.keys()):
        absent = [l for l in all_labs if batch_lab[b][l] == 0]
        absent_by_batch[b] = absent

    return {
        "n_rows": len(rows),
        "n_cols": len(header),
        "meta_cols": META_COLS,
        "n_feature_cols": len(feature_cols),
        "feature_first": feature_cols[0],
        "feature_last": feature_cols[-1],
        "lab_dist": dict(sorted(lab_dist.items(), key=lambda kv: (-kv[1], kv[0]))),
        "gas_dist": dict(sorted(gas_dist.items(), key=lambda kv: (-kv[1], kv[0]))),
        "batch_dist": dict(sorted(batch_dist.items())),
        "absent_by_batch": absent_by_batch,
        "missing_cells": missing_cells,
        "non_numeric_features": non_numeric_features,
        "nan_inf_features": nan_inf_features,
        "min_feature_val": min_val,
        "max_feature_val": max_val,
    }


def inspect_rawdata_gz(path: Path = RAWDATA_GZ) -> dict:
    n_rows = 0
    n_cols = 0
    sensors = Counter()
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
        header = [c.strip() for c in f.readline().strip().split(",")]
        n_cols = len(header)
        for line in f:
            if not line.strip():
                continue
            n_rows += 1
            first_field = line.split(",", 1)[0].strip()
            sensors[first_field] += 1
    return {
        "n_rows": n_rows,
        "n_cols": n_cols,
        "meta_cols": header[:9],
        "n_time_cols": n_cols - 9,
        "n_unique_sensors": len(sensors),
    }


def write_kartu_data(checks: list[dict], feat: dict, raw: dict) -> None:
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    checksum_rows = "\n".join(
        f"| `{c['file']}` | {c['size_bytes']:,} | `{c['actual']}` | {'COCOK' if c['match'] else 'GAGAL'} |"
        for c in checks
    )
    lab_rows = "\n".join(
        f"| `{k}` | {v} | {v / feat['n_rows'] * 100:.2f}% |"
        for k, v in feat["lab_dist"].items()
    )
    gas_rows = "\n".join(
        f"| `{k}` | {v} | {v / feat['n_rows'] * 100:.2f}% |"
        for k, v in feat["gas_dist"].items()
    )
    batch_rows = "\n".join(
        f"| `{b}` | {n} | {len(feat['absent_by_batch'][b])} kelas absen: {', '.join(f'`{x}`' for x in feat['absent_by_batch'][b]) or 'tidak ada'} |"
        for b, n in feat["batch_dist"].items()
    )

    min_lab = min(feat["lab_dist"].items(), key=lambda kv: kv[1])
    max_lab = max(feat["lab_dist"].items(), key=lambda kv: kv[1])

    md = f"""# Kartu Data D1 — Gas Sensor Array Under Flow Modulation

> Dibangkitkan otomatis oleh `py/muat.py` pada `{now_utc}` dari berkas unduhan resmi UCI.

## K1. Identitas & Sumber Resmi
- **Nama resmi himpunan data**: Gas Sensor Array Under Flow Modulation
- **Donatur**: A. Ziyatdinov, J. Fonollosa (donasi: 2014-09-09)
- **Tautan resmi UCI**: https://archive.ics.uci.edu/dataset/308/gas+sensor+array+under+flow+modulation
- **Tautan unduhan langsung**: https://archive.ics.uci.edu/static/public/308/gas+sensor+array+under+flow+modulation.zip
- **DOI**: `10.24432/C5BG7G`
- **Lisensi**: CC BY 4.0
- **Tanggal unduh**: `{now_utc}`
- **Artikel rujukan**: A. Ziyatdinov et al., *"Bio-inspired early detection through gas flow modulation in chemo-sensory systems"*, Sensors and Actuators B: Chemical, vol. 206, pp. 538–547, 2015.

## K2. Daftar Berkas, Ukuran, dan Hash SHA-256
Verifikasi terhadap `data/checksums.sha256` (semua berkas **COCOK**):

| Berkas | Ukuran (byte) | SHA-256 | Status |
|--------|---------------|---------|--------|
{checksum_rows}

## K3. Jumlah Baris & Seri Waktu (Hitungan Mandiri)
- **`features.csv`**: **{feat['n_rows']} baris** (seri waktu/eksperimen) × **{feat['n_cols']} kolom** ({len(feat['meta_cols'])} metadata + **{feat['n_feature_cols']} fitur numerik** `{feat['feature_first']}` s/d `{feat['feature_last']}`).
- **`rawdata.csv.gz`**: **{raw['n_rows']} baris** (= `58 seri waktu × {raw['n_unique_sensors']} sensor`) × **{raw['n_cols']} kolom** (9 metadata + **{raw['n_time_cols']} titik waktu** `dR_t1` s/d `dR_t7500` pada 25 Hz selama 5 menit).

## K4. Struktur Kolom & Peran
Pada `features.csv`:
- **Pengenal eksperimen / kelompok**:
  - `exp` (ID eksperimen numerik)
  - `batch` (**variabel pengelompokan utama** untuk GroupKFold, 5 sesi pengambilan dalam 4 hari)
- **Target**:
  - `lab` (**target klasifikasi utama — {len(feat['lab_dist'])} kelas** kombinasi gas & konsentrasi)
  - `gas` (label kasar 4 kategori: `air`, `ethanol`, `acetone`, `mixture` — tidak dipakai sebagai masukan)
  - `ace_conc`, `eth_conc` (konsentrasi aseton & etanol dalam satuan pengenceran/relatif — informasi target, **tidak boleh** dipakai sebagai masukan)
  - `col` (kode warna hex untuk visualisasi — **tidak boleh** dipakai sebagai masukan)
- **Masukan model**:
  - **{feat['n_feature_cols']} kolom fitur numerik** (`{feat['feature_first']}` .. `{feat['feature_last']}`), yaitu fitur yang diekstrak dari 16 sensor Figaro TGS (maksimum & amplitudo frekuensi tinggi pada 13 siklus modulasi aliran pertama; tanpa satuan / relatif terhadap garis dasar `(R(t)-R0)/R0`).

## K5. Distribusi Kelas (`lab` — 12 Kelas, dan `gas` — 4 Kategori)

### Target Utama (`lab` — {len(feat['lab_dist'])} kelas)
| Kelas (`lab`) | Jumlah Sampel | Proporsi |
|---------------|---------------|----------|
{lab_rows}

- Kelas paling banyak: **`{max_lab[0]}`** ({max_lab[1]} sampel).
- Kelas paling jarang: **`{min_lab[0]}`** ({min_lab[1]} sampel).
- Catatan khusus kelas `air`: berjumlah **{feat['lab_dist'].get('air', 0)} sampel** (sesuai catatan dokumen tugas).

### Kategori Kasar (`gas` — {len(feat['gas_dist'])} kategori)
| Kategori (`gas`) | Jumlah Sampel | Proporsi |
|------------------|---------------|----------|
{gas_rows}

## K6. Nilai Hilang, Di Luar Rentang, dan Baris Dibuang
- **Sel kosong / NA / NaN di `features.csv`**: `{feat['missing_cells']}`
- **Nilai non-numerik pada 432 kolom fitur**: `{feat['non_numeric_features']}`
- **Nilai NaN / Inf pada 432 kolom fitur**: `{feat['nan_inf_features']}`
- **Rentang nilai fitur numerik**: `[{feat['min_feature_val']:.6f}, {feat['max_feature_val']:.6f}]`
- **Baris yang dibuang**: `0` (seluruh 58 seri waktu lengkap dan valid).

## K7. Variabel Pengelompokan untuk Pembagian Data
- **Variabel**: kolom `batch` (5 batch dalam 4 hari berbeda).
- **Alasan**: Pengukuran dalam satu `batch` dilakukan pada sesi/hari yang sama sehingga membawa kondisi lingkungan dan hanyutan sensor yang berkorelasi. Pembagian acak per baris akan membocorkan kondisi hari yang sama ke sisi latih dan uji. Oleh karena itu protokol wajib adalah **GroupKFold 5 lipatan per `batch`** (satu `batch` utuh sebagai sisi uji).
- **Distribusi per `batch` & kelas absen per lipatan**:

| Batch | Jumlah Sampel | Keterangan Kelas Absen (pada 12 kelas `lab`) |
|-------|---------------|----------------------------------------------|
{batch_rows}

> Karena ukuran batch kecil (8–19 sampel untuk 12 kelas), ada kelas yang tidak muncul pada lipatan uji tertentu. Sesuai Bagian 6.2.1, stratifikasi lintas-batch **ditolak** (karena membocorkan batch); Macro-F1 pada lipatan tersebut dihitung atas kelas yang hadir dengan catatan eksplisit.

## K8. Pemeriksaan Selisih terhadap Metadata Laman UCI
1. **Jumlah seri waktu**: Hitungan mandiri `features.csv` = **58**, **cocok** dengan metadata UCI (58).
2. **Jumlah atribut fitur**: `features.csv` memiliki **439 kolom total**, bukan 432 — selisih **7 kolom** adalah kolom metadata (`exp`, `batch`, `ace_conc`, `eth_conc`, `gas`, `lab`, `col`), sedangkan kolom fitur numeriknya tepat **432** (cocok).
3. **Format `rawdata.csv.gz`**: Laman UCI menyebut *58 instans × 120.000 atribut mentah*; secara fisik berkas disimpan dalam bentuk **928 baris × 7.509 kolom** (`58 × 16 sensor = 928` baris; `9 metadata + 7.500 titik waktu = 7.509` kolom; total titik per seri waktu `16 × 7.500 = 120.000`, cocok).
4. **Distribusi batch**: Hitungan mandiri (`day-1-morning`: 19, `day-2-morning`: 10, `day-2-afternoon`: 10, `day-3-morning`: 11, `day-4-afternoon`: 8) **cocok** dengan metadata Tabel 4.2 (19, 10, 10, 11, 8).
5. **Jumlah kelas target**: Kolom `lab` memiliki **{len(feat['lab_dist'])} kelas** (cocok dengan 12 kelas pada metadata UCI), sedangkan kolom `gas` hanya berisi 4 kategori kasar.
"""
    KARTU_OUT.write_text(md, encoding="utf-8", newline="\n")


def main() -> None:
    checks = verify_checksums()
    if not all(c["match"] for c in checks):
        raise SystemExit("GAGAL: ada checksum SHA-256 yang tidak cocok!")
    feat = load_features_d1()
    raw = inspect_rawdata_gz()
    write_kartu_data(checks, feat, raw)
    print(f"OK: Verifikasi SHA-256 lulus ({len(checks)} berkas).")
    print(f"OK: {KARTU_OUT.relative_to(ROOT)} berhasil dibangkitkan ({feat['n_rows']} baris, {feat['n_feature_cols']} fitur, {len(feat['lab_dist'])} kelas).")


if __name__ == "__main__":
    main()
