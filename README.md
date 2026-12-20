# Sistem IoT Terintegrasi untuk Inferensi Sensor Gas (Kelas 5A & 5C)

> **Python (UCI D2 Drift) → TinyML `int8` ESP32-S3 (Embedded Rust) → MQTT v1.0 → Azure VM (Axum + PostgreSQL + Dasbor D1–D6) → OTA 10-Keadaan → Laporan PDF Otomatis (`gnuplot` + LaTeX)**

---

## 1. Identitas Kelompok & Pembagian Kerja Sebenarnya
- **Mata Kuliah**: Teknologi IoT, Semester 5 — Departemen Teknik Instrumentasi, ITS
- **Kelas & Tenant**: Kelas 5A (Edge) & Kelas 5C (Platform Cloud) — Tenant **`g01`**, Perangkat **`g01-b01`**
- **Anggota & Pembagian Kerja**:
  - **Abel Sukmadian** (`abelsukmadian15@gmail.com`): mengerjakan keseluruhan rantai 5A (unduhan & kartu data D2, pelatihan Nested Forward CV anti-kebocoran, kuantisasi `int8` & ekspor otomatis ke `src/model.rs`, firmware modular Embedded Rust ESP32-S3, klien OTA 10-keadaan, uji papan fisik) dan 5C (Mosquitto ACL, layanan ingestion Rust Axum + PostgreSQL DLQ/deduplikasi, dasbor D1–D6, server OTA chunked MQTT, rantai laporan PDF otomatis `gnuplot` + LaTeX).

---

## 2. Perintah Tunggal (Build, Flash, Laporan Otomatis & Kompilasi Laporan)

### Rantai Pembangkit Laporan PDF Otomatis 5C (1 Perintah di Azure VM)
```bash
cd ~/laporan_otomatis && set -a && source /etc/tinyml-backend.env && set +a && ./jalankan.sh 2026-12-01 2026-12-31
```
*(Juga tersedia langsung dari tombol **Generate PDF** pada dasbor `https://iotrust.duckdns.org/` via `GET /api/v1/report/pdf`).*

### Kompilasi Laporan Akhir Mahasiswa (`dok/laporan.tex` → `dok/laporan.pdf`)
```bash
cd dok && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex && bibtex laporan && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex && pdflatex -interaction=nonstopmode -no-shell-escape laporan.tex
```

### Build & Flash Firmware ESP32-S3 (Windows PowerShell)
```powershell
# 1. Salin .env.contoh menjadi .env lalu isi kredensial perangkat (jangan pernah di-commit!)
. $HOME\export-esp.ps1
cargo build --release
espflash flash --partition-table partitions.csv --monitor target/xtensa-esp32s3-espidf/release/iot
```

### Pelatihan & Ekspor Bobot Python D2 (5A)
```powershell
.\.venv\Scripts\python.exe py\muat_d2.py
.\.venv\Scripts\python.exe py\praproses_d2.py --test
.\.venv\Scripts\python.exe py\latih_d2.py
.\.venv\Scripts\python.exe tools\ekspor_bobot_d2.py
.\.venv\Scripts\python.exe tools\buat_vektor_acuan_d2.py
```

---

## 3. Daftar Versi Perangkat Lunak & Lingkungan
- **Python (5A lokal)**: Python `3.14` (`numpy 2.5.5`, `scikit-learn 1.10.0`, `scipy 1.18.1`, `pyyaml 6.0.5`, `paho-mqtt 2.2.0`, `jsonschema 4.26.0` — rincian lengkap di [hasil/lingkungan.txt](hasil/lingkungan.txt)).
- **Embedded Rust (5A)**: Jalur B (`std` di atas ESP-IDF), `esp-idf-svc 0.52.1`, `serde 1.0`, `serde_json 1.0`, `embuild 0.33`, `espflash`, partisi custom 16MB ([partitions.csv](partitions.csv): `factory` 4MB + `ota_0` 4MB + `ota_1` 4MB).
- **Platform Cloud (5C — Azure VM `iotrust.duckdns.org`)**:
  - OS: Ubuntu Linux (`6.17.0-1022-azure`)
  - Backend: Rust `axum 0.7`, `sqlx 0.7`, `rumqttc 0.24`, `tokio 1` ([platform/ingestion/main.rs](platform/ingestion/main.rs))
  - Basis Data: PostgreSQL ([platform/basisdata/skema.sql](platform/basisdata/skema.sql))
  - Broker MQTT: Eclipse Mosquitto (`:1883`, autentikasi per akun + ACL `/etc/mosquitto/acl`)
  - Web Server & SSL: Nginx + Let's Encrypt (Certbot)
  - Pembangkit Grafik & PDF: `gnuplot 6.0 patchlevel 0` & `pdfTeX 3.141592653 (TeX Live 2023/Debian)`

---

## 4. Peta Berkas Keluaran ke Angka & Gambar di Laporan

| Elemen di `dok/laporan.pdf` | Berkas Sumber Data / Bukti |
|-----------------------------|----------------------------|
| Kartu Data D2 (`13.910` baris, `128` fitur, `6` gas, `10` batch) | [data/kartu_data_D2.md](data/kartu_data_D2.md), [data/checksums_D2.sha256](data/checksums_D2.sha256) |
| Pembekuan Manifes Uji (`B1–B7` latih, `B8–B10` uji) | [hasil/manifes_uji_D2.json](hasil/manifes_uji_D2.json) + `.sha256` (commit `24a58c6` sebelum tuning `71aca05`) |
| Tabel Ringkasan Metrik D2 (Baseline vs Utama vs Holdout vs Drift B1) | [hasil/metrik_baseline_D2.json](hasil/metrik_baseline_D2.json), [hasil/metrik_utama_D2.json](hasil/metrik_utama_D2.json), [hasil/skor_per_lipatan_D2.csv](hasil/skor_per_lipatan_D2.csv), [hasil/matriks_kerancuan_D2.csv](hasil/matriks_kerancuan_D2.csv) |
| Gambar 1 — Kinerja D2 terhadap Jarak Bulan (`gbr/skor_per_lipatan.pdf`) | [laporan_otomatis/dat/skor_per_lipatan_D2.dat](laporan_otomatis/dat/skor_per_lipatan_D2.dat) & [laporan_otomatis/gnuplot/skor_per_lipatan.gp](laporan_otomatis/gnuplot/skor_per_lipatan.gp) |
| Bobot Kuantisasi `int8` (`768 byte` $\le 16.384$ byte) | [src/model.rs](src/model.rs), [hasil/model_rs.sha256](hasil/model_rs.sha256), [hasil/dampak_kuantisasi_D2.json](hasil/dampak_kuantisasi_D2.json) |
| Uji 100 Vektor Acuan di Papan Fisik ESP32-S3 (`selisih_maks=0.010339`, `beda_label=1/100`) | [hasil/uji_acuan_papan.csv](hasil/uji_acuan_papan.csv), [hasil/vektor_acuan_D2.csv](hasil/vektor_acuan_D2.csv) |
| Benchmark Latensi 1.000x di Papan Fisik (`med=175 µs`, `p95=220 µs`, `maks=233 µs`) | [hasil/waktu_inferensi.csv](hasil/waktu_inferensi.csv) |
| Validasi Skema DLQ (`T-ING-01..05`) & Deduplikasi QoS 1 (`T-MQTT-04`) | [hasil/surat_mati_contoh.csv](hasil/surat_mati_contoh.csv), [hasil/penghitung_penerimaan.csv](hasil/penghitung_penerimaan.csv), [hasil/bukti_dedup.log](hasil/bukti_dedup.log) |
| Skenario OTA (`T-OTA-01..07`) & Gambar 2 — Diagram Waktu OTA (`gbr/ota_timeline.pdf`) | `hasil/ota_status_T-OTA-01.log`..`07.log`, [hasil/registri_firmware.csv](hasil/registri_firmware.csv), [laporan_otomatis/dat/ota_timeline.dat](laporan_otomatis/dat/ota_timeline.dat), [laporan_otomatis/gnuplot/ota_timeline.gp](laporan_otomatis/gnuplot/ota_timeline.gp) |
| OTA Fisik Sukses di ESP32-S3 (`1.0.1` → `1.0.2` → `1.0.3`, Slot `A` → `B`, `1407/1407` `CONFIRMED`) | Log PostgreSQL `ota_campaigns` & `ota_status_log` di Azure VM |
| Laporan Otomatis 5C (`T-REP-01..03`) | [laporan_otomatis/hasil/laporan_20261218.pdf](laporan_otomatis/hasil/laporan_20261218.pdf), [laporan_otomatis/hasil/stat.json](laporan_otomatis/hasil/stat.json) + `.sha256` |

---

## 5. Daftar Butir yang Belum Selesai (Status Terbuka)
1. **Mode `live` dengan larik sensor gas fisik (`T-LIV-01`)**: jalur `ModeOperasi::Live` sudah tersedia di [src/akuisisi.rs](src/akuisisi.rs), namun perangkat keras larik sensor gas & ADC eksternal belum tersedia ([dok/catatan_kalibrasi.md](dok/catatan_kalibrasi.md)).
2. **Sesi telemetri kontinu 30 menit (`I2`) & uji ketahanan cabut daya/broker (`I6`)**: telemetri nyata `synthetic=false` dan OTA fisik `1.0.3` (`I3`) sudah terbukti berjalan; perekaman berita acara 30 menit penuh & uji ketahanan akan dijalankan pada sesi integrasi akhir.
3. **Uji gagal boot watchdog perangkat keras (`T-OTA-05`)**: telah diuji pada level simulasi FSM via broker/DB nyata; pengujian firmware `-failtest` pada flash fisik menyusul.

---

## 6. Daftar Pernyataan `[PERLU VERIFIKASI]`
- **Pembacaan sensor gas fisik & hanyutan garis dasar (`T-LIV-01`) `[PERLU VERIFIKASI]`** — perangkat keras larik sensor gas & ADC fisik belum tersedia.
- **Watchdog rollback gagal boot perangkat keras (`T-OTA-05`) `[PERLU VERIFIKASI]`** — belum menjalankan biner sengaja-crash pada flash fisik ESP32-S3.
- **Pembandingan statistik antarperangkat (Tabel 12.1) `[PERLU VERIFIKASI]`** — baru terdapat 1 perangkat fisik terdaftar (`g01-b01`), sedangkan uji pembandingan membutuhkan $\ge 2$ perangkat.

---

## 7. Pernyataan Keamanan & Catatan Rotasi Kredensial (Bagian 17.1)
- **Arsip kode sumber dan konfigurasi aktif tidak memuat kata sandi, token, maupun kunci privat.** Seluruh kredensial firmware dibaca saat compile oleh [build.rs](build.rs) dari berkas lokal `.env` (tercantum di [.gitignore](.gitignore); templat kosong di [.env.contoh](.env.contoh)).
- **Catatan insiden & rotasi kredensial (`2026-12-16`)**:
  - Pada commit awal (`f77d5b2` dan sebelumnya), kredensial MQTT lama (`esp32_device`) sempat ter-hardcode di `src/main.rs` dan ikut masuk pada biner lama `firmware_v3.bin`–`firmware_v14.bin`.
  - **Tindakan penutupan risiko**: akun lama `esp32_device` telah **dicabut total** dari Mosquitto (`Connection Refused: not authorised`), diganti dengan akun terpisah `g01-b01` (perangkat) dan `backend_5c` (platform) dengan kata sandi acak baru, serta diterapkan **ACL Mosquitto** (`/etc/mosquitto/acl`) yang melarang perangkat menerbitkan ke `ota/offer` maupun `ota/chunk`.

---

## Atribusi Himpunan Data (CC BY 4.0)
- **Gas Sensor Array Drift Dataset at Different Concentrations (D2)** — Donatur: A. Vergara (2013-10-22), UCI Machine Learning Repository, DOI: `10.24432/C5MK6M`, Lisensi **CC BY 4.0** (https://archive.ics.uci.edu/dataset/270/gas+sensor+array+drift+dataset).
- Rujukan artikel: A. Vergara et al., *Sensors and Actuators B: Chemical*, vol. 166-167, pp. 320–329, 2012; I. Rodriguez-Lujan et al., *Chemometrics and Intelligent Laboratory Systems*, vol. 130, pp. 123–134, 2014.
