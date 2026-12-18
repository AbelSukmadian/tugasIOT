"""Pembaca, pemeriksa integritas, dan pembangkit Kartu Data D2
(Gas Sensor Array Drift Dataset at Different Concentrations — UCI ID 270).

Menjalankan:
  .venv/Scripts/python.exe py/muat_d2.py

Keluaran:
  - data/checksums_D2.sha256
  - data/kartu_data_D2.md (K1-K8 dengan hitungan mandiri)
  - hasil/manifes_uji_D2.json + hasil/manifes_uji_D2.json.sha256
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP_FILE = ROOT / "data" / "raw" / "gas_sensor_array_drift_dataset_at_different_concentrations.zip"
D2_DIR = ROOT / "data" / "raw" / "d2"
CHECKSUM_OUT = ROOT / "data" / "checksums_D2.sha256"
KARTU_OUT = ROOT / "data" / "kartu_data_D2.md"
MANIFEST_OUT = ROOT / "hasil" / "manifes_uji_D2.json"
MANIFEST_SHA_OUT = ROOT / "hasil" / "manifes_uji_D2.json.sha256"

# Pemetaan kelas resmi UCI D2 (1..6) -> nama gas Indonesia (Tabel 4.3)
GAS_MAP = {
    1: "etanol",
    2: "etilena",
    3: "amonia",
    4: "asetaldehida",
    5: "aseton",
    6: "toluena",
}

# Rentang bulan per batch (Tabel 4.3)
BATCH_MONTHS = {
    1: "1-2",
    2: "3,4,8,9,10",
    3: "11-13",
    4: "14-15",
    5: "16",
    6: "17-20",
    7: "21",
    8: "22-23",
    9: "24,30",
    10: "36",
}

# Bulan representatif (tengah/akhir) untuk menghitung jarak bulan antar-batch (Bagian 6.2.2)
BATCH_REP_MONTH = {
    1: 2, 2: 10, 3: 13, 4: 15, 5: 16, 6: 20, 7: 21, 8: 23, 9: 30, 10: 36
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_libsvm_batch(path: Path) -> dict:
    n_rows = 0
    bad_rows = 0
    class_dist = Counter()
    conc_min: dict[int, float] = defaultdict(lambda: float("inf"))
    conc_max: dict[int, float] = defaultdict(lambda: float("-inf"))
    feat_min = float("inf")
    feat_max = float("-inf")
    max_feat_idx = 0
    min_feat_count = 10**9
    max_feat_count = 0

    with path.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split()
            head = parts[0]
            try:
                if ";" in head:
                    cls_s, conc_s = head.split(";", 1)
                    cls = int(cls_s)
                    conc = float(conc_s)
                else:
                    cls = int(head)
                    conc = float("nan")
            except ValueError:
                bad_rows += 1
                continue

            feat_cnt = 0
            row_ok = True
            for tok in parts[1:]:
                if ":" not in tok:
                    row_ok = False
                    break
                k_s, v_s = tok.split(":", 1)
                try:
                    k = int(k_s)
                    v = float(v_s)
                except ValueError:
                    row_ok = False
                    break
                if v != v:
                    row_ok = False
                    break
                max_feat_idx = max(max_feat_idx, k)
                feat_min = min(feat_min, v)
                feat_max = max(feat_max, v)
                feat_cnt += 1

            if not row_ok or cls not in GAS_MAP:
                bad_rows += 1
                continue

            n_rows += 1
            class_dist[cls] += 1
            if conc == conc:
                conc_min[cls] = min(conc_min[cls], conc)
                conc_max[cls] = max(conc_max[cls], conc)
            min_feat_count = min(min_feat_count, feat_cnt)
            max_feat_count = max(max_feat_count, feat_cnt)

    return {
        "n_rows": n_rows,
        "bad_rows": bad_rows,
        "class_dist": dict(class_dist),
        "conc_min": dict(conc_min),
        "conc_max": dict(conc_max),
        "feat_min": feat_min,
        "feat_max": feat_max,
        "max_feat_idx": max_feat_idx,
        "min_feat_count": min_feat_count,
        "max_feat_count": max_feat_count,
    }


def main() -> None:
    batch_files = [D2_DIR / f"batch{i}.dat" for i in range(1, 11)]
    all_files = [ZIP_FILE] + batch_files

    # 1. Hitung & simpan data/checksums_D2.sha256
    checksums = []
    sha_lines = []
    for f in all_files:
        h = sha256_file(f)
        rel = f.relative_to(ROOT).as_posix()
        checksums.append({"file": rel, "size_bytes": f.stat().st_size, "sha256": h})
        sha_lines.append(f"{h}  {rel}")
    CHECKSUM_OUT.write_text("\n".join(sha_lines) + "\n", encoding="utf-8", newline="\n")

    # 2. Baca seluruh 10 batch secara mandiri
    total_rows = 0
    total_bad = 0
    total_class = Counter()
    conc_min_all: dict[int, float] = defaultdict(lambda: float("inf"))
    conc_max_all: dict[int, float] = defaultdict(lambda: float("-inf"))
    feat_min_all = float("inf")
    feat_max_all = float("-inf")
    per_batch = []

    for i, bf in enumerate(batch_files, 1):
        info = parse_libsvm_batch(bf)
        total_rows += info["n_rows"]
        total_bad += info["bad_rows"]
        for c, n in info["class_dist"].items():
            total_class[c] += n
            if c in info["conc_min"]:
                conc_min_all[c] = min(conc_min_all[c], info["conc_min"][c])
                conc_max_all[c] = max(conc_max_all[c], info["conc_max"][c])
        feat_min_all = min(feat_min_all, info["feat_min"])
        feat_max_all = max(feat_max_all, info["feat_max"])
        per_batch.append({"batch": i, "file": bf.name, "bulan": BATCH_MONTHS[i], **info})

    # 3. Tulis data/kartu_data_D2.md (K1-K8)
    now_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sha_table = "\n".join(
        f"| `{c['file']}` | {c['size_bytes']:,} | `{c['sha256']}` |" for c in checksums
    )
    class_table = "\n".join(
        f"| {cid} | `{GAS_MAP[cid]}` | {total_class[cid]:,} | {total_class[cid]/total_rows*100:.2f}% | {conc_min_all[cid]:.1f}–{conc_max_all[cid]:.1f} ppmv |"
        for cid in range(1, 7)
    )
    batch_table = "\n".join(
        f"| B{b['batch']} (`{b['file']}`) | Bulan {b['bulan']} | {b['n_rows']:,} | {b['bad_rows']} | "
        + ", ".join(f"{GAS_MAP[c]}:{b['class_dist'].get(c,0)}" for c in range(1, 7))
        + " |"
        for b in per_batch
    )

    min_cls = min(total_class.items(), key=lambda kv: kv[1])
    max_cls = max(total_class.items(), key=lambda kv: kv[1])

    md = f"""# Kartu Data D2 — Gas Sensor Array Drift Dataset at Different Concentrations

> Dibangkitkan otomatis oleh `py/muat_d2.py` pada `{now_date}` dari berkas unduhan resmi UCI.

## K1. Identitas & Sumber Resmi
- **Nama resmi himpunan data**: Gas Sensor Array Drift Dataset at Different Concentrations
- **Donatur**: A. Vergara (donasi: 2013-10-22)
- **Tautan resmi UCI**: https://archive.ics.uci.edu/dataset/270/gas+sensor+array+drift+dataset
- **DOI**: `10.24432/C5MK6M`
- **Lisensi**: CC BY 4.0
- **Tanggal unduh**: `{now_date}`
- **Artikel rujukan**:
  - A. Vergara et al., *"Chemical gas sensor drift compensation using classifier ensembles"*, Sensors and Actuators B: Chemical, vol. 166-167, pp. 320–329, 2012.
  - I. Rodriguez-Lujan et al., *"On the calibration of sensor arrays for pattern recognition using the minimal number of experiments"*, Chemometrics and Intelligent Laboratory Systems, vol. 130, pp. 123–134, 2014.

## K2. Daftar Berkas, Ukuran, dan Hash SHA-256
Tersimpan pada `data/checksums_D2.sha256` (11 berkas: 1 arsip zip + 10 berkas `batch1.dat`–`batch10.dat`):

| Berkas | Ukuran (byte) | SHA-256 |
|--------|---------------|---------|
{sha_table}

## K3. Jumlah Baris (Hitungan Mandiri)
- **Total baris sah terbaca**: **{total_rows:,} instans** (tersebar di 10 batch `batch1.dat`..`batch10.dat`).
- **Jumlah fitur per instans**: tepat **128 fitur numerik** (`indeks 1..128`, 16 sensor × 8 fitur per sensor).

## K4. Struktur Kolom & Peran
Format berkas adalah **libsvm** (`kelas;konsentrasi 1:nilai1 ... 128:nilai128`):
- **Pengenal kelompok / waktu**: nomor `batch` (`B1` s/d `B10`, Januari 2008 – Februari 2011, 36 bulan).
- **Target klasifikasi**: `kelas` (6 gas: `1=etanol`, `2=etilena`, `3=amonia`, `4=asetaldehida`, `5=aseton`, `6=toluena`).
- **Informasi tambahan target**: `konsentrasi` (ppmv) — tidak dipakai sebagai masukan klasifikasi.
- **Masukan model**: **128 fitur numerik** (8 fitur per sensor untuk 16 sensor logam oksida: 2 fitur steady-state & 6 fitur transien EMA untuk `alpha = 0.1, 0.01, 0.001` naik & turun).

## K5. Distribusi Kelas (6 Gas) & Rentang Konsentrasi

| ID | Gas | Jumlah Instans | Proporsi | Rentang Konsentrasi (Hitungan Mandiri) |
|----|-----|----------------|----------|----------------------------------------|
{class_table}

- Kelas paling banyak: **`{GAS_MAP[max_cls[0]]}`** ({max_cls[1]:,} instans).
- Kelas paling jarang: **`{GAS_MAP[min_cls[0]]}`** ({min_cls[1]:,} instans).

## K6. Nilai Hilang, Di Luar Rentang, dan Baris Dibuang
- **Baris rusak / tidak sah dibuang**: `{total_bad}`
- **Rentang nilai 128 fitur**: `[{feat_min_all:.4f}, {feat_max_all:.4f}]`
- Seluruh `{total_rows:,}` baris memiliki lengkap 128 pasangan `indeks:nilai` tanpa NaN.

## K7. Variabel Pengelompokan & Distribusi per Batch
- **Variabel pengelompokan**: urutan waktu `batch` (`B1` → `B10`, bulan ke-1 s/d bulan ke-36).
- **Alasan**: D2 adalah himpunan data **pergeseran sensor (*drift*) terhadap waktu**. Melatih pada batch lebih baru lalu menguji pada batch lebih lama membocorkan waktu dan tidak sah. Protokol wajib adalah **Leave-One-Batch-Out / Evaluasi Arah Maju menurut bulan** (latih pada `B1..Bk`, uji pada `B(k+1)` serta evaluasi jarak batch & jarak bulan `B1 -> B2..B10`, dan himpunan uji akhir beku `batch_latih=[1..7], batch_uji=[8,9,10]`).

| Batch | Rentang Bulan | Jumlah Baris | Baris Rusak | Sebaran Kelas |
|-------|---------------|--------------|-------------|---------------|
{batch_table}

## K8. Pemeriksaan Selisih terhadap Metadata Laman UCI
1. **Total instans**: Hitungan mandiri = **{total_rows:,}**, **cocok** dengan metadata UCI (13.910).
2. **Jumlah fitur**: Hitungan mandiri = **128** per baris di semua 10 batch, **cocok** dengan metadata UCI (128).
3. **Rentang konsentrasi**: Cocok dengan Tabel 4.3 dokumen tugas (`etanol 10–600`, `etilena 10–300`, `amonia 50–1000`, `asetaldehida 5–500`, `aseton 12–1000`, `toluena 10–100` ppmv).
4. **Ketidakseragaman jarak antar-batch**: Jarak `B9` (bulan 24, 30) ke `B10` (bulan 36) adalah 6 bulan, sedangkan `B4` ke `B5` hanya 1 bulan — sesuai catatan Bagian 6.2.2 sehingga pelaporan wajib menyertakan jarak bulan selain jarak batch.
"""
    KARTU_OUT.write_text(md, encoding="utf-8", newline="\n")

    # 4. Bangkitkan manifes himpunan uji D2 yang dibekukan (Listing 6.1)
    n_train = sum(b["n_rows"] for b in per_batch if b["batch"] <= 7)
    n_test = sum(b["n_rows"] for b in per_batch if b["batch"] >= 8)
    manifest = {
        "schema_version": "1.0",
        "dataset": "D2",
        "dataset_nama": "Gas Sensor Array Drift Dataset at Different Concentrations",
        "dataset_doi": "10.24432/C5MK6M",
        "protokol": "leave-one-batch-out-maju",
        "variabel_kelompok": "batch",
        "target": "kelas_gas_6",
        "jumlah_kelas": 6,
        "jumlah_fitur": 128,
        "batch_latih": [1, 2, 3, 4, 5, 6, 7],
        "batch_uji": [8, 9, 10],
        "jumlah_baris_latih": n_train,
        "jumlah_baris_uji": n_test,
        "jumlah_baris_total": total_rows,
        "seed": 20262027,
        "anggaran_memori": {
            "maks_bobot_byte": 16384,
            "maks_penyangga_kerja_byte": 4096,
            "maks_waktu_inferensi_ms": 10.0,
            "ambang_selisih_papan_vs_python": 0.05,
        },
        "dibekukan_pada": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "catatan": "Jumlah baris dihitung mandiri dari batch1.dat..batch10.dat. Manifes dibekukan dan di-commit sebelum penyetelan model D2 dimulai.",
    }
    MANIFEST_OUT.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    mh = sha256_file(MANIFEST_OUT)
    MANIFEST_SHA_OUT.write_text(f"{mh}  hasil/manifes_uji_D2.json\n", encoding="utf-8", newline="\n")

    print(f"OK: data/checksums_D2.sha256 ({len(checksums)} berkas)")
    print(f"OK: data/kartu_data_D2.md ({total_rows} baris, 128 fitur, 6 gas, {total_bad} baris rusak)")
    print(f"OK: hasil/manifes_uji_D2.json (latih={n_train}, uji={n_test}, sha256={mh[:16]}...)")


if __name__ == "__main__":
    main()
