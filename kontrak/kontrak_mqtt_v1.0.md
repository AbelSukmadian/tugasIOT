# Kontrak Topik dan Muatan MQTT — v1.0 (Dibekukan M2)

- **Versi kontrak (`schema_version`)**: `1.0`
- **Status**: **DIBEKUKAN** pada Milestone M2 (`2026-12-16`)
- **Tenant (`{tenant}`)**: `g01`
- **Perangkat terdaftar (`{device_id}`)**: `g01-b01`
- **Broker**: `iotrust.duckdns.org:1883` (autentikasi per perangkat + ACL `/etc/mosquitto/acl`)

---

## 1. Pola Topik
```
iot5/{tenant}/{device_id}/{kategori}/{subtopik}
```

| Komponen | Nilai / Aturan | Keterangan |
|----------|----------------|------------|
| `iot5` | tetap | Awalan tetap seluruh mata kuliah |
| `{tenant}` | `g01` | Huruf kecil, angka, tanda hubung |
| `{device_id}` | `g01-b01` | Unik per papan, panjang tetap, huruf kecil |
| `{kategori}` | `telemetry`, `event`, `ota`, `state` | Tidak boleh ada kategori lain tanpa usulan perubahan tertulis |
| `{subtopik}` | Lihat Tabel Daftar Topik | Tetap per kategori |

---

## 2. Daftar Topik Lengkap & Pembatasan Laju

| Subtopik | Penerbit | QoS | Retained | Laju Maksimum |
|----------|----------|-----|----------|---------------|
| `telemetry/inference` | 5A | 1 | tidak | `1 pesan/detik` |
| `telemetry/raw` | 5A | 0 | tidak | `10 pesan/detik` |
| `telemetry/health` | 5A | 1 | tidak | `1 pesan/menit` |
| `event/alarm` | 5A | 1 | tidak | dipicu kejadian, jeda minimum `10 detik` |
| `ota/status` | 5A | 1 | tidak | dipicu transisi keadaan |
| `ota/ack` | 5A | 1 | tidak | `1 pesan/potongan` |
| `ota/offer` | 5C | 1 | tidak | dipicu kampanye |
| `ota/chunk` | 5C | 1 | tidak | `20 pesan/detik` |
| `state/online` | 5A | 1 | **ya** | saat sambung (`boot`), putus terkendali (`shutdown`), dan pesan wasiat (`will`) |

---

## 3. Medan Muatan Bersama (Wajib di Setiap Pesan)
Format: JSON UTF-8, ukuran maksimum **`4096 byte`**.

| Medan | Tipe | Keterangan |
|-------|------|------------|
| `schema_version` | string | Wajib `"1.0"`. Versi lain ditolak ke surat mati (`versi_tidak_dikenal`). |
| `device_id` | string | Harus sama persis dengan `{device_id}` di topik. |
| `msg_id` | string | Unik per perangkat (format disarankan: `{device_id}-{epoch_atau_uptime}-{counter}`). Kunci deduplikasi DB. |
| `ts` | string | Waktu UTC ISO 8601 dengan zona eksplisit (`YYYY-MM-DDTHH:MM:SSZ`). |
| `ts_sync` | boolean | `false` jika SNTP belum sinkron; platform memakai waktu terima server untuk baris `ts_sync=false`. |
| `uptime_ms` | integer | Lama perangkat hidup sejak boot dalam milidetik (`>= 0`). |
| `fw_version` | string | Versi semver firmware yang sedang berjalan (mis. `"1.0.0"`). |
| `mode` | string | `"replay"` atau `"live"`. |
| `synthetic` | boolean | `true` hanya untuk penerbit tiruan/uji beban; wajib dikecualikan dari statistik laporan akhir. |

---

## 4. Muatan Spesifik per Topik

### 4.1 `telemetry/inference`
- `model_id` (string, mis. `"P1-D1-v1"`)
- `model_sha256` (string, 64 karakter hex)
- `tugas` (string: `"klasifikasi"` atau `"regresi"`)
- `label` (string atau null; 12 kelas D1: `air`, `ace-0.1`, `ace-0.3`, `ace-1`, `eth-0.1`, `eth-0.3`, `eth-1`, `ace-0.1-eth-0.1`, `ace-0.1-eth-0.3`, `ace-0.1-eth-1`, `ace-0.3-eth-0.1`, `ace-1-eth-0.1`)
- `label_idx` (integer `0..11` atau null)
- `skor` (array of float panjang 12, tiap elemen `0.0..1.0`, atau null)
- `nilai` (object atau null — null untuk tugas klasifikasi P1)
- `nilai_satuan` (string atau null — null untuk tugas klasifikasi P1)
- `latensi_inferensi_us` (integer `>= 0`, satuan mikrodetik)
- `sumber_cuplikan` (string, mis. `"D1:day-1-morning:exp100"` untuk replay atau `"live"` untuk live)

### 4.2 `telemetry/raw`
- `kanal` (array string, tetap selama satu sesi)
- `nilai_adc` (array integer, satuan `"LSB"`)
- `nilai_satuan` (string: `"LSB"`)
- `resistansi_kohm` (array float `>= 0.0`, satuan kOhm)
- `suhu_c` (float `-40.0..85.0` atau null, satuan °C)
- `kelembapan_rh` (float `0.0..100.0` atau null, satuan %RH)
- `catatan` (string opsional)

### 4.3 `telemetry/health`
- `heap_bebas_byte` (integer `>= 0`, satuan byte)
- `rssi_dbm` (integer `-120..0`, satuan dBm)
- `reconnect_count` (integer `>= 0`)
- `publish_gagal_count` (integer `>= 0`)
- `reset_reason` (string)
- `slot_aktif` (string: `"A"` atau `"B"`)

### 4.4 `event/alarm`
- `jenis` (string; nilai diizinkan: `"gas_terdeteksi"`, `"latensi_tinggi"`, `"heap_rendah"`, `"sensor_gagal"`, `"ota_gagal"`)
- `tingkat` (string: `"info"`, `"peringatan"`, `"kritis"`)
- `nilai_pemicu` (number)
- `ambang` (number)
- `pesan` (string maks 200 karakter, wajib dibersihkan platform sebelum ditampilkan/masuk LaTeX)

### 4.5 `state/online` (retained + LWT)
- `status` (`"online"` atau `"offline"`)
- `alasan` (`"boot"`, `"shutdown"`, atau `"will"`)
- `slot_aktif` (`"A"` atau `"B"`)

---

## 5. Aturan Validasi Sisi Platform (`V1`–`V8`)
- `V1`: Bukan JSON sah → surat mati (`json_tidak_sah`).
- `V2`: `schema_version != "1.0"` → surat mati (`versi_tidak_dikenal`).
- `V3`: Medan wajib hilang → surat mati (`medan_hilang:<nama>`).
- `V4`: Tipe data salah → surat mati (`tipe_salah`).
- `V5`: `device_id` di muatan != `{device_id}` di topik → surat mati (`id_tidak_cocok`).
- `V6`: Ukuran muatan `> 4096 byte` → surat mati (`terlalu_besar`).
- `V7`: Duplikat `(device_id, msg_id)` → dibuang dan dicatat pada penghitung duplikat (bukan penolakan).
- `V8`: Nilai numerik di luar rentang (mis. `suhu_c` di luar `[-40, 85]`, `kelembapan_rh` di luar `[0, 100]`, `skor` di luar `[0, 1]`, `latensi_inferensi_us < 0`) → disimpan dengan penanda `di_luar_rentang = true` dan dikecualikan dari statistik.

---

## 6. Riwayat Versi Kontrak

| Versi | Tanggal | Disetujui oleh | Perubahan |
|-------|---------|----------------|-----------|
| `1.0` | `2026-12-16` | 5A / 5C | Versi awal dibekukan pada Milestone M2 |
