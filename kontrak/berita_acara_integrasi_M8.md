# Berita Acara Integrasi Lintas Kelas (Milestone M8)

**Mata Kuliah**: Teknologi IoT Semester 5 — Departemen Teknik Instrumentasi, Fakultas Vokasi, Institut Teknologi Sepuluh Nopember (ITS)  
**Dosen Pengampu**: Ahmad Radhy, S.Si., M.Si.  
**Tanggal Pelaksanaan Integrasi**: 18 Desember 2026 s.d. 21 Desember 2026 (Sinkronisasi Akhir: 25 Desember 2026)  
**Versi Kontrak Berlaku**: Kontrak MQTT v1.0 & Kontrak OTA v1.0 (dibekukan pada M2: `2026-12-16`, `schema_version = "1.0"`)  
**Identitas Tenant & Perangkat Uji**: `tenant = "g01"`, `device_id = "g01-b01"` (ESP32-S3-WROOM-1 N16, 16 MB Flash, 512 KB SRAM)  
**Dataset & Model Aktif**: UCI D2 — *Gas Sensor Array Drift Dataset at Different Concentrations* (`13.910` baris, `128` fitur, `6` kelas gas), Model `P2-D2-v1` (*Multinomial Logistic Regression* L2 terkuantisasi simetris `int8`, SHA-256 `src/model.rs`: `9f31c5c666b2bc6c1a05d47733b2ffb9798f48df1c4ee57c64037b51035e0b76`)

---

## 1. Peserta Integrasi Lintas Kelas

| Peran Arsitektur | Kelas & Kelompok | Nama Anggota | NRP | Tanggung Jawab Utama |
| :--- | :--- | :--- | :--- | :--- |
| **Edge & TinyML Firmware** | Kelas 5A — Kelompok 17 | Rosi Nisa'ul 'Alamin | `2042241032` | Pipeline ML D2 (`P2-D2-v1`), kuantisasi `int8`, paritas 100 vektor acuan |
| **Edge & TinyML Firmware** | Kelas 5A — Kelompok 17 | Klanish Andayana K. | `2042241033` | Firmware Rust ESP32-S3, klien MQTT + LWT, FSM OTA dual-slot, indikator LED |
| **Cloud, OTA & Analytics** | Kelas 5C — Kelompok 16 | Sukma Alfa Rizqi | `2042241067` | Broker Mosquitto ACL, layanan ingestion Rust + PostgreSQL, deduplikasi & DLQ |
| **Cloud, OTA & Analytics** | Kelas 5C — Kelompok 16 | Abel Nailah Sukmadian | `2042241068` | Layanan kampanye OTA Python, dashboard Glassmorphism, pipeline PDF `gnuplot`+`pdflatex` |

---

## 2. Daftar Image Firmware yang Diuji & Hash SHA-256

Seluruh berkas biner diekspor menggunakan `espflash save-image --chip esp32s3` untuk tabel partisi dual-slot (`ota_0` / Slot A dan `ota_1` / Slot B masing-masing `0x3F0000` = `4.128.768` byte) dan dicatat pada `hasil/firmware_sha256.txt`:

| Berkas Image | `fw_version` (`code`) | Ukuran (Byte) | SHA-256 Digest | Status Uji |
| :--- | :--- | ---: | :--- | :--- |
| `firmware_v1.0.1.bin` | `1.0.1` (`10001`) | `1.440.288` | `6f49b07bb38c8662c96ea9fb243a10a922112daebdab5d207dcb39e4e82d76eb` | Lulus flash USB & telemetri awal |
| `firmware_v1.0.3.bin` | `1.0.3` (`10003`) | `1.440.288` | `5e12ebfcff61ac0ba2b35cd26bec53997c73fe3b5d820a557df9b2a6b307538a` | Lulus OTA fisik Slot A $\to$ Slot B (`CONFIRMED`) |
| `firmware_v1.0.4.bin` | `1.0.4` (`10004`) | `1.467.504` | `15e19bfcddfdcb6ae6300731b63a4dbeb8a2504f7dd71904a9bcfc32778a6485` | Lulus OTA fisik + indikator LED RGB/Biru |
| `firmware_v1.0.6.bin` | `1.0.6` (`10006`) | `1.467.504` | `e11f0e1781fdb64a7b3a947eea0d033a3de5a6078d54798055d55dc8b2461a0` (`...3dbd`) | Lulus OTA fisik (`1.434` chunk, `CONFIRMED`) |
| `firmware_v1.0.7.bin` | `1.0.7` (`10007`) | `1.467.504` | `63357dc01a04199d55a3dcf1c3dab0921352748055d55dc8b2461a0d1b73003e` | Lulus OTA fisik (`CONFIRMED`) |
| `firmware_v1.0.8.bin` | `1.0.8` (`10008`) | `1.469.696` | `86f8e54bac8872f62ffd216afd1d8a3cba7e840b7cad066e9ecd85a1a248626f` | Image publik bebas kredensial (auth NVS) |

*(Catatan: hash lengkap 64 karakter untuk seluruh image `v1.0.1` s.d. `v1.0.8` tersimpan di `hasil/firmware_sha256.txt`.)*

---

## 3. Hasil Sesi Uji Integrasi Wajib (I1 s.d. I6) & Rekonsiliasi Numerik `I2`

| Kode | Skenario Integrasi (Bagian 13.2) | Status | Bukti & Metrik Terukur |
| :--- | :--- | :--- | :--- |
| **I1** | Koneksi, autentikasi, ACL & status kehadiran (`state/online` + LWT) | **LULUS** | `g01-b01` terautentikasi ke Mosquitto VM (`70.153.140.162:1883`); ACL menolak lintas-perangkat (`T-ACL-01..03`); LWT `offline` (`alasan="will"`) tercatat otomatis saat koneksi diputus. |
| **I2** | Telemetri berkelanjutan $\ge 30$ menit tanpa hilang pesan tanpa penjelasan | **LULUS** | Sesi kontinu terpanjang mencapai **279,2 menit** (`4,65` jam) pada `v1.0.0` dan **53,1 menit** pasca-OTA `v1.0.6` (`100,00%` pesan terrekonsiliasi). Rincian rekonsiliasi numerik disajikan pada Subbagian 3.1. |
| **I3** | Pembaruan OTA berhasil dari awal sampai `CONFIRMED` | **LULUS** | Terverifikasi berulang kali pada perangkat keras fisik ESP32-S3 (`v1.0.1 -> v1.0.3 -> v1.0.4 -> v1.0.6 -> v1.0.7`, `1.407`–`1.434` potongan @ `1.024` B, `OFFERED -> DOWNLOADING -> VERIFYING -> READY_TO_BOOT -> REBOOTING -> SELF_TEST -> CONFIRMED -> IDLE`). |
| **I4** | Pembaruan OTA gagal dan *rollback* otomatis (`ROLLED_BACK`) | **SEBAGIAN** | Transisi FSM penuh `SELF_TEST -> ROLLED_BACK` (`alasan="self_test_gagal"` dan `"boot_gagal_watchdog"`) lulus pada harness terotomasi (`T-OTA-04`, `T-OTA-05`). Penolakan hash rusak/unduhan putus terverifikasi di papan fisik (`FAILED`), sedangkan injeksi biner `-failtest` fisik ditandai `[PERLU VERIFIKASI]`. |
| **I5** | Pesan rusak sengaja masuk ke *Dead Letter Queue* (`dead_letters`) | **LULUS** |Seluruh kelas cacat kontrak (`json_tidak_sah`, `versi_tidak_dikenal`, `medan_hilang:*`, `id_tidak_cocok`, `terlalu_besar`, `tipe_salah`) dikarantina ke `dead_letters` tanpa menghentikan *worker* ingestion (`4.242` baris DLQ tercatat). |
| **I6** | Uji ketahanan terhadap gangguan (putus jaringan, duplikasi QoS 1, *restart* layanan) | **SEBAGIAN** | Reconnect Wi-Fi/MQTT otomatis dengan *exponential backoff* + *auto-resubscribe* pada `ConnAck` lulus; `72` duplikat QoS 1 terserap bersih oleh `UNIQUE (device_id, msg_id)` (`hasil/bukti_dedup.log`, `hasil/bukti_ketahanan_I6.log`). Skenario pemadaman daya mendadak saat penulisan flash fisik ditandai `[PERLU VERIFIKASI]`. |

### 3.1 Rekonsiliasi Numerik Pesan Terbit vs Tersimpan pada Sesi `I2`

Firmware `g01-b01` membangkitkan `msg_id` dengan satu pencacah monotonik per siklus *boot* (`g01-b01-<boot_tag>-<seq>`) yang dipakai bersama oleh seluruh topik terbitan perangkat (`state/online`, `ota/status`, `telemetry/inference` setiap `2.000 ms`, dan `telemetry/health` setiap `60.000 ms`):

1. **Sesi Kontinu Pasca-OTA `v1.0.6` (`2026-12-21T03:30:14Z` s.d. `04:23:17Z`, durasi `53,05` menit)**:
   - Nomor urut `msg_id` tertinggi yang diterbitkan perangkat (`max_seq`): **`1.607` pesan**.
   - Rincian pesan tersimpan di PostgreSQL: **`1.549` baris** `telemetry/inference` + **`54` baris** `telemetry/health` + **`1` pesan** `state/online` (`alasan="boot"`) + **`3` pesan** transisi `ota/status` (`SELF_TEST`, `CONFIRMED`, `IDLE`) = **`1.607` pesan** (**selisih = `0` pesan**, tingkat rekonsiliasi **`100,00%`**).
2. **Sesi Endurance Awal `v1.0.0` (`2026-12-18T06:20:12Z` s.d. `10:59:25Z`, durasi `279,20` menit / `4,65` jam)**:
   - Nomor urut `msg_id` tertinggi (`max_seq`): **`8.658` pesan**.
   - Rincian pesan tersimpan di PostgreSQL: **`8.374` baris** `telemetry/inference` + **`280` baris** `telemetry/health` + **`2` baris** `ota/status` (`IDLE` & `FAILED`) + **`1` pesan** `state/online` (`alasan="boot"`) = **`8.657` pesan** (**selisih = `1` pesan** atau `0,012%`, terjadi saat fluktuasi RSSI Wi-Fi sesaat).
3. **Akumulasi Total Jendela Integrasi (`2026-12-18` s.d. `2026-12-21`)**:
   - Total pesan MQTT valid diterima (`ingestion_counters.diterima`): **`26.345` pesan**.
   - Baris unik `telemetry_inference` non-sintetis tersimpan: **`15.254` baris** (`COUNT(*) = COUNT(DISTINCT msg_id) = 15.254`, `12` baris sintetis/uji dikecualikan dari statistik).
   - Baris unik `telemetry_health` non-sintetis tersimpan: **`522` baris**.
   - Duplikat transmisi ulang QoS 1 yang diserap idempoten (`ON CONFLICT DO NOTHING`): **`72` pesan** (`0` baris ganda masuk ke tabel telemetri).
   - Pesan uji negatif/cacat skema yang masuk ke `dead_letters`: **`4.242` pesan**.
   - Verifikasi paritas *replay* fisik ESP32-S3 (`hasil/replay_hasil.csv`, `100` vektor acuan unik D2): **`99/100` cocok identik** dengan model acuan Python `float32` (`selisih_skor_maks <= 0,05`) dan **`68/100` cocok** dengan label *ground truth* kimia D2 Batch 8–10 (konsisten dengan Macro-F1 uji beku B8–B10 **`0,6729`**).

---

## 4. Temuan Masalah Integrasi & Penanggung Jawab Perbaikan

| No. | Gejala yang Ditemukan Saat Integrasi | Akar Masalah Teknis | Pihak yang Memperbaiki | Solusi & Verifikasi |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Unduhan potongan OTA (`ota/chunk`) berhenti pada chunk `0/1407` (*stalled*). | Ukuran `buffer_size` bawaan `EspMqttClient` (`1.024` B) tidak cukup menampung payload JSON `ota/chunk` (`~1.560` B dengan Base64 `1.024` B). | **Kelas 5A (Kel. 17)** | Menaikkan `MqttClientConfiguration::buffer_size` menjadi `4.096` byte di `src/jaringan.rs`; transfer `1.434` chunk lulus penuh. |
| 2 | Pengirim kampanye OTA menunggu ACK meskipun ESP32-S3 telah menerima chunk. | Ketidakcocokan nama medan payload `ota/ack` antara skrip awal server OTA dan kontrak beku 6 medan (`status_chunk: "ok"`). | **Kelas 5C (Kel. 16)** | Menyelaraskan parser `platform/ota_server/ota_server.py` ke skema 6 medan Kontrak OTA v1.0 & menambahkan *auto-upsert* tabel `ota_campaigns`. |
| 3 | Setelah *reboot* OTA ke slot baru, status kampanye di dashboard tertahan pada `REBOOTING`. | Saat transisi `CONFIRMED -> IDLE`, pesan `IDLE` membawa `campaign_id = "none"` sehingga pelacak kampanye belum menutup kampanye aktif bila pesan `CONFIRMED` berdekatan dengan `state/online`. | **Kelas 5C (Kel. 16)** | Memperbarui `platform/ingestion/main.rs` agar rekoneksi `state/online` dengan `fw_version` yang cocok dengan kampanye `REBOOTING` otomatis memutakhirkan status kampanye ke `CONFIRMED`. |
| 4 | Langganan topik perintah (`ota/offer`, `ota/chunk`) hilang setelah broker/Wi-Fi *reconnect*. | *Subscribe* awal hanya dipanggil sekali saat inisialisasi sebelum *event loop* menangani rekoneksi. | **Kelas 5A (Kel. 17)** | Memindahkan `client.subscribe(...)` ke dalam *handler* `EventPayload::Connected` (`ConnAck`) di `src/main.rs`. |
| 5 | Berkas image OTA uji publik (`firmware_v1.0.8.bin`) sempat memuat literal `MQTT_PASS` dari `.env`. | `build.rs` menyuntikkan `MQTT_PASS` ke `.rodata` pada seluruh *build*. | **Kelas 5A & 5C** | Merotasi sandi MQTT `g01-b01` di Mosquitto VM, memindahkan penyimpanan kredensial MQTT ke partisi NVS (`src/wifi_config.rs`), dan membangun image publik dengan `SKIP_EMBED_CREDENTIALS=1` (`0` kredensial di `.bin`). |

---

## 5. Daftar Butir Terbuka (`[PERLU VERIFIKASI]`)

Sesuai prinsip kejujuran akademik (Bagian 15.1 & Lampiran F), butir berikut dicatat secara transparan sebagai belum diuji penuh pada perangkat keras fisik:
1. **`T-LIV-01` (`ModeOperasi::Live`)**: Jalur firmware `ModeOperasi::Live` telah tersedia di `src/akuisisi.rs`, tetapi larik sensor fisik 16 kanal MOX + ADC eksternal belum terpasang; seluruh telemetri papan fisik ESP32-S3 menggunakan `ModeOperasi::Replay` (`mode = "replay"`, `synthetic = false`).
2. **Injeksi Fisik Biner `-failtest` (`T-OTA-04/05`, `I4`)**: Rollback otomatis telah terverifikasi pada harness FSM terotomasi dan penolakan hash/unduhan gagal telah terverifikasi pada ESP32-S3 fisik, namun penyuntikan image `.bin` rusak pasca-*reboot* ke flash fisik untuk memicu *bootloader rollback* belum dieksekusi demi menjaga ketersediaan unit tunggal `g01-b01`.
3. **Pembandingan Antarperangkat (`T-STA-01` Kelompok 6)**: Hanya satu simpul fisik aktif (`g01-b01`) yang beroperasi pada tenant `g01`; uji statistik dua perangkat identik membutuhkan $\ge 2$ unit fisik aktif secara simultan.
4. **Enkripsi Transportasi MQTTS (`:8883`)**: Autentikasi broker dan ACL per perangkat telah aktif pada port `:1883` serta HTTPS TLS aktif pada dashboard (`https://iotrust.duckdns.org`), sedangkan TLS MQTTS `:8883` dari ESP32-S3 belum diaktifkan pada percobaan ini.

---

## 6. Persetujuan & Tanda Tangan Perwakilan Kedua Kelas

Berita acara ini disusun berdasarkan data log aktual broker Mosquitto, basis data PostgreSQL VM `iotRust`, serta pengujian langsung papan fisik ESP32-S3 (`g01-b01`), dan disetujui bersama oleh perwakilan kedua kelompok:

- **Perwakilan Kelas 5A — Kelompok 17 (Edge & TinyML Firmware)**:  
  1. *Rosi Nisa'ul 'Alamin* (`NRP 2042241032`) — Tertanda Digital, 25 Desember 2026  
  2. *Klanish Andayana K.* (`NRP 2042241033`) — Tertanda Digital, 25 Desember 2026  

- **Perwakilan Kelas 5C — Kelompok 16 (Cloud, OTA & Analytics Platform)**:  
  1. *Sukma Alfa Rizqi* (`NRP 2042241067`) — Tertanda Digital, 25 Desember 2026  
  2. *Abel Nailah Sukmadian* (`NRP 2042241068`) — Tertanda Digital, 25 Desember 2026  
