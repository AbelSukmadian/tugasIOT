# Sistem IoT Terintegrasi untuk Gas Sensor Inference (Edge TinyML ESP32-S3 & Cloud Platform — Kelas 5A & Kelas 5C)

> **Judul Tugas**: Sistem IoT Terintegrasi untuk Gas Sensor Inference (Edge Device, TinyML, Embedded Rust ESP32-S3, Cloud Platform, OTA Server, dan Automated Reporting)  
> **Mata Kuliah**: Teknologi IoT (Semester 5) — Prodi D4 Teknologi Rekayasa Instrumentasi, Departemen Teknik Instrumentasi, Fakultas Vokasi, Institut Teknologi Sepuluh Nopember (ITS)  
> **Dosen Pengampu**: Ahmad Radhy, S.Si., M.Si.

### Identitas Kelompok, Kelas & Anggota

| Kelompok | Kelas | Fokus Pengerjaan | Nama Anggota | NRP |
| :--- | :---: | :--- | :--- | :---: |
| **Kelompok 17** | **5A** | Edge Device, TinyML & Embedded Rust ESP32-S3 | **Rosi Nisa'ul 'Alamin** | `2042241032` |
| **Kelompok 17** | **5A** | Edge Device, TinyML & Embedded Rust ESP32-S3 | **Klanish Andayana K.** | `2042241033` |
| **Kelompok 16** | **5C** | Cloud Platform, OTA Server & Automated Reporting | **Sukma Alfa Rizqi** | `2042241067` |
| **Kelompok 16** | **5C** | Cloud Platform, OTA Server & Automated Reporting | **Abel Nailah Sukmadian** | `2042241068` |

> **End-to-End Edge-to-Cloud TinyML Pipeline**  
> Pelatihan Anti-Drift Python (UCI Dataset D2 · 6 Gas · 128 Fitur) → Kuantisasi `int8` (`768 Byte`) → Firmware Modular **Embedded Rust ESP32-S3** (Indikator RGB WS2812B & Dual-Slot OTA) → **Kontrak MQTT v1.0** (ACL & LWT) → **Azure Cloud Backend** (Rust Axum + PostgreSQL + DLQ + Deduplikasi) → **Real-Time 6-Gas Web Dashboard** → **Automated English PDF Reporting** (`gnuplot` + `pdflatex`).

- **Live Web Dashboard**: https://iotrust.duckdns.org
- **Tenant / Device ID**: `g01` / `g01-b01`
- **Firmware & File Uji OTA Siap Pakai**: [`firmware_v1.0.8.bin`](firmware_v1.0.8.bin) (`v1.0.8`, Dual-Slot Partition `A` / `B`, Model `P2-D2-v1`)
- **Dokumen Laporan Akhir Terbaru**:
  - **Laporan Integrasi Gabungan (Kelas 5A & 5C — End-to-End)**: [`dokumen laporan/LAPORAN_FINAL_IOT_INTEGRASI_17A_16C.pdf`](<dokumen laporan/LAPORAN_FINAL_IOT_INTEGRASI_17A_16C.pdf>) *(43 halaman, sumber: [`laporan_integrasi.tex`](<dokumen laporan/laporan_integrasi.tex>))*
  - Kelas 5A (Edge TinyML & Embedded Rust — Kel. 17): [`dokumen laporan/LAPORAN_IOT_17A.pdf`](<dokumen laporan/LAPORAN_IOT_17A.pdf>) *(23 halaman, sumber: [`laporan_5A.tex`](<dokumen laporan/laporan_5A.tex>))*
  - Kelas 5C (Cloud Platform, OTA & Reporting — Kel. 16): [`dokumen laporan/LAPORAN_IOT_16C.pdf`](<dokumen laporan/LAPORAN_IOT_16C.pdf>) *(31 halaman, sumber: [`laporan_5C.tex`](<dokumen laporan/laporan_5C.tex>))*

---

## Daftar Isi
1. [Gambaran Umum Sistem](#1-gambaran-umum-sistem)
2. [Arsitektur Sistem & Diagram Blok](#2-arsitektur-sistem--diagram-blok)
3. [Cara Kerja & Alur Sistem (System Flow)](#3-cara-kerja--alur-sistem-system-flow)
   - [3.1 Alur Pelatihan ML Offline & Ekspor Kuantisasi `int8`](#31-alur-pelatihan-ml-offline--ekspor-kuantisasi-int8)
   - [3.2 Alur Booting ESP32-S3, Wi-Fi Captive Portal & Indikator LED](#32-alur-booting-esp32-s3-wi-fi-captive-portal--indikator-led)
   - [3.3 Alur Telemetri MQTT, Validasi Skema 5 Lapis, Deduplikasi & DLQ](#33-alur-telemetri-mqtt-validasi-skema-5-lapis-deduplikasi--dlq)
   - [3.4 Alur Pembaruan Firmware Over-The-Air (Chunked MQTT OTA Dual-Slot)](#34-alur-pembaruan-firmware-over-the-air-chunked-mqtt-ota-dual-slot)
   - [3.5 Alur Dashboard 6-Gas, History Log & Export PDF Otomatis](#35-alur-dashboard-6-gas-history-log--export-pdf-otomatis)
4. [Panduan Lengkap Cara Menggunakan](#4-panduan-lengkap-cara-menggunakan)
5. [Struktur Direktori Repositori](#5-struktur-direktori-repositori)
6. [Identitas, Lingkungan, Peta Bukti & Catatan Keamanan](#6-identitas-lingkungan-peta-bukti--catatan-keamanan)

---

## 1. Gambaran Umum Sistem

Sensor gas semikonduktor oksida logam (*MOX gas sensor array*) mengalami fenomena **hanyutan sensor (*sensor drift*)** seiring bertambahnya usia pemakaian, sehingga pembacaan fitur bergeser dari waktu ke waktu. Proyek ini membangun sistem IoT ujung-ke-ujung (*edge-to-cloud*) yang mampu:

1. **Mengklasifikasikan 6 jenis gas secara langsung di mikrokontroler (*on-device TinyML*)**:
   - `#0` **Ethanol** ($\text{C}_2\text{H}_5\text{OH}$)
   - `#1` **Ethylene** ($\text{C}_2\text{H}_4$)
   - `#2` **Ammonia** ($\text{NH}_3$)
   - `#3` **Acetaldehyde** ($\text{CH}_3\text{CHO}$)
   - `#4` **Acetone** ($\text{C}_3\text{H}_6\text{O}$)
   - `#5` **Toluene** ($\text{C}_7\text{H}_8$)
2. **Berjalan ultra-cepat & hemat memori di ESP32-S3 dengan Embedded Rust**:
   - Bobot model hanya **`768 byte`** (`int8` simetris) dengan latensi inferensi perangkat keras rata-rata **`~175–315 µs` (`0.31 ms`)** per sampel 128 fitur.
3. **Menjamin keandalan data di Cloud (Azure VM)**:
   - Setiap pesan MQTT divalidasi terhadap skema JSON v1.0; pesan rusak/ilegal dikarantina ke **Dead Letter Queue (`dead_letters`)**, sedangkan pesan duplikat akibat *QoS 1 retry* disaring otomatis oleh constraint unik PostgreSQL.
4. **Mendukung pembaruan firmware jarak jauh (Chunked MQTT OTA) yang aman**:
   - Menggunakan partisi ganda (`ota_0` / Slot A dan `ota_1` / Slot B) dengan verifikasi SHA-256 per potongan (`1.024 byte` / `1 KB`), uji mandiri (*self-test*) pasca-boot, dan *auto-rollback* jika firmware baru gagal.
5. **Menyediakan pemantauan visual lengkap & pelaporan PDF otomatis**:
   - Dashboard web *glassmorphism* menampilkan kartu probabilitas ke-6 gas secara *real-time*, grafik multi-gas interaktif, tabel histori database (`telemetry_inference`), panel upload OTA, serta tombol **Generate PDF** berbasis `gnuplot` + `pdflatex`.

---

## 2. Arsitektur Sistem & Diagram Blok

Sistem dibagi menjadi **3 lapisan terpisah** dengan kontrak antarmuka yang tegas: **Offline ML Pipeline**, **Edge Node (Kelas 5A)**, dan **Cloud Platform (Kelas 5C)**.

```mermaid
flowchart TB
    subgraph L1["1. OFFLINE ML PIPELINE (Python · Lokal)"]
        D2["UCI Dataset D2\n13,910 baris · 128 fitur · 6 gas\n10 Batch (36 bulan)"]
        CV["Praproses & Pelatihan\nExpanding-Window Forward CV\n(B1-B7 Train · B8-B10 Holdout)"]
        EXP["Kuantisasi Simetris Int8\nekspor_bobot_d2.py (768 B)\nbuat_vektor_acuan_d2.py (100 vektor)"]
        D2 --> CV --> EXP
    end

    subgraph L2["2. EDGE NODE — ESP32-S3 (Embedded Rust · std + ESP-IDF)"]
        MOD["model.rs & inferensi.rs\nSoftmax Classifier Int8\nLatensi ~0.31 ms (310 us)"]
        ACQ["akuisisi.rs & vektor_acuan.rs\nSelf-Test 100 Vektor Acuan\nMode Replay / Live"]
        WIFI["jaringan.rs & wifi_config.rs\nWi-Fi NVS + SoftAP Captive Portal\nSNTP UTC Sync"]
        LED["indikator.rs\nRGB WS2812B (GPIO48 RMT v5)\n+ Blue LED (GPIO2)"]
        OTAC["ota.rs\n10-State OTA Client FSM\nDual-Slot Flash (ota_0 / ota_1)"]
        ACQ --> MOD
        WIFI <--> LED
        OTAC --> LED
    end

    subgraph L3["3. CLOUD PLATFORM — AZURE VM (iotrust.duckdns.org)"]
        MOSQ["Eclipse Mosquitto (:1883)\nPer-Account Auth + Topic ACL\n+ Last Will & Testament (LWT)"]
        AXUM["tinyml-backend (Rust Axum + Tokio)\n5-Stage Schema Validator\nOTA Chunk Dispatcher + REST API (:8080)"]
        PG[("PostgreSQL Database\ntelemetry_inference · device_states\ndead_letters · ingestion_counters\nota_campaigns · events_alarm")]
        NGINX["Nginx Reverse Proxy + TLS\nWeb Dashboard (Light Glassmorphism)\n6-Gas Cards · Chart · History Log · OTA UI"]
        PDF["Automated PDF Engine\nagregasi.py -> statistik.py\n-> gnuplot -> bangkit_nilai.py -> pdflatex"]

        MOSQ <-->|"MQTT QoS 1"| AXUM
        AXUM <-->|"SQLx Async"| PG
        NGINX <-->|"HTTP /api/v1/*"| AXUM
        AXUM -->|"jalankan.sh"| PDF
        PG -->|"psycopg2"| PDF
    end

    EXP ==>|"Generate Rust Source"| MOD
    EXP ==>|"100 Golden Vectors"| ACQ
    MOD & WIFI & OTAC <-->|"MQTT v1.0\niot5/g01/g01-b01/#"| MOSQ
```

### Rincian Komponen Per Lapisan

| Lapisan | Modul / Layanan | Peran Utama |
|---|---|---|
| **Offline ML** | `py/muat_d2.py`, `py/praproses_d2.py`, `py/latih_d2.py`, `py/demo_klasifikasi_d2.py` | Memuat 10 batch Dataset D2, membekukan manifes uji `B8–B10` sebelum tuning, menstandarkan 128 fitur hanya dari statistik data latih (`B1–B7`), melatih *Multinomial Logistic Regression* (1-Layer Softmax), serta menyediakan skrip tunggal uji klasifikasi langsung. |
| **Offline ML** | `tools/ekspor_bobot_d2.py`, `tools/buat_vektor_acuan_d2.py` | Mengkuantisasi bobot `float32` ke `int8` (`768 B`) menjadi kode Rust `src/model.rs` serta mengekspor 100 vektor uji emas ke `src/vektor_acuan.rs`. |
| **Edge ESP32-S3** | `src/inferensi.rs` & `src/model.rs` | Mesin inferensi murni tanpa ketergantungan jaringan/HAL: *standard scaling*, perkalian matriks `int8` terdekuantisasi, *numerically-stable softmax* 6 kelas, dan uji paritas terhadap Python. |
| **Edge ESP32-S3** | `src/indikator.rs` | Driver RMT v5 untuk LED RGB internal WS2812B (`GPIO48`) dan GPIO Output untuk LED biru internal (`GPIO2`) sebagai indikator visual status Wi-Fi, MQTT, dan OTA. |
| **Edge ESP32-S3** | `src/jaringan.rs` & `src/wifi_config.rs` | Manajemen koneksi Wi-Fi dari NVS; otomatis membuka jaringan SoftAP **`ESP32-Setup`** (Captive Portal HTTP + DNS) bila kredensial Wi-Fi belum ada atau gagal tersambung 3×. |
| **Edge ESP32-S3** | `src/ota.rs` | Mesin keadaan hingga (FSM) 10-status untuk menerima firmware per potongan via MQTT, menulis ke partisi OTA pasif, memverifikasi SHA-256, menjalankan *self-test* pasca-reboot, dan *rollback* otomatis bila gagal. |
| **Cloud Broker** | Eclipse Mosquitto | Broker MQTT dengan autentikasi wajib dan ACL ketat (`/etc/mosquitto/acl`): perangkat `g01-b01` hanya diizinkan publish ke `telemetry/*`, `state/*`, `ota/status`, `ota/ack` dan dilarang publish ke `ota/offer` atau `ota/chunk`. |
| **Cloud Backend** | `platform/ingestion/main.rs` | Layanan tunggal Rust (`axum` + `rumqttc` + `sqlx`) yang memvalidasi setiap pesan MQTT, menyimpan ke PostgreSQL, mengirim potongan firmware OTA berdasarkan `ota/ack`, dan melayani REST API `/api/v1/*`. |
| **Cloud Web & PDF** | `platform/dasbor/*` & `laporan_otomatis/*` | Antarmuka web real-time (6-Gas Channels, grafik tren, tabel histori database, manajemen OTA) dan pipeline `gnuplot` + `pdflatex` untuk menghasilkan laporan PDF berbahasa Inggris secara instan. |

---

## 3. Cara Kerja & Alur Sistem (System Flow)

### 3.1 Alur Pelatihan ML Offline & Ekspor Kuantisasi `int8`

Untuk mencegah kebocoran masa depan (*temporal data leakage*) pada sensor yang mengalami drift selama 36 bulan:
1. **Pembekuan Manifes Uji**: Batch `B1–B7` ditetapkan sebagai data pengembangan/pelatihan (`9.546` baris) dan Batch `B8–B10` dibekukan sebagai *holdout test* masa depan (`4.364` baris) di `hasil/manifes_uji_D2.json` sebelum proses pencarian hiperparameter.
2. **Expanding-Window Forward Validation**: Validasi silang dilakukan maju searah waktu (`B1..Bk` → validasi pada `B(k+1)`), bukan acak (*random k-fold*).
3. **Kuantisasi Simetris `int8`**: Bobot $W \in \mathbb{R}^{6 \times 128}$ dikuantisasi ke bilangan bulat 8-bit `[-127, 127]` (`6 × 128 = 768 byte`, jauh di bawah batas anggaran flash `16 KB`).
4. **Verifikasi Paritas**: 100 sampel uji diekspor ke firmware. Saat ESP32-S3 menyala, hasil probabilitas di perangkat keras dibandingkan langsung dengan hasil Python (`selisih_maks = 0.010339 < 0.05`).

---

### 3.2 Alur Booting ESP32-S3, Wi-Fi Captive Portal & Indikator LED

```mermaid
flowchart LR
    BOOT(["Power On / Reboot"]) --> PARITY["1. Self-Test 100 Vektor Acuan\n& Benchmark 1.000x (~175 us)"]
    PARITY --> LED_INIT["2. Inisialisasi LED\nRGB Merah Berkedip (Belum Wi-Fi)"]
    LED_INIT --> NVS{"3. Wi-Fi Tersimpan\ndi NVS & Konek?"}
    NVS -- "Gagal 3x / Kosong" --> PORTAL["SoftAP 'ESP32-Setup'\nRGB Oranye Berkedip\nInput SSID/Pass via Browser -> Reboot"]
    NVS -- "Terhubung" --> SNTP["4. Sinkronisasi SNTP UTC\n& Konek MQTT + Set LWT"]
    SNTP --> OTACHECK{"5. Boot Baru\ndari OTA?"}
    OTACHECK -- "Ya (pending_verify)" --> SELFTEST["Uji Mandiri 3 Syarat\nLulus -> CONFIRMED\nRGB Toska-Hijau 4x"]
    OTACHECK -- "Tidak (Boot Normal)" --> LOOP["6. Loop Utama (2 detik)\nRGB Hijau Stabil + Biru Nyala\nInferensi -> Publish MQTT"]
    SELFTEST --> LOOP
```

#### Tabel Indikator Visual Perangkat (`src/indikator.rs`)

Firmware mengendalikan **dua LED internal ESP32-S3** secara bersamaan — **LED RGB WS2812B (`GPIO48` via RMT v5)** dan **LED Biru (`GPIO2`)**:

| Status Perangkat | LED RGB Internal (`GPIO48`) | LED Biru Internal (`GPIO2`) |
|---|---|---|
| **Belum Konek Wi-Fi** (mencoba menyambung 1..3×) | **Merah berkedip** | Mati |
| **Mode Captive Portal (`ESP32-Setup`)** | **Oranye berkedip** | Mati |
| **Sudah Konek Wi-Fi & MQTT (Normal)** | **Hijau stabil** *(denyut hijau terang saat kirim telemetri)* | **Nyala stabil** *(kedip singkat saat kirim telemetri)* |
| **Wi-Fi Aktif, MQTT Terputus (Reconnecting)** | **Kuning stabil** | Berkedip pelan |
| **Menerima Program OTA (`OFFERED` / `DOWNLOADING`)** | **Biru/Cyan berkedip cepat** tiap potongan `ota/chunk` | **Berkedip cepat** tiap potongan `ota/chunk` |
| **OTA Terverifikasi & Siap Reboot (`READY_TO_BOOT`)** | **Ungu/Magenta berkedip 3× lalu solid** sebelum restart | Berkedip 3× lalu nyala solid |
| **Selesai Merubah dari OTA (`CONFIRMED` pasca-boot)** | **Hijau-toska cerah berkedip 4× lalu solid 1 detik**, lanjut Hijau stabil | **Nyala solid**, lanjut normal |
| **OTA Gagal / Ditolak / Timeout (`FAILED`)** | **Merah berkedip cepat 4×**, kembali ke status normal | Mati saat kedip merah |

---

### 3.3 Alur Telemetri MQTT, Validasi Skema 5 Lapis, Deduplikasi & DLQ

Seluruh komunikasi mengikuti ruang nama topik **`iot5/{tenant}/{device_id}/...`** (`iot5/g01/g01-b01/...`) dengan **QoS 1 (`AtLeastOnce`)**:

- `telemetry/inference` *(interval 2 detik, batas $\le 1$ pesan/detik)*: hasil prediksi gas (`label`, `label_idx`), vektor probabilitas 6 kelas (`skor[0..5]`), latensi perangkat keras (`latensi_inferensi_us`), versi firmware, dan sumber sampel.
- `telemetry/health` *(interval 60 detik)*: sisa heap RAM (`heap_bebas_byte`), RSSI Wi-Fi, jumlah reconnect, jumlah gagal publish, alasan reset terakhir, dan slot partisi aktif (`A`/`B`).
- `state/online` *(retained = `true`)*: melaporkan `online (boot)`, `offline (shutdown)`, atau diterbitkan otomatis oleh broker melalui **Last Will & Testament (`offline / will`)** apabila ESP32-S3 putus daya mendadak.

```mermaid
flowchart LR
    MSG["Pesan MQTT Masuk\niot5/g01/g01-b01/..."] --> V1{"V1: Ukuran\n<= 4096 B?"}
    V1 -- Tidak --> DLQ1[("dead_letters\nterlalu_besar")]
    V1 -- Ya --> V2{"V2: JSON\nValid?"}
    V2 -- Tidak --> DLQ2[("dead_letters\njson_tidak_sah")]
    V2 -- Ya --> V3{"V3: schema_version\n== '1.0'?"}
    V3 -- Tidak --> DLQ3[("dead_letters\nversi_tidak_dikenal")]
    V3 -- Ya --> V4{"V4: Field Wajib\nLengkap?"}
    V4 -- Tidak --> DLQ4[("dead_letters\nmedan_hilang:*")]
    V4 -- Ya --> V5{"V5: Tipe Cocok &\ndevice_id Sesuai Topik?"}
    V5 -- Tidak --> DLQ5[("dead_letters\nid_tidak_cocok / tipe_salah")]
    V5 -- Ya --> DEDUP{"INSERT PostgreSQL\nUNIQUE(device_id, msg_id)"}
    DEDUP -- "Conflict (Duplikat QoS 1)" --> CNT_DUP["ingestion_counters\nduplikat + 1"]
    DEDUP -- "Sukses" --> SAVE[("telemetry_inference\ndevice_states · events_alarm\nditerima + 1")]
```

---

### 3.4 Alur Pembaruan Firmware Over-The-Air (Chunked MQTT OTA Dual-Slot)

Flash 16 MB ESP32-S3 dipartisi menjadi `factory` (4 MB), `ota_0` / **Slot A** (4 MB), dan `ota_1` / **Slot B** (4 MB) sesuai `partitions.csv`. Pembaruan dilakukan **murni melalui MQTT per potongan `1.024 byte` (`1 KB`)** tanpa menghentikan koneksi broker:

```mermaid
sequenceDiagram
    actor User as Operator (Dashboard)
    participant API as Backend Axum (/api/ota/upload)
    participant Broker as Mosquitto Broker
    participant ESP as ESP32-S3 (Slot A Aktif)

    User->>API: Upload firmware_v1.0.8.bin + versi "1.0.8"
    API->>API: Hitung SHA-256 penuh & pecah jadi N chunk @ 1024 B
    API->>Broker: Publish ota/offer (size, sha256, version_code=10008)
    Broker->>ESP: Terima ota/offer
    ESP->>ESP: Cek anti-downgrade (10004 > versi aktif) & esp_ota_begin(Slot B)
    ESP->>Broker: Publish ota/status (OFFERED -> DOWNLOADING)

    loop Untuk seq = 0 .. N-1
        API->>Broker: Publish ota/chunk (seq, base64 data, chunk_sha256)
        Broker->>ESP: Terima ota/chunk (RGB Cyan & LED Biru kedip cepat)
        ESP->>ESP: Verifikasi SHA-256 chunk & tulis ke Flash Slot B
        ESP->>Broker: Publish ota/ack (seq, diterima=true, chunk_hash_cocok=true)
    end

    ESP->>ESP: Verifikasi SHA-256 firmware utuh di Slot B
    ESP->>Broker: Publish ota/status (VERIFYING -> READY_TO_BOOT -> REBOOTING)
    Note over ESP: RGB Ungu kedip 3x -> esp_restart() -> Boot dari Slot B
    ESP->>ESP: Jalankan Self-Test (100 vektor acuan + akuisisi + koneksi MQTT)
    alt Self-Test Lulus
        ESP->>ESP: esp_ota_mark_app_valid_cancel_rollback()
        ESP->>Broker: Publish ota/status (CONFIRMED) + state/online (Slot B, v1.0.4)
        Note over ESP: RGB Toska-Hijau 4x -> Hijau Stabil
    else Self-Test Gagal / Crash
        ESP->>ESP: esp_ota_mark_app_invalid_rollback_and_reboot() -> Kembali ke Slot A
    end
```

---

### 3.5 Alur Dashboard 6-Gas, History Log & Export PDF Otomatis

1. **Web Dashboard (`platform/dasbor/`)**:
   - Melakukan *polling* paralel setiap 5 detik ke `/api/v1/ingestion/stats`, `/api/v1/devices`, `/api/v1/telemetry`, `/api/v1/ota/campaigns`, `/api/v1/alarms`, dan `/api/v1/dead-letters`.
   - **Panel `Gas Channels (6)`**: Merender 6 kartu gas individual (`Ethanol`, `Ethylene`, `Ammonia`, `Acetaldehyde`, `Acetone`, `Toluene`) lengkap dengan *live probability bar*, status `DETECTED` / `Standby`, persentase deteksi, rata-rata *confidence*, dan klik-untuk-filter.
   - **Grafik Dual-Mode (`Overall` vs `Per-Gas (6)`)**: Beralih antara grafik skor puncak + latensi atau kurva probabilitas ke-6 jenis gas secara simultan.
   - **Tabel `Database Telemetry History Log`**: Menampilkan hingga 200 rekaman terbaru langsung dari PostgreSQL dengan pencarian instan dan filter per jenis gas.
2. **Automated PDF Export (`GET /api/v1/report/pdf` → `laporan_otomatis/jalankan.sh`)**:
   - `tools/agregasi.py` menarik data murni non-sintetis dari PostgreSQL ke berkas `.dat`.
   - `tools/statistik.py` menghitung persentil latensi (`min`, `median`, `P95`, `max`), proporsi 6 gas, metrik DLQ, dan kampanye OTA ke `hasil/stat.json` beserta sidik jari SHA-256.
   - `gnuplot` merender grafik vektor `.pdf` berbahasa Inggris (`gas_distribution.pdf`, `latensi_cdf.pdf`, `ota_timeline.pdf`).
   - `tools/bangkit_nilai.py` menyanitasi seluruh teks database terhadap injeksi karakter khusus LaTeX (`T-SEC-01`/`02`) ke `nilai.tex`, lalu `pdflatex -no-shell-escape` mengompilasi PDF 4 halaman dan mengirimkannya langsung ke browser pengguna.

---

## 4. Panduan Lengkap Cara Menggunakan

### A. Prasyarat Lokal (Untuk Build Firmware / Pelatihan ML)
- **Rust Toolchain untuk ESP32-S3 (`espup`)**: menjalankan `. $HOME\export-esp.ps1` di Windows PowerShell, dilengkapi `espflash` dan `ldproxy` (dependensi terkunci di [`Cargo.lock`](Cargo.lock) dan [`platform/ingestion/Cargo.lock`](platform/ingestion/Cargo.lock)).
- **Python 3.10+** dengan virtual environment `.venv` (`pip install -r requirements.txt` — daftar terkunci di [`requirements.txt`](requirements.txt)).

### B. Konfigurasi Kredensial Firmware (`.env` & NVS)
Jangan pernah menulis kata sandi di dalam kode sumber maupun image OTA publik. Salin berkas templat [`.env.example`](.env.example) (atau `.env.contoh`) menjadi `.env`:
```powershell
Copy-Item .env.example .env
```
Isi `.env` dengan kredensial broker perangkat Anda:
```ini
MQTT_URL=mqtt://iotrust.duckdns.org:1883
MQTT_USER=g01-b01
MQTT_PASS=<kata_sandi_mqtt_perangkat>
TENANT_ID=g01
DEVICE_ID=g01-b01
```
*(Saat **build USB lokal**, `build.rs` menyuntikkan nilai tersebut dan firmware menyimpannya ke partisi NVS `wifi_cfg`. Saat membangun **image `.bin` publik/OTA** dengan `$env:SKIP_EMBED_CREDENTIALS = "1"`, `MQTT_USER` & `MQTT_PASS` tidak tertanam di dalam `.bin` dan dibaca dari NVS pada saat runtime. Berkas `.env` diabaikan oleh `.gitignore`).*

### C. Build & Flash Pertama Kali ke ESP32-S3 via USB
Hubungkan papan ESP32-S3 ke port USB komputer, lalu jalankan di PowerShell:
```powershell
. $HOME\export-esp.ps1
cargo build --release
espflash flash --partition-table partitions.csv --monitor target\xtensa-esp32s3-espidf\release\iot
```
> **Penting (pasca-rotasi sandi `2026-12-25`)**: Setelah rotasi kata sandi `g01-b01` di Mosquitto VM dan migrasi kredensial ke NVS, flash papan fisik ESP32-S3 **satu kali via USB** menggunakan `.env` lokal terbaru (atau isi kolom opsional MQTT pada Captive Portal `ESP32-Setup`) agar kata sandi baru tersimpan ke NVS sebelum melakukan update OTA nirkabel berikutnya.
**Menghubungkan ESP32-S3 ke Wi-Fi pertama kali**:
1. Saat belum ada Wi-Fi tersimpan di NVS, **LED RGB berkedip Oranye** dan ESP32-S3 memancarkan hotspot Wi-Fi bernama **`ESP32-Setup`**.
2. Sambungkan HP/laptop ke Wi-Fi **`ESP32-Setup`**, buka `http://192.168.4.1`, masukkan **SSID** dan **Password** Wi-Fi Anda, lalu klik **Simpan**.
3. ESP32-S3 akan otomatis restart, menyambung ke Wi-Fi (**LED RGB Hijau stabil + LED Biru menyala**), dan mulai mengirim telemetri inferensi setiap 2 detik.

### D. Cara Menggunakan Web Dashboard (`https://iotrust.duckdns.org`)
1. Buka **https://iotrust.duckdns.org** di browser.
2. **Filter Rentang Waktu**: Pilih `1 Hour`, `6 Hours`, `24 Hours`, `7 Days`, atau `30 Days` di pojok kanan atas. Centang `Synthetic` hanya jika ingin menyertakan data uji sintetis.
3. **Inspeksi Per Jenis Gas (`Gas Channels`)**:
   - Lihat probabilitas *real-time* ke-6 gas pada 6 kartu gas.
   - **Klik salah satu kartu gas** (mis. *Ammonia* atau *Acetone*) untuk memfokuskan grafik tren dan menyaring tabel *Database Telemetry History Log* khusus ke gas tersebut. Klik **`All Gases`** untuk menampilkan seluruh gas kembali.
   - Gunakan tombol **`Overall` | `Per-Gas (6)`** pada grafik untuk membandingkan kurva probabilitas ke-6 gas sekaligus.
4. **Inspeksi Log Database (`Database Telemetry History Log`)**:
   - Pilih jumlah baris (`25` hingga `200 Rows`) atau ketik kata kunci (versi firmware, nama gas, batch sampel, waktu) di kotak pencarian. Arahkan kursor (*hover*) ke baris tabel untuk melihat rincian persentase ke-6 gas pada sampel tersebut.
5. **Unduh Laporan PDF Resmi**:
   - Klik tombol **`Generate PDF`** di bagian atas dashboard. Server akan menjalankan pipeline `gnuplot` + `pdflatex` di Azure VM dan mengunduh berkas `iot5_report_YYYY-MM-DD.pdf` berbahasa Inggris secara otomatis.

### E. Cara Melakukan Update Firmware via OTA dari Dashboard
> **File Percobaan OTA Siap Pakai (Bebas Kredensial)**: Di repositori ini sudah disertakan berkas biner [`firmware_v1.0.8.bin`](firmware_v1.0.8.bin) (`v1.0.8`, `FW_VERSION_CODE = 10008`, `1.469.696` byte, SHA-256 dicatat di [`hasil/firmware_sha256.txt`](hasil/firmware_sha256.txt)) yang dibangun dengan `SKIP_EMBED_CREDENTIALS=1` sehingga bebas dari `MQTT_PASS` (kredensial MQTT dibaca dari NVS).

Jika ingin membangun versi baru berikutnya (misal `v1.0.9`):
1. Naikkan konstanta `FW_VERSION` dan `FW_VERSION_CODE` di [src/main.rs](src/main.rs) (misal dari `"1.0.8"` / `10008` menjadi `"1.0.9"` / `10009` — *version code* harus lebih besar dari versi yang sedang berjalan agar lolos proteksi anti-downgrade).
2. Bangun dan ekspor *application image* `.bin` bebas kredensial menggunakan `SKIP_EMBED_CREDENTIALS=1` dan `espflash save-image`:
   ```powershell
   . $HOME\export-esp.ps1
   $env:SKIP_EMBED_CREDENTIALS = "1"
   cargo build --release
   espflash save-image --chip esp32s3 target\xtensa-esp32s3-espidf\release\iot firmware_v1.0.9.bin
   ```
3. Pada kartu **OTA Model / Firmware** di dashboard:
   - Ketik versi (misal `1.0.8` untuk file percobaan [`firmware_v1.0.8.bin`](firmware_v1.0.8.bin), atau `1.0.9`)
   - Klik **Choose Firmware (.bin)** dan pilih file `.bin`-nya
   - Klik **Send OTA Update**
4. Amati **LED RGB berkedip Biru/Cyan cepat + LED Biru berkedip cepat** selama potongan dikirim, diikuti **LED RGB Ungu 3×** saat siap reboot, lalu **LED RGB Hijau-Toska 4×** saat firmware baru terkonfirmasi (`CONFIRMED`) di tabel **D4 — OTA Campaign Progress**.

### F. Menguji Model AI Secara Langsung dalam 1 File (`py/demo_klasifikasi_d2.py`)
Model AI pada proyek ini menggunakan algoritma **Multinomial Logistic Regression dengan Regularisasi L2** (*1-Layer Linear Neural Network + Softmax Activation*) yang dikemas dalam satu berkas `hasil/model_P2.npz` (dan dikuantisasi ke `int8` sebesar `768 byte` di [src/model.rs](src/model.rs)).

Untuk langsung mengetes hasil klasifikasi ke-6 gas di terminal (membandingkan hasil **TinyML `int8` ESP32-S3** vs **Python `float32`** lengkap dengan grafik bar probabilitas tiap gas), jalankan satu berkas [py/demo_klasifikasi_d2.py](py/demo_klasifikasi_d2.py):

```powershell
# 1. Uji klasifikasi langsung (bisa langsung jalan setelah git clone!)
.\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py

# 2. Mode interaktif (ketik nomor indeks sampel atau 'acak' untuk tes live satu per satu)
.\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --interaktif

# 3. Lihat rincian probabilitas 6 gas pada indeks sampel tertentu
.\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --detail 13897

# 4. Sekaligus training ulang dari awal lalu langsung tampilkan hasil klasifikasi
.\.venv\Scripts\python.exe py\demo_klasifikasi_d2.py --latih-ulang
```
*(Catatan: Jika folder `data/raw/d2/` sudah diunduh, skrip otomatis menguji seluruh `13.910` sampel UCI D2; jika repositori baru di-clone dari GitHub tanpa `data/raw/`, skrip otomatis menggunakan 100 vektor uji asli dari `src/vektor_acuan.rs` sehingga tetap langsung berjalan).*

### G. Menjalankan Pipeline Pelatihan ML Lengkap & Laporan via CLI
```powershell
# 1. Pelatihan ulang & ekspor bobot kuantisasi Dataset D2 (Lokal Windows)
.\.venv\Scripts\python.exe py\muat_d2.py
.\.venv\Scripts\python.exe py\praproses_d2.py --test
.\.venv\Scripts\python.exe py\latih_d2.py
.\.venv\Scripts\python.exe tools\ekspor_bobot_d2.py
.\.venv\Scripts\python.exe tools\buat_vektor_acuan_d2.py
```
```bash
# 2. Pembangkitan laporan PDF otomatis v1.2.0 (6 kelompok Tabel 12.1) via Azure VM
cd ~/laporan_otomatis && set -a && source /home/iotRust/tinyml-backend/.env && set +a && ./jalankan.sh 2026-12-01 2026-12-21

# 3. Render grafik gnuplot (grayscale-safe) & kompilasi dokumen laporan akademik 5A & 5C
cd "dokumen laporan"
for gp in gnuplot/gas_distribution.gp gnuplot/ketersediaan.gp gnuplot/latensi_cdf.gp gnuplot/ota_timeline.gp gnuplot/penerimaan.gp gnuplot/skor_per_lipatan.gp; do gnuplot "$gp"; done
pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_IOT_17A laporan_5A.tex && bibtex LAPORAN_IOT_17A && pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_IOT_17A laporan_5A.tex && pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_IOT_17A laporan_5A.tex
pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_IOT_16C laporan_5C.tex && bibtex LAPORAN_IOT_16C && pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_IOT_16C laporan_5C.tex && pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_IOT_16C laporan_5C.tex
pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_FINAL_IOT_INTEGRASI_17A_16C laporan_integrasi.tex && bibtex LAPORAN_FINAL_IOT_INTEGRASI_17A_16C && pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_FINAL_IOT_INTEGRASI_17A_16C laporan_integrasi.tex && pdflatex -interaction=nonstopmode -no-shell-escape -jobname=LAPORAN_FINAL_IOT_INTEGRASI_17A_16C laporan_integrasi.tex
```

---

## 5. Struktur Direktori Repositori

```text
iot/
├── src/                        # Firmware Embedded Rust ESP32-S3 (Kelas 5A)
│   ├── main.rs                 # Entrypoint, self-test, benchmark, loop telemetri & koordinasi OTA
│   ├── inferensi.rs            # Mesin inferensi TinyML int8 6-kelas (independen dari HAL/jaringan)
│   ├── model.rs                # Bobot kuantisasi int8 (768 B) & parameter scaling D2 (auto-generated)
│   ├── vektor_acuan.rs         # 100 vektor uji emas untuk verifikasi paritas di papan fisik
│   ├── akuisisi.rs             # Abstraksi pembacaan sampel (Mode Replay & kerangka Mode Live)
│   ├── indikator.rs            # Driver LED RGB WS2812B (GPIO48 RMT v5) + LED Biru (GPIO2)
│   ├── jaringan.rs             # Koneksi Wi-Fi NVS, sinkronisasi SNTP UTC, & klien MQTT + LWT
│   ├── wifi_config.rs          # SoftAP Captive Portal ('ESP32-Setup') HTTP + DNS Server
│   ├── ota.rs                  # FSM 10-keadaan OTA klien, verifikasi SHA-256 & dual-slot rollback
│   ├── telemetri.rs            # Penyusun payload JSON Kontrak MQTT v1.0 & pembatas laju
│   └── diagnostik.rs           # Pembacaan heap, uptime mikrodetik, alasan reset, & slot aktif
├── py/                         # Pipeline Machine Learning Python (Dataset UCI D2)
│   ├── demo_klasifikasi_d2.py  # Skrip tunggal siap-jalan untuk mengetes & demo klasifikasi model AI
│   ├── muat_d2.py              # Unduh, verifikasi checksum SHA-256, & pembekuan manifes D2
│   ├── praproses_d2.py         # StandardScaler bebas-kebocoran & skema Expanding Forward CV
│   └── latih_d2.py             # Pelatihan baseline, tuning model utama, evaluasi holdout & drift B1
├── tools/                      # Alat bantu ekspor bobot & simulator pengujian kontrak
│   ├── ekspor_bobot_d2.py      # Kuantisasi float32 -> int8 & generator src/model.rs
│   ├── buat_vektor_acuan_d2.py # Generator 100 vektor acuan ke src/vektor_acuan.rs
│   ├── penerbit_tiruan.py      # Penerbit MQTT sintetis untuk uji beban & kontrak
│   ├── uji_ingestion_m3.py     # Uji validasi skema & DLQ T-ING-01..05
│   ├── uji_dedup_m5.py         # Uji deduplikasi QoS 1 T-MQTT-04
│   └── uji_ota_m6.py           # Penguji skenario kontrak OTA T-OTA-01..07
├── platform/                   # Layanan Cloud Platform (Kelas 5C — Azure VM)
│   ├── ingestion/              # Backend Rust Axum (main.rs, Cargo.toml, Cargo.lock)
│   ├── basisdata/skema.sql     # Skema tabel PostgreSQL & indeks deduplikasi
│   ├── skema/muatan_v1.0.json  # Deklarasi JSON Schema resmi Kontrak MQTT & OTA v1.0
│   └── dasbor/                 # Frontend Web Dashboard (index.html, style.css, app.js)
├── kontrak/                    # Kontrak antarmuka beku & berita acara lintas kelas
│   ├── kontrak_mqtt_v1.0.md    # Kontrak MQTT v1.0
│   ├── kontrak_ota_v1.0.md     # Kontrak OTA v1.0
│   └── berita_acara_integrasi_M8.md # Berita acara M8 & rekonsiliasi numerik I2
├── laporan_otomatis/           # Mesin Export PDF Otomatis v1.2.0 (6 kelompok Tabel 12.1, Times New Roman)
│   ├── jalankan.sh             # Skrip orkestrasi 1-perintah tanpa shell-escape
│   ├── query/agregasi.sql      # Kueri SQL penyaringan data nyata non-sintetis
│   ├── tools/                  # agregasi.py, statistik.py, bangkit_nilai.py (anti-injeksi LaTeX)
│   ├── gnuplot/                # ketersediaan.gp, gas_distribution.gp, latensi_cdf.gp, ota_timeline.gp
│   └── templat/laporan.tex     # Templat LaTeX laporan operasional otomatis (Times New Roman)
├── dokumen laporan/            # Laporan Tugas Akhir 5A, 5C, & Integrasi Gabungan + sumber LaTeX & grafik
│   ├── LAPORAN_FINAL_IOT_INTEGRASI_17A_16C.pdf # Laporan Integrasi Gabungan Kelas 5A & 5C (43 halaman)
│   ├── LAPORAN_IOT_17A.pdf     # Laporan Final Kelas 5A — Edge TinyML & Embedded Rust (23 halaman)
│   ├── LAPORAN_IOT_16C.pdf     # Laporan Final Kelas 5C — Cloud Platform, OTA & Reporting (31 halaman)
│   ├── laporan_integrasi.tex   # Sumber LaTeX Laporan Integrasi Gabungan 5A & 5C
│   ├── laporan_5A.tex          # Sumber LaTeX Laporan Kelas 5A
│   ├── laporan_5C.tex          # Sumber LaTeX Laporan Kelas 5C
│   └── catatan_kalibrasi.md    # Dokumentasi batas klaim Replay Mode vs Live Mode
├── data/                       # Kartu data D2 & daftar checksum SHA-256
├── hasil/                      # Artefak metrik, replay_hasil.csv, firmware_sha256.txt, log & checksum
├── firmware_v1.0.8.bin         # File biner aplikasi ESP32-S3 bebas kredensial (auth NVS) untuk demo OTA
├── Cargo.lock                  # Kunci versi dependensi Rust firmware ESP32-S3
├── requirements.txt            # Kunci versi dependensi Python ML & pipeline laporan
├── .env.example                # Templat konfigurasi lokal (bebas rahasia)
├── partitions.csv              # Tabel partisi flash 16 MB ESP32-S3 (factory + ota_0 + ota_1)
└── build.rs                    # Injeksi .env lokal (opsional SKIP_EMBED_CREDENTIALS=1) saat build
```

---

## 6. Identitas, Lingkungan, Peta Bukti & Catatan Keamanan

### 6.1 Identitas Kelompok & Pembagian Kerja
- **Mata Kuliah**: Teknologi IoT, Semester 5 — Prodi D4 Teknologi Rekayasa Instrumentasi, Departemen Teknik Instrumentasi, ITS
- **Dosen Pengampu**: Ahmad Radhy, S.Si., M.Si.
- **Kelas & Tenant**: Kolaborasi Lintas Kelas 5A (Edge) & Kelas 5C (Cloud Platform) — Tenant **`g01`**, Perangkat **`g01-b01`**
- **Kelompok 17 — Kelas 5A (Edge, TinyML & Embedded Rust)** ([`LAPORAN_IOT_17A.pdf`](<dokumen laporan/LAPORAN_IOT_17A.pdf>)):
  - **Rosi Nisa'ul 'Alamin** (`2042241032`)
  - **Klanish Andayana K.** (`2042241033`)
- **Kelompok 16 — Kelas 5C (Cloud Platform, OTA Server & Automated Reporting)** ([`LAPORAN_IOT_16C.pdf`](<dokumen laporan/LAPORAN_IOT_16C.pdf>)):
  - **Sukma Alfa Rizqi** (`2042241067`)
  - **Abel Nailah Sukmadian** (`2042241068`)

### 6.2 Daftar Versi Perangkat Lunak & Lingkungan
- **Python (5A lokal)**: Python `3.14` (`numpy 2.5.5`, `scikit-learn 1.10.0`, `scipy 1.18.1`, `pyyaml 6.0.5`, `paho-mqtt 2.2.0`, `jsonschema 4.26.0` — rincian lengkap di [hasil/lingkungan.txt](hasil/lingkungan.txt)).
- **Embedded Rust (5A)**: Jalur B (`std` di atas ESP-IDF v5), `esp-idf-svc 0.52.1`, `serde 1.0`, `serde_json 1.0`, `embuild 0.33`, `espflash`, partisi custom 16 MB ([partitions.csv](partitions.csv)).
- **Platform Cloud (5C — Azure VM `iotrust.duckdns.org`)**: Ubuntu Linux (`6.17.0-1022-azure`), Rust `axum 0.7`, `sqlx 0.7`, `rumqttc 0.24`, `tokio 1`, PostgreSQL, Eclipse Mosquitto (`:1883` + ACL), Nginx + Let's Encrypt TLS, `gnuplot 6.0`, dan `pdfTeX 3.141592653 (TeX Live 2023)`.

### 6.3 Peta Berkas Keluaran ke Bukti Verifikasi

| Komponen Verifikasi | Berkas Sumber Data / Bukti |
|---|---|
| Kartu Data D2 (`13.910` baris, `128` fitur, `6` gas, `10` batch) | [data/kartu_data_D2.md](data/kartu_data_D2.md), [data/checksums_D2.sha256](data/checksums_D2.sha256) |
| Pembekuan Manifes Uji (`B1–B7` latih, `B8–B10` uji) | [hasil/manifes_uji_D2.json](hasil/manifes_uji_D2.json) + `.sha256` |
| Metrik Evaluasi D2 (Baseline, Utama, Holdout, Drift B1) | [hasil/metrik_baseline_D2.json](hasil/metrik_baseline_D2.json), [hasil/metrik_utama_D2.json](hasil/metrik_utama_D2.json), [hasil/skor_per_lipatan_D2.csv](hasil/skor_per_lipatan_D2.csv), [hasil/matriks_kerancuan_D2.csv](hasil/matriks_kerancuan_D2.csv) |
| Bobot Kuantisasi `int8` (`768 byte` $\le 16.384$ byte) | [src/model.rs](src/model.rs), [hasil/model_rs.sha256](hasil/model_rs.sha256), [hasil/dampak_kuantisasi_D2.json](hasil/dampak_kuantisasi_D2.json) |
| Uji Paritas 100 Vektor Acuan & Replay Fisik (`99/100` cocok `f32`, `68/100` D2 GT) | [hasil/uji_acuan_papan.csv](hasil/uji_acuan_papan.csv), [hasil/vektor_acuan_D2.csv](hasil/vektor_acuan_D2.csv), [hasil/replay_hasil.csv](hasil/replay_hasil.csv) |
| Benchmark Latensi 1.000× di ESP32-S3 (`med=175 µs`, `p95=220 µs`) | [hasil/waktu_inferensi.csv](hasil/waktu_inferensi.csv) |
| Validasi Skema DLQ (`T-ING-01..05`) & Deduplikasi (`T-MQTT-04`) | [hasil/surat_mati_contoh.csv](hasil/surat_mati_contoh.csv), [hasil/penghitung_penerimaan.csv](hasil/penghitung_penerimaan.csv), [hasil/bukti_dedup.log](hasil/bukti_dedup.log) |
| Skenario OTA (`T-OTA-01..07`), SHA-256 Image `v1.0.1..v1.0.8` & Biner Bersih `v1.0.8` | `hasil/ota_status_T-OTA-01.log`..`07.log`, [hasil/registri_firmware.csv](hasil/registri_firmware.csv), [hasil/firmware_sha256.txt](hasil/firmware_sha256.txt), [firmware_v1.0.8.bin](firmware_v1.0.8.bin) |
| Berita Acara Integrasi Lintas Kelas M8 & Rekonsiliasi Numerik `I2` (`1.607/1.607` = `100%`) | [kontrak/berita_acara_integrasi_M8.md](kontrak/berita_acara_integrasi_M8.md) |
| Ketahanan Broker Restart (`I6`, pulih `3,94 s`, `0` QoS 1 loss) & Scan Kredensial (`T-SEC-04`) | [hasil/bukti_ketahanan_I6.log](hasil/bukti_ketahanan_I6.log), [hasil/bukti_scan_kredensial.log](hasil/bukti_scan_kredensial.log) |
| Laporan Akhir Kelas 5A, 5C, Integrasi & PDF Otomatis `v1.2.0` (6 kelompok) | [`dokumen laporan/LAPORAN_FINAL_IOT_INTEGRASI_17A_16C.pdf`](<dokumen laporan/LAPORAN_FINAL_IOT_INTEGRASI_17A_16C.pdf>), [`dokumen laporan/LAPORAN_IOT_17A.pdf`](<dokumen laporan/LAPORAN_IOT_17A.pdf>), [`dokumen laporan/LAPORAN_IOT_16C.pdf`](<dokumen laporan/LAPORAN_IOT_16C.pdf>), [laporan_otomatis/hasil/laporan_20261224.pdf](laporan_otomatis/hasil/laporan_20261224.pdf), [laporan_otomatis/hasil/stat.json](laporan_otomatis/hasil/stat.json) |

### 6.4 Status Terbuka & Pernyataan `[PERLU VERIFIKASI]`
1. **Pembacaan larik sensor gas MOX & ADC fisik (`ModeOperasi::Live`, `T-LIV-01`) `[PERLU VERIFIKASI]`** — kerangka kode `ModeOperasi::Live` tersedia di [src/akuisisi.rs](src/akuisisi.rs), namun perangkat keras larik 16 sensor gas MOX + ADC eksternal belum tersedia ([`dokumen laporan/catatan_kalibrasi.md`](<dokumen laporan/catatan_kalibrasi.md>)); saat ini perangkat keras ESP32-S3 beroperasi pada `ModeOperasi::Replay` (`synthetic = false`).
2. **Injeksi fisik biner `-failtest` rollback (`T-OTA-04/05`, `I4`) & sisa skenario `I6` `[PERLU VERIFIKASI]`** — rollback otomatis telah diverifikasi pada harness FSM dan broker/DB nyata, serta broker restart telah terverifikasi pada `I6` (`3,94 s`, `0` loss); injeksi biner rusak ke flash fisik serta log pengukuran putus jaringan tengah sesi dan pemadaman paksa papan menyusul.
3. **Pembandingan statistik antarperangkat (`T-STA-01` Kelompok 6) `[PERLU VERIFIKASI]`** — saat ini terdapat 1 node fisik aktif (`g01-b01`); pembandingan antarperangkat membutuhkan $\ge 2$ node fisik aktif secara simultan pada firmware identik.
4. **Enkripsi transportasi MQTTS (`:8883`) `[PERLU VERIFIKASI]`** — autentikasi akun terpisah dan topic ACL telah aktif pada broker Mosquitto `:1883` serta HTTPS TLS Let's Encrypt aktif pada dashboard (`https://iotrust.duckdns.org`), sedangkan TLS MQTTS `:8883` pada koneksi ESP32-S3 belum diaktifkan.

### 6.5 Pernyataan Keamanan & Rotasi Kredensial
- **Repositori dan binary publik bebas kredensial**: Kode sumber, berkas konfigurasi terlacak, dan [`firmware_v1.0.8.bin`](firmware_v1.0.8.bin) tidak memuat kata sandi, token, maupun kunci privat aktif ([hasil/bukti_scan_kredensial.log](hasil/bukti_scan_kredensial.log)). Build USB lokal membaca `.env` (diabaikan `.gitignore`, contoh di [`.env.example`](.env.example)) dan menyimpan kredensial MQTT ke NVS; image OTA publik dibangun memakai `SKIP_EMBED_CREDENTIALS=1`.
- **Riwayat penutupan insiden & rotasi kredensial**:
  - **`2026-12-16`**: Akun MQTT lama `esp32_device` dari commit awal pra-refactor dicabut total dari Mosquitto dan digantikan akun terpisah `g01-b01` (edge) serta `backend_5c` (cloud ingestor) dengan kata sandi acak baru dan topic ACL (`/etc/mosquitto/acl`).
  - **`2026-12-25`**: Karena image pengujian OTA sebelumnya sempat memuat literal `MQTT_PASS` dari `.env` di `.rodata`, kata sandi `g01-b01` kembali dirotasi di Mosquitto VM, penyimpanan kredensial MQTT dipindahkan ke partisi NVS (`src/wifi_config.rs`), dan [`firmware_v1.0.8.bin`](firmware_v1.0.8.bin) dibangun ulang dengan `SKIP_EMBED_CREDENTIALS=1` (`0` kredensial di dalam binary).

### 6.6 Atribusi Himpunan Data (CC BY 4.0)
- **Gas Sensor Array Drift Dataset at Different Concentrations (D2)** — Donatur: A. Vergara (2013-10-22), UCI Machine Learning Repository, DOI: `10.24432/C5MK6M`, Lisensi **CC BY 4.0** (https://archive.ics.uci.edu/dataset/270/gas+sensor+array+drift+dataset).
- Rujukan ilmiah: A. Vergara et al., *Sensors and Actuators B: Chemical*, vol. 166–167, pp. 320–329, 2012; I. Rodriguez-Lujan et al., *Chemometrics and Intelligent Laboratory Systems*, vol. 130, pp. 123–134, 2014.
