# Kartu Data D1 — Gas Sensor Array Under Flow Modulation

> Dibangkitkan otomatis oleh `py/muat.py` pada `2026-12-16` dari berkas unduhan resmi UCI.

## K1. Identitas & Sumber Resmi
- **Nama resmi himpunan data**: Gas Sensor Array Under Flow Modulation
- **Donatur**: A. Ziyatdinov, J. Fonollosa (donasi: 2014-09-09)
- **Tautan resmi UCI**: https://archive.ics.uci.edu/dataset/308/gas+sensor+array+under+flow+modulation
- **Tautan unduhan langsung**: https://archive.ics.uci.edu/static/public/308/gas+sensor+array+under+flow+modulation.zip
- **DOI**: `10.24432/C5BG7G`
- **Lisensi**: CC BY 4.0
- **Tanggal unduh**: `2026-12-16`
- **Artikel rujukan**: A. Ziyatdinov et al., *"Bio-inspired early detection through gas flow modulation in chemo-sensory systems"*, Sensors and Actuators B: Chemical, vol. 206, pp. 538–547, 2015.

## K2. Daftar Berkas, Ukuran, dan Hash SHA-256
Verifikasi terhadap `data/checksums.sha256` (semua berkas **COCOK**):

| Berkas | Ukuran (byte) | SHA-256 | Status |
|--------|---------------|---------|--------|
| `data/raw/gas_sensor_array_under_flow_modulation.zip` | 4,790,478 | `7b062960dbef1a9e8aefc62bc7dbac09bdadb8cbb40793cf2b8e122da1862f90` | COCOK |
| `data/raw/d1/features.csv` | 206,294 | `2bb992aded17f698e84dc34c86dfdb17e7bdbae64ae7ef60d8c3eb47e494f7a7` | COCOK |
| `data/raw/d1/rawdata.csv.gz` | 4,759,977 | `ed2aae124aa733fd475af0ede16431252103e15644fb43d519bb322800c3925d` | COCOK |

## K3. Jumlah Baris & Seri Waktu (Hitungan Mandiri)
- **`features.csv`**: **58 baris** (seri waktu/eksperimen) × **439 kolom** (7 metadata + **432 fitur numerik** `S1_max` s/d `S16_r13_Ahf`).
- **`rawdata.csv.gz`**: **928 baris** (= `58 seri waktu × 16 sensor`) × **7509 kolom** (9 metadata + **7500 titik waktu** `dR_t1` s/d `dR_t7500` pada 25 Hz selama 5 menit).

## K4. Struktur Kolom & Peran
Pada `features.csv`:
- **Pengenal eksperimen / kelompok**:
  - `exp` (ID eksperimen numerik)
  - `batch` (**variabel pengelompokan utama** untuk GroupKFold, 5 sesi pengambilan dalam 4 hari)
- **Target**:
  - `lab` (**target klasifikasi utama — 12 kelas** kombinasi gas & konsentrasi)
  - `gas` (label kasar 4 kategori: `air`, `ethanol`, `acetone`, `mixture` — tidak dipakai sebagai masukan)
  - `ace_conc`, `eth_conc` (konsentrasi aseton & etanol dalam satuan pengenceran/relatif — informasi target, **tidak boleh** dipakai sebagai masukan)
  - `col` (kode warna hex untuk visualisasi — **tidak boleh** dipakai sebagai masukan)
- **Masukan model**:
  - **432 kolom fitur numerik** (`S1_max` .. `S16_r13_Ahf`), yaitu fitur yang diekstrak dari 16 sensor Figaro TGS (maksimum & amplitudo frekuensi tinggi pada 13 siklus modulasi aliran pertama; tanpa satuan / relatif terhadap garis dasar `(R(t)-R0)/R0`).

## K5. Distribusi Kelas (`lab` — 12 Kelas, dan `gas` — 4 Kategori)

### Target Utama (`lab` — 12 kelas)
| Kelas (`lab`) | Jumlah Sampel | Proporsi |
|---------------|---------------|----------|
| `air` | 8 | 13.79% |
| `ace-0.1` | 6 | 10.34% |
| `ace-0.3` | 6 | 10.34% |
| `eth-0.1` | 6 | 10.34% |
| `ace-0.1-eth-0.3` | 5 | 8.62% |
| `ace-0.3-eth-0.1` | 5 | 8.62% |
| `eth-1` | 5 | 8.62% |
| `ace-0.1-eth-0.1` | 4 | 6.90% |
| `eth-0.3` | 4 | 6.90% |
| `ace-0.1-eth-1` | 3 | 5.17% |
| `ace-1` | 3 | 5.17% |
| `ace-1-eth-0.1` | 3 | 5.17% |

- Kelas paling banyak: **`air`** (8 sampel).
- Kelas paling jarang: **`ace-0.1-eth-1`** (3 sampel).
- Catatan khusus kelas `air`: berjumlah **8 sampel** (sesuai catatan dokumen tugas).

### Kategori Kasar (`gas` — 4 kategori)
| Kategori (`gas`) | Jumlah Sampel | Proporsi |
|------------------|---------------|----------|
| `mixture` | 20 | 34.48% |
| `acetone` | 15 | 25.86% |
| `ethanol` | 15 | 25.86% |
| `air` | 8 | 13.79% |

## K6. Nilai Hilang, Di Luar Rentang, dan Baris Dibuang
- **Sel kosong / NA / NaN di `features.csv`**: `0`
- **Nilai non-numerik pada 432 kolom fitur**: `0`
- **Nilai NaN / Inf pada 432 kolom fitur**: `0`
- **Rentang nilai fitur numerik**: `[-0.108790, 6.129760]`
- **Baris yang dibuang**: `0` (seluruh 58 seri waktu lengkap dan valid).

## K7. Variabel Pengelompokan untuk Pembagian Data
- **Variabel**: kolom `batch` (5 batch dalam 4 hari berbeda).
- **Alasan**: Pengukuran dalam satu `batch` dilakukan pada sesi/hari yang sama sehingga membawa kondisi lingkungan dan hanyutan sensor yang berkorelasi. Pembagian acak per baris akan membocorkan kondisi hari yang sama ke sisi latih dan uji. Oleh karena itu protokol wajib adalah **GroupKFold 5 lipatan per `batch`** (satu `batch` utuh sebagai sisi uji).
- **Distribusi per `batch` & kelas absen per lipatan**:

| Batch | Jumlah Sampel | Keterangan Kelas Absen (pada 12 kelas `lab`) |
|-------|---------------|----------------------------------------------|
| `day-1-morning` | 19 | 2 kelas absen: `ace-0.1-eth-1`, `ace-1-eth-0.1` |
| `day-2-afternoon` | 10 | 3 kelas absen: `ace-1`, `ace-1-eth-0.1`, `eth-0.3` |
| `day-2-morning` | 10 | 3 kelas absen: `ace-0.1-eth-1`, `ace-0.3`, `ace-1-eth-0.1` |
| `day-3-morning` | 11 | 1 kelas absen: `ace-0.1-eth-1` |
| `day-4-afternoon` | 8 | 6 kelas absen: `ace-0.1-eth-0.1`, `ace-0.3-eth-0.1`, `ace-1`, `air`, `eth-0.3`, `eth-1` |

> Karena ukuran batch kecil (8–19 sampel untuk 12 kelas), ada kelas yang tidak muncul pada lipatan uji tertentu. Sesuai Bagian 6.2.1, stratifikasi lintas-batch **ditolak** (karena membocorkan batch); Macro-F1 pada lipatan tersebut dihitung atas kelas yang hadir dengan catatan eksplisit.

## K8. Pemeriksaan Selisih terhadap Metadata Laman UCI
1. **Jumlah seri waktu**: Hitungan mandiri `features.csv` = **58**, **cocok** dengan metadata UCI (58).
2. **Jumlah atribut fitur**: `features.csv` memiliki **439 kolom total**, bukan 432 — selisih **7 kolom** adalah kolom metadata (`exp`, `batch`, `ace_conc`, `eth_conc`, `gas`, `lab`, `col`), sedangkan kolom fitur numeriknya tepat **432** (cocok).
3. **Format `rawdata.csv.gz`**: Laman UCI menyebut *58 instans × 120.000 atribut mentah*; secara fisik berkas disimpan dalam bentuk **928 baris × 7.509 kolom** (`58 × 16 sensor = 928` baris; `9 metadata + 7.500 titik waktu = 7.509` kolom; total titik per seri waktu `16 × 7.500 = 120.000`, cocok).
4. **Distribusi batch**: Hitungan mandiri (`day-1-morning`: 19, `day-2-morning`: 10, `day-2-afternoon`: 10, `day-3-morning`: 11, `day-4-afternoon`: 8) **cocok** dengan metadata Tabel 4.2 (19, 10, 10, 11, 8).
5. **Jumlah kelas target**: Kolom `lab` memiliki **12 kelas** (cocok dengan 12 kelas pada metadata UCI), sedangkan kolom `gas` hanya berisi 4 kategori kasar.
