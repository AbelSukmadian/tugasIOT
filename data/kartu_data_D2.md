# Kartu Data D2 — Gas Sensor Array Drift Dataset at Different Concentrations

> Dibangkitkan otomatis oleh `py/muat_d2.py` pada `2026-12-18` dari berkas unduhan resmi UCI.

## K1. Identitas & Sumber Resmi
- **Nama resmi himpunan data**: Gas Sensor Array Drift Dataset at Different Concentrations
- **Donatur**: A. Vergara (donasi: 2013-10-22)
- **Tautan resmi UCI**: https://archive.ics.uci.edu/dataset/270/gas+sensor+array+drift+dataset
- **DOI**: `10.24432/C5MK6M`
- **Lisensi**: CC BY 4.0
- **Tanggal unduh**: `2026-12-18`
- **Artikel rujukan**:
  - A. Vergara et al., *"Chemical gas sensor drift compensation using classifier ensembles"*, Sensors and Actuators B: Chemical, vol. 166-167, pp. 320–329, 2012.
  - I. Rodriguez-Lujan et al., *"On the calibration of sensor arrays for pattern recognition using the minimal number of experiments"*, Chemometrics and Intelligent Laboratory Systems, vol. 130, pp. 123–134, 2014.

## K2. Daftar Berkas, Ukuran, dan Hash SHA-256
Tersimpan pada `data/checksums_D2.sha256` (11 berkas: 1 arsip zip + 10 berkas `batch1.dat`–`batch10.dat`):

| Berkas | Ukuran (byte) | SHA-256 |
|--------|---------------|---------|
| `data/raw/gas_sensor_array_drift_dataset_at_different_concentrations.zip` | 10,118,308 | `98fe3a30981a222dd4518fbcc3dddd45d5c0ce9b03ef6dc6fe5cf7a04cfbff5e` |
| `data/raw/d2/batch1.dat` | 757,889 | `6b62f3e71b90f95dd9c2157fa91ffce32571faa7f474dd52f29a4ae769144625` |
| `data/raw/d2/batch2.dat` | 2,134,300 | `4ea9490068457badf9efd0c22f359fbfce12c208cdd440526b97ac91d31b9002` |
| `data/raw/d2/batch3.dat` | 2,725,224 | `aabf06bf8b8200740156235dc59458e06d99aa8faba4d6764a22c6b6c2674ff4` |
| `data/raw/d2/batch4.dat` | 278,400 | `ffc87c5146001bbe8ce90c4b2f7dad5b390ca3079f51b559032df53ffe5ff0af` |
| `data/raw/d2/batch5.dat` | 341,379 | `dcad4939c300a6c7d9f41b9470a9253eecc0ebc5c2c4e940d8ae20b8fc4240d0` |
| `data/raw/d2/batch6.dat` | 3,928,247 | `297d3a8b594dee4e2f4d7d2c4f5c485939fa708c10b5a11ed5cce95e05049afb` |
| `data/raw/d2/batch7.dat` | 6,159,116 | `eb5801d38a59beaae4a2412195d8ded790175ed1611159e083649ee9fe03d150` |
| `data/raw/d2/batch8.dat` | 495,298 | `58146b3e2dd68b125b2d5432cdd4968ec1fff47464ceb04282382181932d49be` |
| `data/raw/d2/batch9.dat` | 791,293 | `51f368ae8dee5d285be7f2029770e10eb12f342578830bc40ea852db19d19c9b` |
| `data/raw/d2/batch10.dat` | 6,086,679 | `b8309e8ff205b9d0350761989809f31f8feaefb8582aecb05f1d0f694b91184e` |

## K3. Jumlah Baris (Hitungan Mandiri)
- **Total baris sah terbaca**: **13,910 instans** (tersebar di 10 batch `batch1.dat`..`batch10.dat`).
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
| 1 | `etanol` | 2,565 | 18.44% | 2.5–600.0 ppmv |
| 2 | `etilena` | 2,926 | 21.04% | 2.5–300.0 ppmv |
| 3 | `amonia` | 1,641 | 11.80% | 2.5–1000.0 ppmv |
| 4 | `asetaldehida` | 1,936 | 13.92% | 2.5–300.0 ppmv |
| 5 | `aseton` | 3,009 | 21.63% | 10.0–1000.0 ppmv |
| 6 | `toluena` | 1,833 | 13.18% | 1.0–230.0 ppmv |

- Kelas paling banyak: **`aseton`** (3,009 instans).
- Kelas paling jarang: **`amonia`** (1,641 instans).

## K6. Nilai Hilang, Di Luar Rentang, dan Baris Dibuang
- **Baris rusak / tidak sah dibuang**: `0`
- **Rentang nilai 128 fitur**: `[-23660.6348, 670687.3477]`
- Seluruh `13,910` baris memiliki lengkap 128 pasangan `indeks:nilai` tanpa NaN.

## K7. Variabel Pengelompokan & Distribusi per Batch
- **Variabel pengelompokan**: urutan waktu `batch` (`B1` → `B10`, bulan ke-1 s/d bulan ke-36).
- **Alasan**: D2 adalah himpunan data **pergeseran sensor (*drift*) terhadap waktu**. Melatih pada batch lebih baru lalu menguji pada batch lebih lama membocorkan waktu dan tidak sah. Protokol wajib adalah **Leave-One-Batch-Out / Evaluasi Arah Maju menurut bulan** (latih pada `B1..Bk`, uji pada `B(k+1)` serta evaluasi jarak batch & jarak bulan `B1 -> B2..B10`, dan himpunan uji akhir beku `batch_latih=[1..7], batch_uji=[8,9,10]`).

| Batch | Rentang Bulan | Jumlah Baris | Baris Rusak | Sebaran Kelas |
|-------|---------------|--------------|-------------|---------------|
| B1 (`batch1.dat`) | Bulan 1-2 | 445 | 0 | etanol:90, etilena:98, amonia:83, asetaldehida:30, aseton:70, toluena:74 |
| B2 (`batch2.dat`) | Bulan 3,4,8,9,10 | 1,244 | 0 | etanol:164, etilena:334, amonia:100, asetaldehida:109, aseton:532, toluena:5 |
| B3 (`batch3.dat`) | Bulan 11-13 | 1,586 | 0 | etanol:365, etilena:490, amonia:216, asetaldehida:240, aseton:275, toluena:0 |
| B4 (`batch4.dat`) | Bulan 14-15 | 161 | 0 | etanol:64, etilena:43, amonia:12, asetaldehida:30, aseton:12, toluena:0 |
| B5 (`batch5.dat`) | Bulan 16 | 197 | 0 | etanol:28, etilena:40, amonia:20, asetaldehida:46, aseton:63, toluena:0 |
| B6 (`batch6.dat`) | Bulan 17-20 | 2,300 | 0 | etanol:514, etilena:574, amonia:110, asetaldehida:29, aseton:606, toluena:467 |
| B7 (`batch7.dat`) | Bulan 21 | 3,613 | 0 | etanol:649, etilena:662, amonia:360, asetaldehida:744, aseton:630, toluena:568 |
| B8 (`batch8.dat`) | Bulan 22-23 | 294 | 0 | etanol:30, etilena:30, amonia:40, asetaldehida:33, aseton:143, toluena:18 |
| B9 (`batch9.dat`) | Bulan 24,30 | 470 | 0 | etanol:61, etilena:55, amonia:100, asetaldehida:75, aseton:78, toluena:101 |
| B10 (`batch10.dat`) | Bulan 36 | 3,600 | 0 | etanol:600, etilena:600, amonia:600, asetaldehida:600, aseton:600, toluena:600 |

## K8. Pemeriksaan Selisih terhadap Metadata Laman UCI
1. **Total instans**: Hitungan mandiri = **13,910**, **cocok** dengan metadata UCI (13.910).
2. **Jumlah fitur**: Hitungan mandiri = **128** per baris di semua 10 batch, **cocok** dengan metadata UCI (128).
3. **Selisih rentang konsentrasi mentah vs ringkasan laman UCI (Tabel 4.3)**: Pemeriksaan langsung pada seluruh 13.910 baris `batch1.dat`–`batch10.dat` menunjukkan bahwa berkas mentah resmi UCI memiliki rentang konsentrasi lebih lebar pada batas bawah (serta batas atas Toluena) dibanding tabel ringkasan laman UCI, sedangkan batas atas Asetaldehida lebih rendah:
   - `etanol`: mentah `2.5–600.0 ppmv` vs UCI `10–600 ppmv` (42 baris `< 10` pada B7, B10).
   - `etilena`: mentah `2.5–300.0 ppmv` vs UCI `10–300 ppmv` (2 baris `< 10` pada B7).
   - `amonia`: mentah `2.5–1000.0 ppmv` vs UCI `50–1000 ppmv` (31 baris `< 50` pada B7, B8).
   - `asetaldehida`: mentah `2.5–300.0 ppmv` vs UCI `5–500 ppmv` (1 baris `< 5` pada B7; maks. mentah 300 ppmv).
   - `aseton`: mentah `10.0–1000.0 ppmv` vs UCI `12–1000 ppmv` (2 baris `< 12` pada B7).
   - `toluena`: mentah `1.0–230.0 ppmv` vs UCI `10–100 ppmv` (145 baris `< 10` pada B1, B7, B10; 15 baris `> 100` pada B7).
   - **Verifikasi parser**: Format `kelas;konsentrasi` diverifikasi ulang per baris (0 baris rusak, 0 NaN, jumlah baris per batch cocok penuh dengan arsip resmi). Nilai konsentrasi tidak digunakan sebagai fitur masukan klasifikasi P2 sehingga selisih ini merupakan perbedaan inheren antara data mentah UCI dan ringkasan laman, bukan kesalahan parsing.
4. **Ketidakseragaman jarak antar-batch**: Jarak `B9` (bulan 24, 30) ke `B10` (bulan 36) adalah 6 bulan, sedangkan `B4` ke `B5` hanya 1 bulan — sesuai catatan Bagian 6.2.2 sehingga pelaporan wajib menyertakan jarak bulan selain jarak batch.
